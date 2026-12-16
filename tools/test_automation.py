"""工作台、CLI 与同一台机器上多个工作进程共用的自动化约束。"""
from datetime import datetime, timedelta
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT),str(ROOT/"zettaranc-research/scripts")]
from tools.desk import automation as a
from tools.desk.server import LocalServer


def moment(day="2026-06-12", hhmm="15:45"):
    return datetime.fromisoformat(day+"T"+hhmm+"+08:00")


def example(**kwargs):
    return dict(dict(kind="close", pool="a"*16, mode="csv", retries=2, time="15:45"), **kwargs)


class ScheduleTests(unittest.TestCase):
    def test_calendar_and_earliest_data(self):
        job = example(time="09:00")
        item, last = a.schedule(job, "CN", moment(hhmm="15:29"))
        self.assertEqual(item["status"], "early")
        self.assertTrue(item["start"].endswith("15:30:00+08:00"))
        self.assertIsNone(last)
        self.assertEqual(a.schedule(job, "CN", moment(hhmm="16:00"))[0]["status"],"missed")
        item = a.schedule(job, "HK", moment("2026-12-24","12:50"))[0]
        self.assertIn("12:40", item["start"])

    def test_us_day_and_dst(self):
        for day, target, hour in [("2026-06-12","2026-06-11","04:30"),
                                  ("2026-12-10","2026-12-09","05:30")]:
            item = a.schedule(example(time="02:00"), "US", moment(day, hour))[0]
            self.assertEqual((item["status"],item["date"]), ("due",target))
            self.assertTrue(item["local"].startswith(target+"T16:30"))

    def test_market_gap_and_holidays(self):
        job = example(time="15:00")
        item = a.schedule(job, "KR", moment("2026-11-19","15:00"))[0]
        self.assertIn("16:00:00", item["next"])
        self.assertEqual(a.schedule(job, "US", moment("2026-06-15"))[0]["status"], "rest")
        item = a.schedule(job,"KR",moment("2027-02-02"))[0]
        self.assertEqual((item["status"],item["next"]),("calendar_unknown",""))
        self.assertIn("2027",item["reason"])

    def test_midnight_and_retry(self):
        job = a.normalize(example(kind="backup",time="23:50"))
        now = moment("2026-06-13","00:10")
        state = {"status":"retry","retry_at":(now+timedelta(minutes=2)).isoformat()}
        item = a.schedule(job,"",now,lookup=lambda *_:state)[0]
        self.assertEqual((item["status"],item["date"]), ("due","2026-06-12"))
        self.assertEqual(item["next"],state["retry_at"])

    def test_bad_config(self):
        for kw in (dict(retries=True),dict(retries=4),dict(time="24:11"),dict(kind="process"),
                   dict(pool=".."),dict(mode="external")):
            with self.assertRaises(ValueError):
                a.normalize(example(**kw))


class BoardTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root/"SHA256SUMS").write_bytes(b"")
        self.info = dict(label="收盘复盘",market="CN",network=[],scope="test",target="local",
                         warnings=[],blocked="",revision="one")
        for key, value in (("inspect_job", self.info), ("perform", "归档完成")):
            mock = patch.object(a.job_actions, key, return_value=value)
            setattr(self, key, mock.start())
            self.addCleanup(mock.stop)
        self.now = moment()

    def call(self, action, **kw):
        return a.handle("automation."+action,dict({"demo":False},**kw),self.root,self.now)

    def activate(self, **kw):
        job = example(**kw)
        result = self.call("preview", job=job)
        self.call("enable",job=job,confirmed=True,token=result["token"])
        return result["job"]["id"]

    def test_demo_and_preview_do_not_write(self):
        start = list(self.root.rglob("*"))
        jobs = self.call("list",demo=True)["jobs"]
        self.assertEqual([item["job"]["kind"] for item in jobs],list(a.engine.KINDS))
        self.assertFalse(any(item["job"]["active"] for item in jobs))
        self.assertIn("未加密", "".join(jobs[-1]["warnings"]))
        self.call("preview",job=example())
        self.assertFalse(a.tick(self.root,self.now))
        self.assertEqual(list(self.root.rglob("*")),start)
        with self.assertRaises(ValueError):
            self.call("enable",job=example(),confirmed=True,demo=True)

    def test_token_is_bound_to_config_date_and_scope(self):
        obj = example()
        val = self.call("preview",job=obj)
        with self.assertRaises(ValueError):
            self.call("enable", job=obj,token=val["token"])
        for x in (example(time="15:39"),example(retries=1),example(mode="live")):
            with self.assertRaises(ValueError):
                self.call("enable",job=x,token=val["token"],confirmed=True)
        self.info["scope"]="changed"
        with self.assertRaises(ValueError):
            self.call("enable",job=obj,confirmed=True,token=val["token"])
        self.info["scope"]="test"
        self.now += timedelta(days=1)
        with self.assertRaises(ValueError):
            self.call("enable",job=obj,confirmed=True,token=val["token"])

    def test_deduplicate_restart_and_pause(self):
        uid = self.activate()
        with LocalServer(self.root) as server:
            board = server.dispatch("automation.list",dict(demo=False))
            self.assertTrue(board["jobs"][0]["job"]["active"])
            with self.assertRaises(ValueError):
                server.dispatch("settings.start",dict(demo=False))
        self.assertEqual(a.tick(self.root,self.now)[0]["status"],"success")
        self.assertEqual(a.tick(self.root,self.now)[0]["status"],"duplicate")
        self.activate(time="15:40")
        self.assertEqual(a.tick(self.root,self.now)[0]["status"],"duplicate")
        self.perform.assert_called_once()
        self.call("pause", id=uid)
        self.assertEqual(a.tick(self.root,self.now),[])
        self.activate()
        self.call("stop")
        self.assertFalse(self.call("list")["jobs"][0]["job"]["active"])

    def test_manual_change_never_enables_network(self):
        uid = self.activate()
        jobs = a._read(self.root,"plans.json")
        jobs[uid]["mode"] = "live"
        a._write(self.root,"plans.json",jobs)
        self.assertEqual(a.tick(self.root,self.now),[])
        self.perform.assert_not_called()

    def test_changed_scope_or_missing_credential(self):
        self.activate()
        self.info["revision"]="two"
        self.assertEqual(a.tick(self.root,self.now)[0]["status"],"blocked")
        self.info["revision"]="one"
        self.info["blocked"]="缺少凭据"
        self.assertIn("凭据",a.tick(self.root,self.now)[0]["message"])
        self.perform.assert_not_called()
        self.info["blocked"]=""
        self.assertEqual(a.tick(self.root,self.now)[0]["status"],"success")

    def test_stop_within_tick(self):
        self.activate()
        self.activate(kind="backup")
        def stop(*_):
            self.call("stop")
            return "本次执行完成"
        self.perform.side_effect=stop
        self.assertEqual([e["status"] for e in a.tick(self.root,self.now)],["success","paused"])
        self.perform.assert_called_once()

    def test_no_duplicate_retry(self):
        self.activate()
        self.perform.side_effect=[a.engine.Retryable("连接超时"),"已恢复"]
        first=a.tick(self.root,self.now)[0]
        self.assertEqual(first["status"],"retry")
        self.assertEqual(a.tick(self.root,self.now)[0]["status"],"waiting")
        self.assertEqual(a.tick(self.root,self.now+timedelta(minutes=1))[0]["status"],"success")
        self.assertEqual(self.perform.call_count,2)
        events = self.call("list")["logs"]
        self.assertEqual([r["attempt"] for r in events if r["status"]=="running"], [2,1])

    def test_callback_blocked_moves_to_next_session(self):
        self.activate()
        self.perform.side_effect=a.engine.Blocked("该报告已有更新版本")
        a.tick(self.root,self.now)
        item=self.call("list")["jobs"][0]
        self.assertEqual(item["last"]["status"], "blocked")
        self.assertTrue(item["slot"]["next"].startswith("2026-06-15"))
        a.tick(self.root,self.now)
        self.perform.assert_called_once()

    def test_restore_plan_without_receipt_stays_paused(self):
        self.activate()
        with TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            a._write(root,"plans.json",a._read(self.root,"plans.json"))
            self.assertEqual(a.tick(root,self.now),[])
            self.assertFalse((root/"private").exists())

    def test_cli_read_only_demo(self):
        out = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8",
                                       str(ROOT/"tools/automation.py"),"list","--demo"])
        self.assertEqual([item["label"] for item in json.loads(out)["jobs"]][-2:],
                         ["运行数据备份","原始资料备份"])

    def test_cli_vault_demo(self):
        out = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8",
                                       str(ROOT/"tools/automation.py"), "preview", "--demo",
                                       "--kind", "vault", "--time", "22:00"])
        plan = json.loads(out)
        self.assertEqual((plan["job"]["kind"],plan["job"]["active"],plan["network"]),("vault",False,[]))
        self.assertIn("模拟",plan["target"])


if __name__ == "__main__":
    unittest.main()
