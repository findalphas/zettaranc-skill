"""在临时目录验证知识更新，离线运行，不修改实际知识库。"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import upstream
import views
from note_ledger import records, visible, PROFILE
from lookup import data
from update import apply,plan


def run_skill_copy(skill, script, *args):
    """便携解释器有固定的 ._pth。强制使用临时技能，写入前验证数据位置。"""
    bootstrap = """
from pathlib import Path
import runpy
import sys

skill = Path.cwd().resolve()
scripts = skill / "scripts"
sys.path.insert(0, str(scripts))
sys.argv.pop(0)
from note_ledger import ROOT
from lookup import data
if data.resolve() != skill/"data" or ROOT.resolve() != skill.parent/"local/updates":
    raise RuntimeError("测试未切换到隔离的资料目录")
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    return subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", "-c", bootstrap, f"scripts/{script}.py", *args],
        cwd=skill, capture_output=True, encoding="utf8")


def sample(**overrides):
    r=dict(date="20260822",published="20260824",kind="web",source="https://example.org/post/1",
           author="测试整理者",title="模拟市场",text="虚构样本甲\n\n观察测试锚点",
           changes=[dict(topic="copper",line=3,relation="补充",claim="仅用于回归的判断",
                         condition="测试用假设",counter="演示反例",prior="copper.5")])
    return dict(r,**overrides)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home=Path(folder.name)
        self.inbox=self.home/"inbox"
        self.root=self.home/"local/updates"
        self.inbox.mkdir()

    def put(self,name,content):
        value=content if isinstance(content,str) else json.dumps(content,ensure_ascii=False)
        if name.endswith(".json"):name=name[:-5]+".note.json"
        (self.inbox/name).write_bytes(value.encode("utf-8-sig"))

    def preview(self):
        return plan(self.inbox,"样本",PROFILE,root=self.root)

    def commit(self):
        return apply(self.preview(),self.root)

    def test_repeat_and_empty(self):
        self.put("20260701.txt","行文甲\r\n第二行")
        self.put("20260701-copy.md","  行文甲\n\n第二行  ")
        self.put("20260301.txt","")
        self.assertEqual(self.preview()[0]["new"],1)
        self.assertFalse(self.root.exists())
        self.assertTrue(self.commit()["written"])
        self.assertFalse(self.commit()["written"])
        r=records(self.root)[0]
        self.assertFalse(visible(r,"20991231"))
        self.assertTrue(visible(r,None))
        self.assertFalse(list(self.root.rglob("*.txt")))

    def test_legacy_duplicate(self):
        shutil.copyfile(data/"notes/20260322.md",self.inbox/"20260322.md")
        result=self.commit()
        self.assertEqual(result["items"][0]["status"],"同文跳过")
        self.assertEqual(result["new"],0)

    def test_revision_and_day(self):
        self.put("a.json",sample())
        first=self.commit()["batch"]
        old=records(self.root)[0]
        self.put("a.json",sample(text="改稿\n\n观察测试锚点",published="20260825"))
        self.put("b.json",sample(source="https://example.org/post/2",text="另一整理\n\n测试",changes=[]))
        result=self.commit()
        self.assertEqual(result["new"],2)
        self.assertEqual({i["status"] for i in result["items"]},{"同源新版本","同日并存"})
        self.assertNotEqual(result["batch"],first)
        self.assertIn(old,records(self.root))
        self.assertEqual(self.commit()["new"],0)

    def test_unknown_and_new_evidence(self):
        self.put("a.json",sample(published=None))
        self.commit()
        r=records(self.root)
        self.assertNotIn(r[0]["key"],str(views.select(end="20991231",extra=r)))
        self.assertIn(r[0]["key"],str(views.select(extra=r)))
        self.put("a.json",sample())
        self.assertEqual(self.commit()["items"][0]["status"],"同文补证")
        r=records(self.root)
        self.assertEqual(len(r),2)
        self.assertEqual(sum(visible(x,"20260824") for x in r),1)
        self.assertEqual(self.commit()["new"],0)

    def test_broken_batch(self):
        self.put("20260701.txt","有效样本")
        self.put("20260702.json",sample(published="20260230"))
        with self.assertRaises(ValueError): self.commit()
        self.assertFalse(self.root.exists())
        self.put("20260702.json",sample(changes=[dict(sample()["changes"][0],prior="ghost.1")]))
        with self.assertRaises(ValueError): self.commit()
        self.assertFalse(self.root.exists())
        self.put("20260702.json",sample(changes=[dict(sample()["changes"][0],line=2)]))
        with self.assertRaises(ValueError): self.commit()

    def test_atomic_and_tamper(self):
        self.put("example.json",sample())
        with patch("pathlib.Path.rename",side_effect=OSError("模拟写入中断")):
            with self.assertRaises(OSError):self.commit()
        self.assertEqual(records(self.root),[])
        self.commit()
        record=records(self.root)[0]
        record["path"].write_text("tampered",encoding="utf8")
        with self.assertRaises(ValueError):records(self.root)

    def test_views_and_cutoffs(self):
        topics=views.dataset([])
        self.assertEqual(len(topics),13)
        self.assertEqual(sum(len(x["events"]) for x in topics.values()),54)
        self.assertEqual((data.parent/"references/evolution.md").read_text("utf8"),
                         views.render(views.select(extra=[]),prefix="../"))
        self.assertNotIn("sequence.4",str(views.select("B3","20260415",extra=[])))
        self.assertIn("sequence.4",str(views.select("B3","20260416",extra=[])))
        self.assertNotIn("volume.2",str(views.select("B2","20260109",extra=[])))
        self.assertIn("volume.2",str(views.select("B2","20260110",extra=[])))
        self.assertNotIn("copper",views.select("铜",strict=True,extra=[]))
        self.assertIn("volume.2",str(views.select("B2",only_conflict=True,extra=[])))

    def test_command_line_and_revert(self):
        skill=self.home/"skill"
        shutil.copytree(data.parent,skill,ignore=shutil.ignore_patterns("updates","__pycache__","assets"))
        def run(script,*args,code=0):
            proc = run_skill_copy(skill, script, *args)
            self.assertEqual(proc.returncode,code,proc.stderr)
            return proc.stdout
        self.put("example.json",sample())
        args=(str(self.inbox),"--apply","--json")
        result=json.loads(run("update",*args))
        uid=result["items"][0]["version"]
        self.assertEqual(json.loads(run("update",*args))["new"],0)
        run("lookup","--at",uid+":W3","--end","20260823",code=2)
        self.assertIn("观察测试锚点",run("lookup","--at",uid+":W3","--end","20260824"))
        self.assertIn(uid,run("lookup","--source","测试整理者"))
        self.assertNotIn(uid,run("lookup","--source","测试整理者","--end","20260823"))
        self.assertIn(uid,run("note_history","观察测试锚点","--end","20260824"))
        self.assertIn(uid,run("views","铜","--end","20260824"))
        self.assertNotIn(uid,run("views","铜","--end","20260823"))
        self.assertIn(uid,run("update","--versions","20260822"))
        self.assertNotIn(uid,run("update","--versions","20260822","--end","20260823"))
        report=run("views","铜","--end","20260831")
        self.assertIn(uid+".md#W3",report)
        self.assertNotIn("../data/updates/",report)
        self.assertIn("../local/updates/"+result["batch"],report)
        self.assertFalse((skill/"data/updates").exists())
        folder=self.home/"local/updates"/result["batch"]
        folder.rename(self.home/"withdrawn")
        self.assertNotIn(uid,run("views","铜"))
        self.assertEqual(json.loads(run("update",*args))["batch"],result["batch"])


