"""四种自动任务的离线回归。所有模拟网络和私有数据限制在本次测试进程及临时目录。"""
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE),str(BASE/"zettaranc-research"/"scripts"),str(BASE/"tools")]

from automation_engine import Blocked, Retryable
import discovery
import knowledge
import quotes
from quotes import instant
from test_discovery import FEED, RSS, response
from test_desk_pools import series
from test_market import sample
from tools import local_backup
from tools.desk import archive, automation as manager, job_actions as actions, pools
import upstream
import workflow

NOW = instant("2026-12-12T06:00:00+08:00")
SLOT = {"date":"2026-12-11"}


class ActionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.local = self.root/"local"
        self.inbox = self.local/"automation/inbox"
        self.config = self.local/"knowledge/sources.json"
        for name in ("socket.getaddrinfo","urllib.request.urlopen"):
            guard = patch(name, side_effect=AssertionError("不得联网"))
            guard.start()
            self.addCleanup(guard.stop)

    def raw(self, kind, pool="", mode="csv"):
        return dict(id="0123456789abcdef", kind=kind, time="06:00", pool=pool, mode=mode, retries=1)

    def job(self, kind, pool="", mode="csv"):
        job = self.raw(kind,pool,mode)
        info = actions.inspect_job(self.root,job)
        self.assertEqual("",info["blocked"])
        return dict(job,scope=info["scope"],revision=info["revision"])

    def setup_pool(self, csv=False):
        pool = pools.handle("pool.save",dict(demo=False,name="模拟",basis="split",text="DRAM.US"),self.root)["pool"]
        if csv:
            pools.handle("pool.bars",dict(demo=False,id=pool["id"],revision=pool["revision"],
                         series=[series("DRAM"),series("SPY")]),self.root)
        return pool["id"]

    def put(self, path, value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value,ensure_ascii=False),"utf8")

    def activate(self, kind, pool=""):
        obj = dict(demo=False,job=self.raw(kind,pool))
        plan = manager.handle("automation.preview",obj,self.root,NOW)
        manager.handle("automation.enable",dict(obj,confirmed=True,token=plan["token"]),self.root,NOW)

    def test_real_poll_all_jobs_and_second_poll(self):
        key = self.setup_pool(csv=True)
        self.put(self.config,dict(feeds=[FEED]))
        self.put(self.inbox/"note.json",dict(title="候选",url="https://example.org/doc",summary="待核"))
        for kind in actions.LABELS:
            self.activate(kind,key if kind=="close" else "")
        with patch.object(discovery,"fetch_bytes",return_value=RSS) as fetch:
            results = manager.tick(self.root,NOW)
            self.assertEqual({r["kind"] for r in results},set(actions.LABELS))
            self.assertEqual({r["status"] for r in results},{"success"},results)
            self.assertEqual({r["status"] for r in manager.tick(self.root,NOW)},{"duplicate"})
            fetch.assert_called_once()
        for mode in ("live","inbox"):
            self.assertEqual(len(knowledge.history(self.local/"knowledge"/mode)),1)
        self.assertTrue(local_backup.latest(self.root))
        self.assertFalse((self.local/"updates").exists())

    def test_real_retry_with_safe_log(self):
        self.put(self.config,dict(searches=[dict(name="研究",query="不进活动记录",provider="bing")]))
        self.activate("knowledge")
        with patch.object(discovery,"fetch_bytes",side_effect=[OSError("秘密"),RSS]):
            self.assertEqual(manager.tick(self.root,NOW)[0]["status"],"retry")
            self.assertEqual(manager.tick(self.root,NOW+timedelta(minutes=1))[0]["status"],"success")
        logs = str(manager.board(self.root,NOW,False)["logs"])
        for term in ("秘密","不进活动记录"):
            self.assertNotIn(term,logs)
        self.assertEqual(len(knowledge.history(self.local/"knowledge/live")),1)

    def test_io_failure_not_retried(self):
        for kind, pool, mode, method in (("knowledge","","csv","knowledge.collect"),
                                         ("close",self.setup_pool(),"live","tools.desk.archive.generate")):
            with patch(method,side_effect=OSError("磁盘空间不足")):
                with self.assertRaisesRegex(Blocked,"本机文件"):
                    actions.perform(self.root,self.job(kind,pool,mode),SLOT,NOW)

    def test_automatic_market_redirect_checked_in_worker(self):
        job = self.job("close",self.setup_pool(),"live")
        def opener(handler):
            self.assertEqual(quotes.AUTOMATIC_LIVE.get(),"query1.finance.yahoo.com")
            handler.redirect_request(None,None,302,"",{},"https://other.example/redirect")
        with patch("urllib.request.build_opener",side_effect=opener) as build:
            with self.assertRaisesRegex(Blocked,"超出已确认范围"):
                actions.perform(self.root,job,SLOT,NOW)
            self.assertTrue(build.called)
        self.assertFalse(quotes.AUTOMATIC_LIVE.get())

    def test_preview_reads_nothing_private_by_default(self):
        with patch.object(actions,"_credential",side_effect=AssertionError("不应访问凭据")):
            for kind in actions.LABELS:
                info = actions.inspect_job(self.root,self.raw(kind))
                self.assertEqual(set(info),{"label","target","scope","market","warnings","revision","network","blocked"})
                self.assertEqual(bool(info["blocked"]),kind=="close")
                self.assertRegex(info["scope"],"^[a-f0-9]{64}$")
                self.assertEqual(bool(info["network"]),kind=="knowledge")
        self.assertFalse(list(self.root.iterdir()))

    def test_bad_sources_blocked_without_fallback(self):
        job = self.raw("knowledge")
        for body in (dict(searches=[dict(provider="other",name="测试",query="test")]),
                     dict(feeds=[dict(name="测试",url="https://127.0.0.1/rss")]),
                     dict(feeds=[dict(name="测试",url="https://example.org/feed?private=secret")]),
                     dict(upstream=True,password="secret")):
            self.put(self.config,body)
            info = actions.inspect_job(self.root,job)
            self.assertTrue(info["blocked"])
            self.assertNotIn("secret",str(info))
        self.config.write_text("{","utf8")
        self.assertTrue(actions.inspect_job(self.root,job)["blocked"])
        self.assertFalse((self.local/"knowledge/live").exists())

    def test_changed_scope_and_no_query_in_preview(self):
        self.put(self.config,dict(searches=[dict(name="公开",query="不进活动记录",provider="bing")]))
        job = self.job("knowledge")
        self.assertNotIn("不进活动记录",str(actions.inspect_job(self.root,job)))
        self.put(self.config,dict(searches=[dict(name="公开",query="不同关键词",provider="bing")]))
        with self.assertRaisesRegex(Blocked,"范围已改变"):
            actions.perform(self.root,job,SLOT,NOW)

    def test_credential_only_on_fixed_endpoint(self):
        self.put(self.config,dict(upstream=True,require_github_token=True))
        token = "simulated-value"
        with patch.dict(os.environ,{actions.TOKEN:""}):
            self.assertIn("凭据",actions.inspect_job(self.root,self.raw("knowledge"))["blocked"])
        with patch.dict(os.environ,{actions.TOKEN:token}):
            self.assertNotIn(token,str(actions.inspect_job(self.root,self.raw("knowledge"))))
            with patch.object(discovery,"_PublicConnection") as client:
                client.return_value.getresponse.return_value=response(302,Location="https://api.github.com/next")
                with self.assertRaisesRegex(ValueError,"跳转"):
                    discovery.fetch_bytes(upstream.API,github_token=token)
                self.assertEqual(client.call_count,1)
                self.assertIn("Authorization",client.return_value.request.call_args.kwargs["headers"])
                with self.assertRaisesRegex(ValueError,"认证"):
                    discovery.fetch_bytes("https://example.org/x",github_token=token)
                self.assertEqual(client.call_count,1)

    def test_redirect_cannot_expand_grant(self):
        with patch.object(discovery,"_PublicConnection") as client:
            client.return_value.getresponse.return_value=response(302,Location="https://other.example/feed")
            with self.assertRaisesRegex(ValueError,"范围"):
                discovery.fetch_bytes(FEED["url"],allowed_hosts=["rss.example"])
            self.assertEqual(client.call_count,1)
            self.assertNotIn("Authorization",client.return_value.request.call_args.kwargs["headers"])

    def test_knowledge_outage_then_recovery(self):
        self.put(self.config,dict(feeds=[FEED]))
        job = self.job("knowledge")
        home = self.local/"knowledge/live"
        with patch.object(discovery,"fetch_bytes",side_effect=OSError("private body")):
            with self.assertRaises(Retryable) as exc:
                actions.perform(self.root,job,SLOT,NOW)
            self.assertNotIn("private body",str(exc.exception))
        self.assertFalse(knowledge.history(home))
        with patch.object(discovery,"fetch_bytes",return_value=RSS):
            result = actions.perform(self.root,job,SLOT,NOW+timedelta(minutes=1))
        self.assertIn("待核 2 条",result)
        self.assertEqual(len(knowledge.history(home)),1)
        self.assertFalse((self.local/"updates").exists())

    def test_inbox_diff_without_approval(self):
        job = self.job("update")
        file = self.inbox/"study.json"
        home = self.local/"knowledge/inbox"
        item = dict(title="论文",published="2026-01-05",url="https://example.org/1",summary="旧的候选摘要")
        self.put(file,[item,item])
        self.assertIn("待核 1 条",actions.perform(self.root,job,SLOT,NOW))
        first, = knowledge.history(home)
        self.assertTrue((first/"report.md").is_file())
        self.assertEqual(len(knowledge.read(first/"review.json")),1)
        self.assertIn("待核 0 条",actions.perform(self.root,job,SLOT,NOW))
        self.put(file,dict(item,summary="经校对的新摘要"))
        self.assertIn("修订 1 条",actions.perform(self.root,job,SLOT,NOW))
        self.assertTrue(file.exists())
        self.assertFalse((self.local/"updates").exists())

    def test_long_note_and_invalid_inbox(self):
        job = self.job("update")
        path = self.inbox/"study.note.json"
        note = dict(title="记录",source="https://example.org/study",text="示例"*600)
        self.put(path,note)
        actions.perform(self.root,job,SLOT,NOW)
        self.put(path,dict(note,text=note["text"]+"仅尾段改写"))
        self.assertIn("修订 1 条",actions.perform(self.root,job,SLOT,NOW))
        for item in (dict(note,action="accept"),dict(note,published="20991231"),{"unexpected":"secret"}):
            self.put(path,item)
            with self.assertRaises(Blocked) as exc:
                actions.perform(self.root,job,SLOT,NOW)
            self.assertNotIn("secret",str(exc.exception))
        self.assertEqual(len(knowledge.history(self.local/"knowledge/inbox")),2)

    def test_close_reuses_verified_archive(self):
        key = self.setup_pool(csv=True)
        job = self.job("close",key)
        self.assertIn("日报已核验",actions.perform(self.root,job,SLOT,NOW))
        with patch.object(archive,"generate", side_effect=AssertionError("不可重复执行")):
            self.assertIn("未重复执行",actions.perform(self.root,job,SLOT,NOW))
        folder = self.root/actions.inspect_job(self.root,job)["target"]/SLOT["date"]
        other = dict(archive.read(folder,False),pools={"错误股票池":["DRAM.US"]})
        with patch.object(archive,"read",return_value=other):
            with self.assertRaisesRegex(Blocked,"股票池"):
                actions.perform(self.root,job,SLOT,NOW)
        (folder/"report.md").write_text("changed","utf8")
        with self.assertRaises(Blocked):
            actions.perform(self.root,job,SLOT,NOW)

    def test_changed_pool_rejected_and_no_live_fallback(self):
        key = self.setup_pool()
        for mode in ("csv","cache"):
            self.assertTrue(actions.inspect_job(self.root,self.raw("close",key,mode))["blocked"])
        job = self.job("close",key,"live")
        with self.assertRaises(Blocked):
            actions.perform(self.root,dict(job,revision="0"*64),SLOT,NOW)
        self.assertFalse((self.local/"workbench/reports").exists())

    def test_live_outage_does_not_seal_empty_daily(self):
        job = self.job("close",self.setup_pool(),"live")
        with patch("market.download",side_effect=OSError("private detail")):
            with self.assertRaises(Retryable):
                actions.perform(self.root,job,SLOT,NOW)
        self.assertFalse(workflow.AUTOMATIC_LIVE.get())
        folder = self.root/actions.inspect_job(self.root,job)["target"]/SLOT["date"]
        self.assertFalse(folder.exists())
        with patch("market.download",side_effect=sample):
            self.assertIn("日报已核验",actions.perform(self.root,job,SLOT,NOW))
        self.assertTrue(archive.read(folder,False)["live"])

    def test_backup_verified(self):
        self.put(self.local/"private-info.json",{"note":"不进日志"})
        result = actions.perform(self.root,self.job("backup"),SLOT,NOW)
        self.assertNotIn("不进日志",result)
        bundle = local_backup.latest(self.root)
        self.assertIn("private-info.json",local_backup._checked(bundle))
        self.assertIn(bundle.name,result)


if __name__=="__main__":
    unittest.main()
