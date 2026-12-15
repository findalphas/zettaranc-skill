"""离线验证自动发现、跨期引用、人工决定与有效版本，绝不读取真实个人增量。"""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta
from hashlib import sha1
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import knowledge as k
import knowledge_evidence as ev
import knowledge_sources as sources
import knowledge_store as store
import note_versions
import views


NOW = datetime(2026, 12, 15, 9, tzinfo=k.ZONE)


def sample(**changes):
    row = dict(title="量能", published="20260312", url="https://example.org/n",
               summary="讨论 B2 需要核对昨日与今天的成交量如何变化。")
    return dict(row, **changes)


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name).resolve()
        self.home = self.temp/"knowledge"
        self.root = self.home/"inbox"
        self.updates = self.temp/"updates"

    def scan(self, *rows, day=0):
        return k.collect(self.root, "inbox", dict(items=list(rows)), NOW+timedelta(days=day),
                         updates=self.updates)

    def decide(self, action="accept"):
        _, folder = self.scan(sample())
        draft = k.read(folder/"review.json")[0]
        draft.update(action=action, reason="核实原文", date="20260311", author="示例整理者",
                     text="已复核的原创样例。", changes=[dict(topic="volume",relation="补充",line=1,
                     prior="volume.2",claim="核查量能",condition="同口径成交量",counter="口径变化")])
        return draft

    def review(self, draft, **kwargs):
        return k.review(self.root,draft,updates=self.updates,**kwargs)

    def test_demo(self):
        config = dict(items=k.load("knowledge-demo.json"))
        with patch("discovery.fetch_bytes", side_effect=AssertionError):
            first, run = k.collect(self.home/"demo","demo",config,NOW)
            again, same = k.collect(self.home/"demo","demo",config,NOW)
        self.assertEqual(same, run)
        self.assertEqual(len(first["items"]),4)
        self.assertEqual(first["counts"]["duplicates"],1)
        self.assertEqual(first["counts"]["differences"],1)
        self.assertIn("B2 量增",first["conflicts"])
        self.assertEqual(first["validation"]["thresholds"],[20])
        self.assertFalse(self.updates.exists())
        self.assertIn("volume.1",[x["target"] for x in k.read(run/"links.json")])
        self.assertIn("证据不足",(run/"report.html").read_text("utf8"))
        with self.assertRaises(ValueError):
            k.review(self.home/"demo",{})

    def test_dedup_and_revision(self):
        first,_ = self.scan(sample())
        second,_ = self.scan(sample(url=sample()["url"]+"?utm_source=feed"))
        third,_ = self.scan(sample(summary="B3 实体不超过 4%。"))
        self.assertFalse(second["items"])
        self.assertEqual(third["items"][0]["before"],first["items"][0]["id"])
        self.assertEqual(third["counts"]["revised"],1)
        self.assertEqual(len(k.history(self.root)),3)

    def test_different_sources_same_text(self):
        first,_ = self.scan(sample())
        another,_ = self.scan(sample(url="https://example.net/two"))
        self.assertEqual(another["items"][0]["echo"],first["items"][0]["id"])
        self.assertEqual(another["items"][0]["status"],"同文另见")

    def test_queue_excludes_replaced_mirror(self):
        first,_ = self.scan(sample())
        items,_ = self.scan(sample(url="https://example.net/two",summary="不同源资料而非原来那段声明，具有足够的长度。"),
                            sample(summary="不同源资料而非原来那段声明，具有足够的长度。"),day=1)
        self.assertEqual(k.pending(self.root,"20261215"),first["items"])
        self.assertEqual(k.pending(self.root,"20261216"),items["items"])

    def test_chronology_and_relevance(self):
        result,_ = self.scan(sample(published="20261216"),
                    sample(kind="search",url="https://example.org/debt",title="天气"),
                    sample(url="https://example.org/unknown",published=None))
        self.assertEqual(result["counts"]["future"],1)
        self.assertEqual(result["counts"]["irrelevant"],1)
        self.assertEqual(result["items"][0]["grade"],"C")
        self.assertFalse(k.pending(self.root,"20261214"))
        self.assertFalse(k.trace("B2","20261215",365,result["items"],[])["pending"])
        with self.assertRaises(ValueError):
            self.scan(sample(),day=-1)

    def test_source_identity(self):
        book = ev.articles()["W362"]
        rows,_ = self.scan(sample(url=book["url"],published=book["date"]))
        self.assertEqual(rows["items"][0]["grade"],"A")
        mismatch,_ = self.scan(sample(url=book["url"],published="20260801"))
        self.assertEqual(mismatch["items"][0]["grade"],"C")

    def test_rule_scope(self):
        self.assertEqual(ev.extract("B1 要求 J 值低于 13。")[0]["baseline"],True)
        self.assertEqual(ev.extract("B3 实体不超过 4%。")[0]["baseline"],False)
        for text in ("B2 相对昨量至少多两成。","B2 成交量比昨天至少多20%。","B2 比昨日放量至少20%。"):
            self.assertEqual(ev.extract(text)[0]["value"],20)
        for value in ["B2 量增至少20%","B2 相对昨日五日均量增加至少20%","B2 成交量为昨日的至少20%",
                      "B2 昨量至少20%？","B2 成交量较昨日增加至少20%是否足够",
                      "B2 不再要求成交量较昨日增加至少20%","B1、B2 成交量较昨日增加至少20%"]:
            self.assertFalse(ev.extract(value),value)

    def test_partial_failure_keeps_good_and_retries(self):
        config = dict(feeds=[dict(name="不可用",url="https://example.org/feed")],items=[sample()])
        result,_ = k.collect(self.home/"live","live",config,NOW,fetch=lambda u: b"bad",updates=self.updates)
        self.assertTrue(result["errors"])
        self.assertEqual(len(result["items"]),1)
        runs = k.history(self.home/"live")
        self.assertFalse(k.schedule(config,runs,NOW)["due"])
        self.assertTrue(k.schedule(config,runs,NOW+timedelta(hours=1))["due"])

    def test_scheduled_skip_and_config_change(self):
        cfg = dict(items=[sample()],interval_days=7)
        root = self.home/"live"
        k.collect(root,"live",cfg,NOW,updates=self.updates)
        with patch("discovery.discover",side_effect=AssertionError):
            result, folder = k.collect(root,"live",cfg,NOW,due=True,updates=self.updates)
        self.assertIsNone(folder)
        self.assertFalse(result["due"])
        self.assertTrue(k.schedule(dict(cfg,limit=12),k.history(root),NOW)["due"])
        self.assertTrue(k.schedule(cfg,k.history(root),NOW+timedelta(days=7))["due"])

    def test_incomplete_baseline_and_removed_page(self):
        snapshot = k.load("upstream.json")
        stub = {"errors":["中断"], "changes":{"site":[dict(key="/concept/a/",status="目录不再列出",after=None)]}}
        with patch("upstream.scan",return_value=(stub,None)):
            items,_, baseline, offset = sources.sync(snapshot,23)
        self.assertEqual((items,baseline,offset),([],snapshot,23))

    def test_verified_upstream_changes(self):
        raw = "B2 量能示例".encode()
        sha = sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
        stub = dict(errors=[],changes={"github":[dict(key="sub/B2.md",status="修订",after=sha)]})
        with patch("upstream.scan",return_value=(stub,{"updated":True})):
            rows,_, baseline,_ = sources.sync({"site":{}},0,fetch=lambda u:raw)
            self.assertTrue(baseline["updated"])
            self.assertEqual(rows[0]["object"],sha)
            _, result, old,_ = sources.sync({"site":{}},0,fetch=lambda u:b"changed")
            self.assertTrue(result["errors"])
            self.assertEqual(old,{"site":{}})

    def test_same_page_and_feed_do_not_create_phantom_revision(self):
        config = dict(upstream=True,items=[sample(kind="rss")])
        page = sources.discovery.normalize_item(sample(kind="site",published=None,
                                 summary="这是正文的内容，与订阅中的较短摘录不同。"))
        page["object"] = "abcdef"
        info = dict(errors=[],changes={},github_after=None,site_pages=1,checked_bodies=1)
        def scan(day, pages):
            with patch("knowledge_sources.sync",return_value=(pages,info,{},0)):
                return k.collect(self.home/"live","live",config,NOW+timedelta(days=day),
                                 updates=self.updates)[0]
        first = scan(0,[page])
        self.assertEqual(len(first["items"]),1)
        self.assertEqual(first["items"][0]["subscription"]["kind"],"rss")
        self.assertFalse(scan(1,[])["items"])
        config["items"][0]["summary"] = "订阅的摘要已经修正。"
        self.assertEqual(scan(2,[])["counts"]["revised"],1)

    def test_integrity_and_exclusion(self):
        _,run = self.scan(sample())
        with k.exclusive(self.root):
            with self.assertRaises(ValueError):
                self.scan(sample())
        (run/"review.json").write_bytes(b"[]")
        with self.assertRaises(ValueError):
            self.scan(sample())

    def test_html_is_inert(self):
        _,run = self.scan(sample(title="&lt;script&gt; 打开",summary="<img src=x> 仅普通文字"))
        page = (run/"report.html").read_text("utf8")
        self.assertNotIn("<script",page)
        self.assertNotIn("<img",page)
        self.assertIn("default-src 'none'",page)

    def test_review_is_explicit_and_reversible(self):
        doc = self.decide()
        preview = self.review(doc)
        self.assertFalse(self.updates.exists())
        with self.assertRaises(ValueError):
            self.review(dict(doc,text="编辑过"),apply=True,expect=preview["expect"])
        done = self.review(doc,apply=True,expect=preview["expect"])
        self.assertEqual(len(k.records(self.updates)),1)
        self.assertEqual(done["batch"],preview["batch"])
        with self.assertRaises(ValueError):
            self.review(doc)
        r = views.select("B2",end="20260312",extra=k.records(self.updates))
        self.assertIn("核查量能",str(r))
        note_versions.change("disable",done["batch"],"信息更正",root=self.updates,apply=True)
        self.assertFalse(k.records(self.updates))
        note_versions.change("restore",done["batch"],"重新核实",root=self.updates,apply=True)
        self.assertEqual(len(k.records(self.updates)),1)

    def test_rejection_and_historical_queue(self):
        doc = self.decide("reject")
        with patch("knowledge_store.datetime") as clock:
            clock.now.return_value = NOW+timedelta(days=1)
            self.review(doc,apply=True,expect=k.digest(doc))
        self.assertFalse(k.records(self.updates))
        self.assertEqual(len(k.pending(self.root,"20261215")),1)
        self.assertFalse(k.pending(self.root,"20261216"))

    def test_recovery_after_interrupted_decision(self):
        doc = self.decide()
        with patch("knowledge_store.os.replace",side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                self.review(doc,apply=True,expect=k.digest(doc))
        with self.assertRaises(ValueError):
            self.review(dict(doc,action="reject"))
        result = self.review(doc,apply=True,expect=k.digest(doc))
        self.assertEqual(result["status"],"版本已存在")
        self.assertEqual(len(k.records(self.updates)),1)

    def test_recovery_after_committed_decision(self):
        doc = self.decide()
        fp = k.digest(doc)
        done = self.review(doc,apply=True,expect=fp)
        intent = self.root/".reviewing"
        intent.write_text(fp,"ascii")
        self.assertEqual(self.review(doc),done)
        with self.assertRaises(ValueError):
            self.review(doc,apply=True,expect="changed")
        self.assertTrue(intent.exists())
        self.assertEqual(self.review(doc,apply=True,expect=fp),done)
        self.assertFalse(intent.exists())
        self.assertEqual(len(k.records(self.updates)),1)

    def test_changed_source_and_stale_review(self):
        doc = self.decide()
        for d in [dict(doc,source="https://example.net/"), dict(doc,published=None),dict(doc,text="")]:
            with self.assertRaises(ValueError):
                self.review(d)
        self.scan(sample(summary="更新正文"))
        with self.assertRaises(ValueError):
            self.review(doc)

    def test_trace_and_context(self):
        report = k.trace("B3","20260415",1,[],[])
        self.assertNotIn("20260415:W2",str(report))
        report = k.trace("B3","20260416",1,[],[])
        self.assertIn("20260415:W2",str(report))
        result = k.trace("B2","20261215",90,[],[])
        self.assertIn("W362",str(result))
        self.assertIn("W365",str(result))
        self.assertFalse(any(g["recent"] for g in result["groups"]))

    def test_trace_raw_notes_and_approved_summaries(self):
        strict = k.trace("B2","20260415",90,[],[])
        self.assertNotIn("20260415:W2",str(strict["matches"]))
        self.assertNotIn("20260322:L33",str(strict["matches"]))
        recent = k.trace("B2","20260416",90,[],[],strict=False)["matches"]["recent"]
        self.assertIn("20260322:L33",str(recent))
        self.assertIn("20260415:W2",str(recent))
        doc = dict(self.decide(),changes=[],text="B2 单独复核量能方向")
        self.review(doc,apply=True,expect=k.digest(doc))
        extra = k.records(self.updates)
        self.assertFalse(k.trace("单独复核","20260311",30,[],extra)["matches"]["recent"])
        report = k.trace("单独复核","20260312",30,[],extra)
        self.assertEqual(report["matches"]["recent"][0]["kind"],"增量")
        self.assertIn("单独复核量能方向",k.render_trace(report))

    def test_command_line(self):
        def run(*args):
            out = StringIO()
            with redirect_stdout(out),redirect_stderr(StringIO()):
                code = k.main(list(args),home=self.home,updates=self.updates,now=NOW)
            self.assertEqual(code,0)
            return out.getvalue()
        with patch("discovery.fetch_bytes",side_effect=AssertionError):
            self.assertTrue(json.loads(run("plan"))["preview"])
            self.assertFalse(self.home.exists())
            with self.assertRaises(SystemExit):
                run("scan")
            path = self.temp/"input.json"
            path.write_bytes(store.encode([sample()]))
            run("scan","--input",str(path))
            self.assertEqual(len(json.loads(run("queue","--inbox"))),1)
            run("trace","B2","--days","90","--validate-b2")
            self.assertFalse(self.updates.exists())


if __name__ == "__main__":
    unittest.main()
