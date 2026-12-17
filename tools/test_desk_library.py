"""工作台知识中心离线验收。只操作临时目录，禁止请求网址。"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"zettaranc-research"/"scripts")]
from tools.desk import library


class LibraryTests(unittest.TestCase):
    def test_originals_respect_cutoff(self):
        self.assertEqual(library.original_link("W295"), "/reader/pages/20260819.html#src-W295")
        self.assertTrue(library.original_link("20260819:W1").endswith("20260819.html#offline-sources"))
        self.assertEqual(library.original_link("W224"), "/reader/pages/W224.html#src-W224")
        self.assertEqual(self.call("query",demo=True,q="W295",end="20260820")["original"], "")

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        block=patch("discovery.fetch_bytes",side_effect=AssertionError("禁止联网"))
        self.deny=block.start()
        self.addCleanup(block.stop)

    def call(self, action, demo=False, **kw):
        value=library.handle("library."+action,dict(kw,demo=demo),self.home)
        json.dumps(value,ensure_ascii=False,allow_nan=False)
        return value

    def add(self, suffix="a", **changes):
        item=dict(title="模拟讨论",url="https://example.org/"+suffix,
                  published="2026-01-08",summary="B2 需要查证公告与每日量能口径。")
        item.update(changes)
        return self.call("inbox",**item)

    def draft(self, suffix="a"):
        self.add(suffix)
        item=self.call("queue")["items"][-1]
        return dict(area="inbox",candidate=item["id"],decision="accept",author="模拟整理",
                    date="2026-01-07",published="2026-01-08",text="个人增量模拟核实稿件 "+suffix,
                    reason="核对资料")

    def accept(self,suffix="a"):
        obj=self.draft(suffix)
        preview=self.call("approve",**obj)
        return self.call("approve",**obj,expect=preview["expect"])["receipt"]

    def event(self,batch,change,replacement=None):
        p=dict(change=change,batch=batch,reason="核实记录",replacement=replacement or "")
        proposal=self.call("change",**p)
        return self.call("change",**p,expect=proposal["expect"])

    def test_lookup_concept_term_and_source(self):
        concept=self.call("query",True,q="B2")
        self.assertEqual(concept["selected"]["kind"],"concept")
        self.assertTrue(concept["in_public_graph"])
        self.assertEqual({r["id"] for r in concept["selected"]["rules"]},{"B2-01","B2-20"})
        term=self.call("query",True,q="队长",kind="term")
        self.assertEqual(term["selected"]["id"],"T009")
        self.assertIn("港股",term["selected"]["detail"])
        source=self.call("query",True,q="W362")["selected"]
        self.assertTrue(source["link"].startswith("https://zknowledge.site/"))
        self.assertFalse((self.home/"local").exists())

    def test_lookup_boundaries(self):
        early=self.call("query",q="20260415:W2",end="2026-04-15",strict=True)
        self.assertIsNone(early["selected"])
        later=self.call("query",q="20260415:W2",end="2026-04-16",strict=True)
        self.assertEqual(later["selected"]["id"],"20260415:W2")
        self.assertTrue(later["context"])
        with self.assertRaises(ValueError):
            self.call("query",q="队长",at="2026-03-02T15:30:00+08:00",end="20260303")

    def test_paging_and_selection(self):
        rows=self.call("query",q="B2")
        self.assertGreater(rows["total"],20)
        item=rows["items"][3]
        self.assertEqual(self.call("query",q="B2",selected=item["id"])["selected"]["id"],item["id"])
        second=self.call("query",q="B2",offset=20)
        self.assertNotEqual(rows["items"],second["items"])
        with self.assertRaises(ValueError):
            self.call("query",q="B2",offset=-1)

    def test_demo_isolation(self):
        receipt=self.accept()
        result=self.call("demo",True)
        self.assertEqual(self.call("queue",True)["total"],result["found"])
        self.assertFalse(self.call("query",True,q=receipt["version"])["total"])
        self.assertEqual(self.call("queue")["total"],0)
        self.deny.assert_not_called()
        for action in ("versions","inbox","approve","change","live"):
            with self.assertRaises(ValueError):
                self.call(action,True)
        with self.assertRaises(ValueError):
            self.call("demo")

    def test_unexpected_inputs(self):
        for action,extra in [("live",dict(confirmed=True,url="https://example.com")),
                              ("queue",dict(path="forbidden")),("query",dict(q="B1",strict=True)),
                              ("versions",dict(at="2026-01-01")),("approve",dict(area="../other")),
                              ("query",dict(q="B2",kind="evil"))]:
            with self.assertRaises(ValueError):
                self.call(action,**extra)
        with self.assertRaises(ValueError):
            library.handle("library.queue",{},self.home)
        self.assertFalse((self.home/"local").exists())

    def test_live_requires_explicit_choice_and_builtin_configuration(self):
        for value in (False,"yes",1,None):
            with self.assertRaises(ValueError):
                self.call("live",confirmed=value)
        mocked=dict(items=[],observed="2026-01-02",errors=["源不可用"],counts={})
        with patch.object(library.knowledge,"collect",return_value=(mocked,None)) as collect:
            result=self.call("live",confirmed=True)
            self.assertEqual(result["errors"],["源不可用"])
            self.assertEqual(collect.call_args.args[2],library.load("knowledge.json"))
            self.assertEqual(collect.call_args.args[0],self.home/"local"/"knowledge"/"live")
            self.assertIs(collect.call_args.kwargs["fetch"],self.deny)

    def test_inbox_offline_dedup_and_future(self):
        for url in ("file:///x","https://localhost/","https://127.0.0.1/","javascript:alert(1)"):
            with self.assertRaises(ValueError):
                self.add(url=url)
        with self.assertRaises(ValueError):
            self.add(published="2099-01-01")
        self.assertEqual(self.add()["found"],1)
        self.assertEqual(self.add()["found"],0)
        self.assertEqual(self.call("queue")["total"],1)
        self.assertEqual(self.call("queue",at="2026-01-08T22:00+08:00")["total"],0)
        self.deny.assert_not_called()

    def test_accept_is_two_step(self):
        obj=self.draft()
        preview=self.call("approve",**obj)
        self.assertFalse(preview["written"])
        self.assertFalse((self.home/"local"/"updates").exists())
        with self.assertRaises(ValueError):
            self.call("approve",**dict(obj,text="不同的摘要"),expect=preview["expect"])
        output=self.call("approve",**obj,expect=preview["expect"])
        self.assertTrue(output["written"])
        self.assertFalse(self.call("queue")["items"])
        with self.assertRaises(ValueError):
            self.call("approve",**obj,expect=preview["expect"])

    def test_revision_invalidates_preview(self):
        original=self.draft()
        proposal=self.call("approve",**original)
        self.add(summary="修订后的新判断。")
        with self.assertRaises(ValueError):
            self.call("approve",**original,expect=proposal["expect"])
        self.assertFalse(self.call("versions")["batches"])

    def test_rejection_does_not_create_note(self):
        obj=dict(self.draft(),decision="reject",reason="缺少原文")
        pre=self.call("approve",**obj)
        out=self.call("approve",**obj,expect=pre["expect"])
        self.assertEqual(out["receipt"]["action"],"reject")
        self.assertEqual(self.call("queue")["total"],0)
        self.assertFalse((self.home/"local"/"updates").exists())

    def test_topic_and_receipt(self):
        obj=dict(self.draft(),published="2026-03-12",date="2026-03-11",topic="volume",relation="补充",prior="volume.2",
                 claim="另行核实",condition="同口径",counter="数据缺失")
        pre=self.call("approve",**obj)
        out=self.call("approve",**obj,expect=pre["expect"])["receipt"]
        result=self.call("query",q=out["version"])
        self.assertEqual(result["selected"]["receipts"][0]["candidate"],obj["candidate"])
        self.assertFalse(result["in_public_graph"])
        self.assertIn(out["version"]+":W1",[n["id"] for n in result["related"]])
        self.assertNotIn(str(self.home),str(result))

    def test_disable_replay_restore(self):
        saved=self.accept()
        batch=saved["batch"]
        at=self.call("versions")["batches"][0]["imported_at"]
        stop=self.event(batch,"disable")
        self.assertFalse(self.call("versions")["batches"][0]["active"])
        then=self.call("versions",at=at)
        self.assertTrue(then["batches"][0]["active"])
        self.assertFalse(then["events"])
        self.assertEqual(self.call("query",q=saved["version"],at=at)["selected"]["batch"],batch)
        self.assertFalse(self.call("query",q=saved["version"],at=stop["utc"])["items"])
        self.event(batch,"restore")
        self.assertTrue(self.call("versions")["batches"][0]["active"])

    def test_exact_discovery_adoption_and_withdrawal(self):
        def replay(iso, micros=0):
            t=datetime.fromisoformat(iso)+timedelta(microseconds=micros)
            return t.astimezone(timezone(timedelta(hours=8))).isoformat(timespec="microseconds")
        saved=self.accept()
        observed=self.call("queue")["latest"][0]["observed"]
        at=self.call("versions")["batches"][0]["imported_at"]
        stop=self.event(saved["batch"],"disable")["utc"]
        self.assertEqual(self.call("queue",at=replay(observed,-1))["total"],0)
        self.assertEqual(self.call("queue",at=replay(observed))["total"],1)
        self.assertFalse(self.call("versions",at=replay(at,-1))["batches"])
        self.assertTrue(self.call("versions",at=replay(at))["batches"][0]["active"])
        self.assertEqual(self.call("query",q=saved["version"],at=replay(at))["selected"]["batch"],saved["batch"])
        self.assertTrue(self.call("versions",at=replay(stop,-1))["batches"][0]["active"])
        self.assertFalse(self.call("versions",at=replay(stop))["batches"][0]["active"])

    def test_correction_and_prior_batch(self):
        a=self.accept("a")["batch"]
        b=self.accept("b")["batch"]
        self.event(a,"correct",b)
        index={r["batch"]:r for r in self.call("versions")["batches"]}
        self.assertFalse(index[a]["active"])
        self.assertEqual(index[a]["replacement"],b)
        self.assertTrue(index[b]["active"])
        with self.assertRaises(ValueError):
            self.event(b,"disable")

    def test_stale_batch_preview(self):
        first=self.accept("a")
        obj=dict(batch=first["batch"],reason="记录状态",change="disable")
        pre=self.call("change",**obj)
        self.accept("b")
        with self.assertRaises(ValueError):
            self.call("change",**obj,expect=pre["expect"])
        self.assertTrue(all(i["active"] for i in self.call("versions")["batches"]))

    def test_tamper_block(self):
        self.accept()
        path=next((self.home/"local"/"knowledge"/"inbox"/"runs").glob("*/result.json"))
        path.write_text("{}",encoding="utf8")
        with self.assertRaises(ValueError):
            self.call("queue")
        with self.assertRaises(ValueError):
            self.call("query",q="B2")


if __name__=="__main__":
    unittest.main()
