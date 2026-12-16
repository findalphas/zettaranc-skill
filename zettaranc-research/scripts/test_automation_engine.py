"""只在临时目录执行。覆盖窗口、重试、进程竞争、异常退出和真实本地备份。"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import automation_engine as engine

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS.parents[1]))
from tools import local_backup


CHILD = """
import os, sys, json
sys.path.insert(0,sys.argv[1])
from automation_engine import run
from datetime import datetime
root, job, slot, now, action = sys.argv[2:]
def perform(*args):
    if action == "crash":
        os._exit(29)
    return "成功"
event = run(root, json.loads(job), json.loads(slot), datetime.fromisoformat(now), perform)
print(event["status"])
"""


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.now = datetime(2026,6,12,23,58,tzinfo=timezone(timedelta(hours=8)))
        self.job = dict(id="a"*16,kind="close",time="23:58",retries=3)
        self.slot = dict(date="2026-06-12",status="due",reason="已进入窗口",
                         end=(self.now+timedelta(minutes=30)).isoformat())
        self.perform = Mock(return_value="已完成")
        network = patch("urllib.request.urlopen",side_effect=AssertionError("禁止联网"))
        network.start()
        self.addCleanup(network.stop)

    def execute(self, minutes=0, seconds=0, **options):
        now = self.now + timedelta(minutes=minutes, seconds=seconds)
        event = engine.run(self.root,self.job,self.slot,now,self.perform,**options)
        self.assertEqual(set(event),engine.FIELDS)
        return event

    def child(self, action="normal"):
        return subprocess.run([sys.executable,"-I","-B","-X","utf8","-c",CHILD,str(SCRIPTS),
                               str(self.root),json.dumps(self.job),json.dumps(self.slot),self.now.isoformat(),action],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf8",timeout=20)

    def last(self):
        return engine.last(self.root,self.job["id"],self.slot["date"])

    def test_read_only_and_early_never_create_state(self):
        self.assertIsNone(self.last())
        self.assertEqual(engine.recent(self.root),[])
        self.slot["status"]="early"
        self.assertEqual(self.execute()["status"],"early")
        self.assertFalse(list(self.root.iterdir()))
        self.perform.assert_not_called()

    def test_success_survives_restart_and_is_scoped_to_slot_date(self):
        first = self.execute()
        self.assertEqual(first["status"],"success")
        self.assertEqual(self.last(),first)
        second = self.child()
        self.assertEqual((second.returncode,second.stdout.strip()),(0,"duplicate"),second.stderr)
        self.assertEqual(self.execute(minutes=8,resume=True)["status"],"duplicate")
        self.assertEqual(len(engine.recent(self.root)),2)
        self.perform.assert_called_once()
        self.slot.update(date="2026-06-13",end=(self.now+timedelta(days=2)).isoformat())
        self.assertEqual(self.execute(minutes=1440)["status"],"success")
        self.assertEqual(self.perform.call_count,2)
        self.assertEqual(engine.recent(self.root,1),[self.last()])

    def test_retry_backoff_and_waiting_survive_midnight(self):
        self.perform.side_effect = [engine.Retryable("模拟网络故障") for _ in range(3)] + ["成功"]
        for attempt, (trigger, retry) in enumerate(((0,1),(1,3),(3,7)),1):
            event = self.execute(trigger)
            self.assertEqual((event["status"],event["attempt"]),("retry",attempt))
            self.assertEqual(datetime.fromisoformat(event["retry_at"]),self.now+timedelta(minutes=retry))
            pending = self.execute(retry, seconds=-1)
            self.assertEqual(pending["status"],"waiting")
            self.assertEqual(self.last(),event)
        result = self.execute(7)
        self.assertEqual((result["status"],result["attempt"]),("success",4))
        self.assertEqual(self.perform.call_count,4)
        self.assertEqual([r["status"] for r in engine.recent(self.root,3)],["success","running","retry"])

    def test_retry_at_end_is_not_allowed(self):
        self.slot["end"] = (self.now+timedelta(minutes=1)).isoformat()
        self.perform.side_effect = engine.Retryable("临时不可用")
        event = self.execute()
        self.assertEqual(event["status"],"failed")
        self.assertFalse(event["retry_at"])
        self.assertIn("窗口",event["message"])
        self.assertEqual(self.execute(1)["status"],"duplicate")
        self.perform.assert_called_once()

    def test_exhaustion_and_intervening_block_never_reset_attempts(self):
        self.job["retries"]=1
        self.perform.side_effect = engine.Retryable("服务未响应")
        self.assertEqual(self.execute()["status"],"retry")
        self.slot.update(status="blocked",reason="需补凭据")
        self.assertEqual(self.execute(seconds=10)["status"],"blocked")
        self.slot["status"]="due"
        self.assertEqual(self.execute(seconds=20)["status"],"waiting")
        self.assertEqual(self.execute(1)["status"],"failed")
        self.assertIn("上限",self.last()["message"])
        self.assertEqual(self.last()["attempt"],2)
        self.assertEqual(self.execute(3,resume=True)["status"],"duplicate")
        self.assertEqual(self.perform.call_count,2)

    def test_skips_and_recovery(self):
        for status, message in (("calendar_unknown","无年度日历"),("blocked","凭据缺失")):
            self.slot.update(status=status,reason=message,end="")
            first = self.execute()
            self.assertEqual((first["status"],first["message"]),(status,message))
            self.assertEqual(first,self.execute(seconds=10))
        self.assertEqual(len(engine.recent(self.root)),2)
        self.perform.assert_not_called()
        self.slot.update(status="due",end=(self.now+timedelta(minutes=2)).isoformat())
        self.assertEqual(self.execute(1)["status"],"success")
        self.assertEqual([r["status"] for r in engine.recent(self.root)],
                         ["success","running","blocked","calendar_unknown"])

    def test_blocked_perform_needs_explicit_recovery(self):
        self.perform.side_effect = [engine.Blocked("缺少配置"),"已补齐"]
        self.assertEqual(self.execute()["status"],"blocked")
        self.assertEqual(self.execute(1)["status"],"duplicate")
        self.assertEqual(self.last()["message"],"缺少配置")
        self.assertEqual(self.execute(2,resume=True)["status"],"success")
        self.assertEqual(self.perform.call_count,2)

    def test_missed_retains_previous_block_reason(self):
        self.perform.side_effect = engine.Blocked("缺少资料")
        self.assertEqual(self.execute()["status"],"blocked")
        self.assertEqual(self.execute(30)["status"],"missed")
        self.assertEqual(engine.recent(self.root)[1]["message"],"缺少资料")
        self.assertEqual(self.execute(32,resume=True)["status"],"duplicate")
        self.perform.assert_called_once()

    def test_rest_is_explained_once(self):
        self.slot.update(status="rest",reason="模拟休市",end="")
        self.assertEqual(self.execute()["status"],"rest")
        self.slot["status"]="due"
        self.assertEqual(self.execute(minutes=10)["status"],"duplicate")
        self.assertEqual(len(engine.recent(self.root)),1)
        self.assertIn("休市",self.last()["message"])
        self.perform.assert_not_called()

    def test_lock_contends_across_threads_and_processes(self):
        with engine.guard(self.root):
            self.assertEqual(self.execute()["status"],"busy")
            with self.assertRaises(engine.Busy):
                with engine.guard(self.root):
                    self.fail("同一进程不应重入")
            child = self.child()
            self.assertEqual((child.returncode, child.stdout.strip()), (0,"busy"),child.stderr)
        self.assertIsNone(self.last())
        self.assertEqual(self.execute()["status"],"success")

    def test_config_checked_under_same_lock(self):
        def inactive(job, slot):
            with self.assertRaises(engine.Busy):
                with engine.guard(self.root):
                    self.fail("检查与执行间不得修改配置")
            return False
        self.assertEqual(self.execute(still_active=inactive)["status"],"paused")
        self.assertIsNone(self.last())
        self.perform.assert_not_called()

    def test_crash_never_replays_an_ambiguous_side_effect(self):
        dead = self.child("crash")
        self.assertEqual(dead.returncode,29,dead.stderr)
        self.assertEqual(self.last()["status"],"running")
        self.assertEqual(self.execute(1,resume=True)["status"],"duplicate")
        self.perform.assert_not_called()
        self.assertEqual(len(engine.recent(self.root)),1)

    def test_lost_final_write_keeps_durable_claim(self):
        def break_disk(*args):
            self.assertEqual(self.last()["status"],"running")
            return "已经写入"
        self.perform.side_effect=break_disk
        replace = os.replace
        def fail_second(tmp,dest):
            if dest.exists():
                raise OSError("模拟磁盘故障")
            replace(tmp,dest)
        with patch("automation_engine.os.replace", side_effect=fail_second):
            with self.assertRaises(OSError):
                self.execute()
        self.assertEqual(self.last()["status"],"running")
        self.assertEqual(self.execute(minutes=1)["status"],"duplicate")
        self.perform.assert_called_once()

    def test_unknown_errors_are_not_retried_or_exposed(self):
        self.perform.side_effect=RuntimeError("密码 SAMPLE_PLACEHOLDER")
        event = self.execute()
        self.assertEqual(event["status"],"failed")
        self.assertNotIn("SAMPLE_PLACEHOLDER",str(engine.recent(self.root)))
        self.assertEqual(self.execute(1)["status"],"duplicate")
        self.job["id"]="b"*16
        self.perform.side_effect=engine.Retryable("https://example.org/?token=SAMPLE_PLACEHOLDER")
        self.assertEqual(self.execute()["status"],"retry")
        self.assertNotIn("SAMPLE_PLACEHOLDER",str(engine.recent(self.root)))

    def test_integrity_failure_stops_new_execution(self):
        self.execute()
        path = next((self.root/"local"/"automation"/"events").glob("*.json"))
        path.write_bytes(path.read_bytes().replace(b"success",b"blocked"))
        with self.assertRaisesRegex(ValueError,"校验"):
            self.execute(1,resume=True)
        self.perform.assert_called_once()

    def test_unsafe_paths_and_input_validation(self):
        for invalid in ("../OUT", "x"*16, 42):
            with self.assertRaises(ValueError):
                engine.last(self.root,invalid,self.slot["date"])
        for key, val in (("retries",True),("retries",4),("kind","unlisted")):
            with self.assertRaises(ValueError):
                engine.run(self.root,dict(self.job,**{key:val}),self.slot,self.now,self.perform)
        with self.assertRaises(ValueError):
            engine.run(self.root,self.job,self.slot,self.now.replace(tzinfo=None),self.perform)
        self.assertFalse(list(self.root.iterdir()))
        self.slot["end"]=""
        self.assertEqual(self.execute()["status"],"blocked")
        self.perform.assert_not_called()

    def test_no_hardlinked_journal(self):
        folder = self.root/"local"/"automation"/"events"
        folder.mkdir(parents=True)
        victim = self.root/"sample.json"
        victim.write_bytes(b"original")
        os.link(victim,folder/(self.slot["date"]+"-"+self.job["id"]+".json"))
        with self.assertRaisesRegex(ValueError,"硬链接"):
            self.execute()
        self.perform.assert_not_called()
        self.assertEqual(victim.read_bytes(),b"original")

    def test_real_backup_succeeds_once_without_copying_temporary_files(self):
        self.job["kind"]="backup"
        local=self.root/"local"
        local.mkdir()
        (local/"sample.md").write_text("sample",encoding="utf8")
        def backup(job,slot):
            return "副本 " + local_backup.backup(root=self.root).name + " 已核验"
        self.perform.side_effect=backup
        self.assertEqual(self.execute()["status"],"success")
        self.assertEqual(self.execute(1)["status"],"duplicate")
        bundles=list((self.root/"private"/"backups").iterdir())
        self.assertEqual(len(bundles),1)
        self.assertIn(bundles[0].name,self.last()["message"])
        self.assertTrue(local_backup._checked(bundles[0]))
        self.assertFalse(list(local.rglob("*.lock")))
        self.assertEqual(len(engine.recent(self.root)),2)


if __name__ == "__main__":
    unittest.main()
