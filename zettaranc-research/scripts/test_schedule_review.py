"""调度入口只在临时目录内模拟执行。"""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import schedule_review as s
from portfolio import SKILL, read
from quotes import instant


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.job = dict(task="close", market="US", time="07:30", name="us",
                        config=self.root/"watch.json", out=self.root/"archive")
        self.now = instant("2026-06-13T07:40:00+08:00")

    def test_offset_and_window(self):
        slot = s.slot(self.job, self.now)
        self.assertEqual((slot["status"], slot["as_of"]), ("due", "2026-06-12"))
        self.assertEqual(s.slot(self.job, instant("2026-06-12T23:28:00Z"))["status"], "early")
        self.assertEqual(s.slot(self.job, instant("2026-06-13T00:00:00Z"))["status"], "missed")

    def test_weekend_holiday_and_pre(self):
        self.assertEqual(s.slot(self.job, instant("2026-06-15T07:40:00+08:00"))["status"], "rest")
        self.assertEqual(s.slot(self.job, instant("2026-07-04T07:40:00+08:00"))["status"], "rest")
        slot = s.slot(dict(self.job, task="pre", market="CN", time="09:00"),
                      instant("2026-06-15T09:01:00+08:00"))
        self.assertEqual((slot["status"], slot["as_of"]), ("due", "2026-06-12"))

    def test_hk_wait_for_data(self):
        job = dict(self.job, time="16:30", market="HK")
        for minute, status in ((35, "early"), (41, "due")):
            self.assertEqual(s.slot(job, instant(f"2026-06-12T16:{minute}:00+08:00"))["status"], status)

    def test_period_dates_and_dependency(self):
        week = dict(self.job, task="week")
        slot = s.slot(week, self.now)
        self.assertEqual(slot["as_of"], "2026-06-12")
        self.assertEqual(s.run_job(week, slot, self.now), "missing_daily")
        item = s.slot(dict(self.job, task="month"), instant("2026-06-01T07:45:00+08:00"))
        self.assertEqual((item["as_of"], item["latest"]), ("2026-05-31", "2026-05-29"))

    def test_preview_does_not_run_or_create_files(self):
        plan = s.load_plan(SKILL/"data"/"schedule.json")
        result = s.tick(plan, self.now)
        self.assertEqual(len(result), 11)
        self.assertEqual([i["name"] for i in result if i["status"] == "due"], ["us-close"])
        with patch.object(s, "execute", side_effect=AssertionError):
            s.tick([self.job], self.now)
            status = s.tick([dict(self.job, live=True)], self.now, True)[0]["status"]
        self.assertEqual(status, "live_not_authorized")
        self.assertFalse(self.job["out"].exists())

    def test_bad_schedule_rejected(self):
        original = read(SKILL/"data"/"schedule.json")["jobs"][0]
        for changed in (dict(time="26:59"), dict(live=True, strict=True), dict(name="../bad"),
                        dict(task="pre"), dict(market="XX"), dict(live=1)):
            file = self.root/"jobs.json"
            file.write_text(json.dumps({"jobs":[dict(original, **changed)]}), encoding="utf8")
            with self.assertRaises(ValueError):
                s.load_plan(file)

    def test_existing_partial_and_lock(self):
        folder = self.job["out"]/".schedule"
        folder.mkdir(parents=True)
        lock = folder/"daily-2026-06-12.lock"
        lock.touch()
        self.assertEqual(s.tick([self.job], self.now, True)[0]["status"], "busy")
        lock.unlink()
        path = self.job["out"]/"2026-06-12"
        path.mkdir()
        (path/"report.json").write_text('{"partial":true}', encoding="utf8")
        self.assertEqual(s.tick([self.job], self.now, True)[0]["status"], "partial")

    def test_missing_input_and_timeout(self):
        self.assertEqual(s.tick([self.job], self.now, True)[0]["status"], "missing_config")
        self.job["config"].touch()
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("review", 1800)):
            self.assertEqual(s.tick([self.job], self.now, True)[0]["status"], "timeout")

    def test_one_off_offline_and_idempotence(self):
        job = dict(self.job, config=SKILL/"data"/"workflow.json")
        first = s.tick([job], self.now, True)[0]
        self.assertEqual(first["status"], "complete", first)
        report = job["out"]/"2026-06-12"/"report.json"
        before = report.read_bytes()
        self.assertEqual(s.tick([job], self.now, True)[0]["status"], "duplicate")
        self.assertEqual(report.read_bytes(), before)
        self.assertEqual(s.tick([dict(job, task="week")], self.now, True)[0]["status"], "complete")
        self.assertTrue((job["out"]/"week-2026-06-12"/"report.md").exists())


if __name__ == "__main__":
    unittest.main()
