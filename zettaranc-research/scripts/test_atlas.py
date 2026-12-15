"""图谱联查与导出验收。只读公开库，临时生成模拟个人增量。"""
from collections import Counter
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import atlas
from atlas_graph import compile_graph, audit, neighbors, path, resolve, search
import atlas_page
from lookup import data, load
import note_ledger
import note_versions
import update


class AtlasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = compile_graph()
        cls.nodes = cls.g["nodes"]
        cls.edges = set(cls.g["edges"])

    def test_public_coverage_and_edges(self):
        result = audit(self.g)
        self.assertEqual(result["types"],dict(concept=106,term=290,source=647,session=146,
                                             paragraph=5286,event=54,topic=13,index=36))
        self.assertEqual(result["relations"]["释义依据"],324)
        self.assertEqual(len(self.edges),result["edges"])
        self.assertEqual({k for a,_,b in self.edges for k in (a,b)},set(self.nodes))
        self.assertFalse(any(a==b for a,_,b in self.edges))
        self.assertFalse(result["local"])

    def test_concept_cards_and_origins(self):
        graph = load("graph.json")
        for k, row in load("concept-cards.json").items():
            uid = "C:"+k
            self.assertTrue(row["hint"] and row["caution"] and row["refs"],k)
            for r in row["refs"]:
                self.assertIn(self.nodes[r]["kind"],("source","paragraph"))
                self.assertTrue(any((uid,rel,r) in self.edges for rel in ("概念引文","研读参照")))
            for other in graph[k]["K"]:
                self.assertIn((uid,"两库同列","C:"+other),self.edges)
            for ref in graph[k]["hits"]:
                self.assertIn((uid,"材料字面命中",ref),self.edges)
        self.assertIn(("C:b2战法","相关主题","V:volume"),self.edges)

    def test_directory_preserves_attribution(self):
        for key in [i for i in self.nodes if i.startswith("I:")]:
            item=self.nodes[key]
            f,_,anchor=item["link"].partition("#")
            page=(data.parent/f).read_text("utf8")
            if anchor:
                head=page.split('id="'+anchor+'"')[1].split("## ",1)[1].splitlines()[0]
                self.assertIn(item["label"],head)
        self.assertIn(("I:terms","目录收录","词15"),self.edges)
        self.assertTrue(all(r["weak"] for r in neighbors(self.g,"T070")))

    def test_normalization_and_market(self):
        for q, uid in [("Ｂ２","C:b2战法"),("关键 K","C:关键k"),("700.HK","T010"),("一皇","T005"),
                       ("20260322:16","20260322:L16"),("w362","W362"),("V:volume","V:volume")]:
            self.assertEqual(resolve(self.g,q),uid)
        self.assertNotIn("T010",search(self.g,"700.SH","term"))
        self.assertIn("T005",search(self.g,"688981","term"))
        self.assertIn("C:b3买点",search(self.g,"B3","concept"))
        with self.assertRaises(ValueError):
            search(self.g," ")

    def test_ambiguous_lookup_never_commits_identity(self):
        self.assertEqual(search(self.g,"东子","term")[:2],["T040","T242"])
        with self.assertRaisesRegex(ValueError,"多种匹配"):
            resolve(self.g,"东子")
        self.assertIn("多义",self.nodes["T009"]["origin"])
        self.assertIn("某铜",self.nodes["T227"]["detail"])
        self.assertIn(("T009","释义依据","词4"),self.edges)

    def test_signal_boundaries(self):
        from atlas_graph import _mentions
        edges=[]
        _mentions({"p":dict(kind="paragraph",detail="SB1 及 B20。")},
                  edges,{"b1":{"a"},"b2":{"b"},"sb1":{"c"}})
        self.assertEqual(edges,[("c","正文提及","p")])

    def test_original_paragraph_and_reverse_citations(self):
        r=atlas.describe(self.g,"20260322:L16")
        self.assertTrue({"copper.5","trend.4"}.issubset({e["id"] for e in r["neighbors"] if e["reverse"]}))
        self.assertEqual(len(r["context"]),2)
        self.assertIn("主页",self.nodes["20260322"]["detail"])
        self.assertIn(("20260415:W2","所属日期页","20260415"),self.edges)
        self.assertIn(("20260415","摘要依据","W274"),self.edges)
        self.assertNotIn(("20260415:W2","摘要依据","W274"),self.edges)

    def test_paths_are_directional_and_rank_evidence(self):
        p=path(self.g,"C:b2战法","W274")
        self.assertEqual([s["end"] for s in p],["20260415:W2","20260415","W274"])
        self.assertFalse(any(s["weak"] or s["reverse"] for s in p))
        self.assertTrue(path(self.g,"W362","volume.1")[0]["reverse"])
        self.assertIsNone(path(self.g,"C:b2战法","W274",depth=2))
        self.assertEqual(path(self.g,"W362","W362"),[])

    def test_weak_links_require_opt_in(self):
        self.assertIsNone(path(self.g,"I:terms","词4"))
        self.assertTrue(path(self.g,"I:terms","词4",loose=True)[0]["weak"])
        self.assertFalse(any(i["weak"] for i in neighbors(self.g,"C:b2战法",False)))
        result=atlas.describe(self.g,"C:b2战法",limit=2)
        self.assertEqual(len(result["neighbors"]),2)
        proof={i["node"]["id"]:i["node"] for i in result["evidence"]}
        self.assertTrue({"volume.1","volume.2","W362","W365"}.issubset(proof))
        self.assertTrue(proof["volume.2"]["warning"])
        self.assertIn(("volume.2","分歧","volume.1"),self.edges)

    def test_time_boundary_and_undated_isolation(self):
        with patch("atlas_terms.cards",side_effect=AssertionError),patch("atlas_terms.search",side_effect=AssertionError):
            before=compile_graph("20260415",True)
            after=compile_graph("20260416",True)
            for key in ("20260415:W2","W274","sequence.4"):
                self.assertNotIn(key,before["nodes"])
                self.assertIn(key,after["nodes"])
            self.assertFalse(search(before,"T009"))
            self.assertFalse(set(audit(before)["types"]) & {"concept","term","index"})
        self.assertNotIn("20260322:L16",before["nodes"])
        self.assertIn("20260322:L16",compile_graph("20260322")["nodes"])
        self.assertEqual(audit(compile_graph("19000101",True))["nodes"],0)
        with self.assertRaises(ValueError):
            compile_graph(strict=True)

    def test_increment_and_rollback(self):
        with TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            folder=base/"updates"
            doc=dict(date="20260620",published="20260621",title="模拟临时题名",
                     text="B2 资料复核模拟原段。",kind="web",source="https://example.org/one",
                     author="模拟署名",changes=[dict(topic="volume",line=1,prior="volume.2",
                     relation="补充",claim="测试变化",condition="测试前提",counter="测试反证")])
            file=base/"one.note.json"
            file.write_text(json.dumps(doc),"utf8")
            plan=update.plan(file,root=folder)
            update.apply(plan,root=folder)
            extra=note_ledger.records(folder)
            uid=extra[0]["key"]
            self.assertNotIn(uid,self.nodes)
            self.assertNotIn(uid,compile_graph("20260620",extra=extra)["nodes"])
            current=compile_graph("20260621",True,extra)
            self.assertIn((uid+".1","观点依据",uid+":W1"),current["edges"])
            self.assertIn((uid+".1","补充","volume.2"),current["edges"])
            self.assertNotIn(str(base),str(current))
            note_versions.change("disable",plan[0]["batch"],"核实模拟样本",root=folder,apply=True)
            self.assertNotIn(uid,compile_graph("20260621",extra=note_ledger.records(folder))["nodes"])

    def test_safe_interactive_export(self):
        text='</script><img src="https://example.org/unsafe"><script>alert(1)</script>'
        item=dict(self.nodes["T009"],detail=text)
        page=atlas_page.render(dict(self.g,nodes={"T009":item},edges=[]))
        self.assertNotIn(text,page)
        self.assertIn("default-src 'none'",page)
        self.assertIn("script-src 'sha256-",page)
        self.assertNotIn("innerHTML",page)
        payload=json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertEqual(payload["nodes"]["T009"]["detail"],text)
        self.assertNotIn("file://",page)

    def test_export_boundaries(self):
        graph=compile_graph("20260415",True)
        with TemporaryDirectory() as tmp:
            folder=Path(tmp).resolve()
            first=atlas_page.export(graph,folder)
            personal=atlas_page.export(graph,folder,private=True)
            self.assertNotEqual(first,personal)
            self.assertIn("strict",first.name)
            raw=atlas_page.export(graph,folder,as_json=True)
            payload=json.loads(raw.read_bytes())
            self.assertNotIn("20260415:W2",payload["nodes"])
            self.assertNotIn("T009",payload["nodes"])
            self.assertEqual(set(payload["nodes"]),set(graph["nodes"]))

    def test_offline_cli_and_errors(self):
        def run(*args):
            out=StringIO()
            with redirect_stdout(out),redirect_stderr(out):
                code=atlas.main(list(args))
            return code,out.getvalue()
        with patch("atlas.records",side_effect=AssertionError),patch("atlas.compile_graph",return_value=self.g):
            code,out=run("search","队长","--kind","term","--json")
            self.assertEqual((code,json.loads(out)["items"][0]["id"]),(0,"T009"))
            self.assertEqual(run("show","东子")[0],2)
            self.assertIn("观点依据",run("show","volume.2")[1])
            self.assertIn("W274",run("path","B2","W274")[1])
            self.assertEqual(json.loads(run("audit")[1])["nodes"],len(self.nodes))


if __name__=="__main__":
    unittest.main()