class UpstreamTests(unittest.TestCase):
    def test_index_and_revision(self):
        def fetch(url):
            if url==upstream.API:return b'{"sha":"a","truncated":false,"tree":[{"type":"blob","path":"test.md","sha":"new"}]}'
            if url.endswith("index.xml"):return b"<a><loc>https://zknowledge.site/sitemap-0.xml</loc></a>"
            if url.endswith(".xml"):return b"<a><loc>https://zknowledge.site/materials/A/b/</loc><loc>https://zknowledge.site/concept/b/</loc></a>"
            return b'<div id="wiki-content">hello <div>world</div></div>'
        old=dict(github=dict(commit="a",files={"test.md":"old"}),site={"/concept/b/":"old","/concept/a/":"obsolete"})
        report,new=upstream.scan(old,False,fetch)
        self.assertEqual(report["checked_bodies"],1)
        self.assertEqual({d["status"] for d in report["changes"]["site"]},{"新增","目录不再列出"})
        self.assertEqual(report["changes"]["github"][0]["status"],"修订")
        report,new=upstream.scan(new,True,fetch)
        self.assertEqual(report["changes"]["site"][0]["status"],"修订")
        report,_=upstream.scan(new,True,fetch)
        self.assertEqual(report["changes"],{"site":[],"github":[]})

    def test_failed_scan(self):
        def fail(url):raise OSError("network unavailable")
        old=dict(github=dict(commit="a",files={}),site={"/concept/a/":"old"})
        report,new=upstream.scan(old,True,fail)
        self.assertIsNone(new)
        self.assertEqual(report["changes"],{})
        self.assertEqual(len(report["errors"]),2)
        with self.assertRaises(ValueError):upstream.fingerprint(b"<div>wrong page</div>")

    def test_affected_topics(self):
        changes={"site":[{"key":"/concept/b2战法/"}]}
        upstream.annotate(changes)
        self.assertIn("B2",changes["site"][0]["review"])

    def test_git_fallback(self):
        old={"commit":"1"*40,"files":{"a.md":"old"}}
        with patch("upstream.subprocess.check_output",return_value=("1"*40+"\tHEAD\n").encode()):
            self.assertEqual(upstream.public_tree(old),old)

    def test_frozen_sources(self):
        snap=json.loads((data/"upstream.json").read_text("utf8"))
        self.assertEqual(len(snap["site"]),720)
        self.assertEqual(len(snap["github"]["files"]),122)
        self.assertEqual(snap["github"]["commit"],"4512a341cdfff41d475172618c60b5d5a0181fc4")


if __name__=="__main__":
    unittest.main(verbosity=2)
