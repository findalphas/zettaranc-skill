"""从模拟发现和人工采纳到查证。所有增量都限定在临时目录。"""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from urllib.parse import quote

import atlas
import evidence_layers as layers
import knowledge as k
from knowledge_evidence import articles
import knowledge_lineage as lineage
import note_versions


class LineageTests(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root=Path(t.name).resolve()
        self.home=root/"knowledge"
        self.updates=root/"updates"
        self.inbox=self.home/"inbox"
        self.article=articles()["W362"]
        self.url=self.article["url"]

    def collect(self, summary="讨论 B2 的量能条件和不适用情形。",hour=9):
        result,self.run=k.collect(self.inbox,"inbox",dict(items=[
            dict(url=self.url,title="B2 测试",published=self.article["date"],summary=summary)]),
            datetime(2026,2,1,hour,tzinfo=k.ZONE),updates=self.updates)
        self.draft=k.read(self.run/"review.json")[0]
        return result["items"][0]["id"]

    def accept(self):
        self.collect()
        self.draft.update(action="accept",reason="核实",date=self.article["date"],
                          author="模拟整理者",text="模拟摘要。核对量能口径的不同。",changes=[])
        self.d=k.review(self.inbox,self.draft,apply=True,expect=k.digest(self.draft),updates=self.updates)
        return self.snapshot()[0][0]

    def snapshot(self,at=None):
        return lineage.select_local(self.updates,self.home,at)

    def test_date_zone(self):
        self.assertEqual(lineage.instant_day("2026-01-07T16:00:00Z"),"20260108")
        with self.assertRaises(ValueError):
            lineage.instant_day("2026-01-08T10:30:00")

    def test_bound(self):
        with redirect_stderr(StringIO()):
            for extra in ([],["--include-local","--end","20260109"]):
                with self.assertRaises(SystemExit):
                    atlas.parse(["audit","--as-known-at","2026-01-08T05:30:00Z",*extra])

    def test_escaped_source(self):
        other=quote(self.url.rstrip("/").replace("://","://www."),safe="/:")+"#section"
        self.assertEqual(lineage.match_source(other,{"W362"}),["W362"])
        self.assertFalse(lineage.match_source(other,{}))

    def test_no_fuzzy_source(self):
        for u in (self.url.lower(),self.url+"?v=2",self.url.replace("site/","site.other/"),
                  self.url.replace("/materials/","/materials%2F")):
            self.assertFalse(lineage.match_source(u,{"W362"}))

    def test_version_and_layers(self):
        spec=layers.registry()
        self.assertEqual(spec["version"],atlas.VERSION)
        self.assertEqual(len(spec["rules"]),12)
        graph=atlas.compile_graph()
        nodes=graph["nodes"]
        kinds={n["layer"] for n in nodes.values()}
        rules=[r for n in nodes.values() for r in n.get("rules",[])]
        self.assertEqual({r["id"] for r in rules},{r["id"] for r in spec["rules"]})
        self.assertEqual(kinds.union(r["layer"] for r in rules),set(spec["layers"].values()))
        self.assertEqual(nodes["W362"]["layer"],"原始资料入口")

    def test_no_future_rules(self):
        graph=atlas.compile_graph(end="20260108")
        self.assertFalse(any(n.get("rules") for n in graph["nodes"].values()))

    def test_discovery_is_not_adoption(self):
        self.collect()
        self.assertFalse(self.snapshot()[0])
        self.assertFalse(self.updates.exists())

    def test_publication_and_discovery_are_separate(self):
        original=self.collect()
        revised=self.collect("B2 修订版本，核对当日条件。",11)
        for hour,expected in (("08",[]),("09",[original]),("11",[revised])):
            with redirect_stdout(StringIO()) as buf:
                status=k.main(["trace","B2","--end","20260131","--as-known-at",
                               "2026-02-01T"+hour+":00:00+08:00","--json"],
                              home=self.home,updates=self.updates)
            self.assertEqual(status,0)
            self.assertEqual([r["id"] for r in json.loads(buf.getvalue())["pending"]],expected)

    def test_receipt(self):
        self.url=self.url.replace("://","://www.")
        row=self.accept()
        receipt,=row["receipts"]
        self.assertEqual(receipt["source_id"],"W362")
        self.assertEqual(receipt["candidate"],self.d["candidate"])
        self.assertEqual(receipt["decision_sha256"],self.d["digest"])
        self.assertEqual(receipt["run"],self.run.name)
        self.assertLessEqual(receipt["discovered_at"],receipt["reviewed_at"])
        self.assertLessEqual(receipt["reviewed_at"],row["imported_at"])
        self.assertEqual(self.snapshot(row["imported_at"])[0],[row])
        self.assertFalse(self.snapshot("2026-02-01T12:00:00+08:00")[0])

    def test_graph_cli(self):
        row=self.accept()
        buf=StringIO()
        with patch.object(atlas,"ROOT",self.updates),redirect_stdout(buf):
            self.assertEqual(atlas.main(["show",row["key"],"--include-local","--as-known-at",
                                         row["imported_at"],"--json"]),0)
        result=json.loads(buf.getvalue())
        self.assertEqual(result["adoption"]["included"],[self.d["batch"]])
        self.assertEqual(result["node"]["receipts"][0]["candidate"],self.d["candidate"])
        self.assertIn(("同址出处","W362"),[(e["relation"],e["node"]["id"]) for e in result["evidence"]])
        self.assertTrue(next(e["weak"] for e in result["evidence"] if e["relation"]=="同址出处"))
        self.assertNotIn(str(self.home),buf.getvalue())

    def test_new_revision_does_not_move_receipt(self):
        before=self.accept()
        revised=self.collect("修订后的模拟摘要，B2 必须逐条复核风险形态。",11)
        self.assertNotEqual(revised,self.d["candidate"])
        self.assertEqual(self.snapshot()[0],[before])

    def test_disable_respects_history(self):
        row=self.accept()
        note_versions.change("disable",self.d["batch"],"测试撤回",root=self.updates,apply=True)
        self.assertFalse(self.snapshot()[0])
        self.assertEqual(self.snapshot(row["imported_at"])[0],[row])

    def test_corrupt_review(self):
        self.accept()
        f=self.inbox/"decisions"/(self.d["candidate"]+".json")
        f.write_bytes(json.dumps(dict(self.d,source="https://example.org")).encode())
        with self.assertRaises(ValueError):
            self.snapshot()

    def test_corrupt_run(self):
        self.accept()
        with (self.run/"result.json").open("ab") as fp:
            fp.write(b" ")
        with self.assertRaises(ValueError):
            self.snapshot()


if __name__=="__main__":
    unittest.main()
