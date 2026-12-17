"""独立验证归档证据，使用内置模拟日线和隔离临时目录。"""
from contextlib import redirect_stderr, redirect_stdout
import gzip
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from casebook import encoded, sha
from portfolio import read, serialize, SKILL
import report_evidence as ev
import workflow


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.deny = patch("urllib.request.urlopen", side_effect=AssertionError("禁止联网"))
        self.deny.start()
        self.addCleanup(self.deny.stop)
        self.day = "2026-06-10"
        self.folder = self.root/self.day
        self.cfg = self.root/"config.json"
        self.cfg.write_bytes(encoded(dict(manifest=str(SKILL/"data"/"workflow-manifest.json"))))

    def daily(self, **options):
        return workflow.daily(self.cfg,self.day,self.root,**options)

    def test_230_uses_evidence_lock(self):
        baseline = self.daily()
        path = self.folder/"report.md"
        markdown = path.read_bytes()
        for version in ("2.3.0", "2.3.1", "2.3.2", "2.3.3", "2.3.4", "2.4.0", "2.5.0", "2.6.0", "2.7.0", "2.8.0", "2.9.0", "2.10.0", "2.11.0", "2.12.0", "2.12.1", "2.12.2", "2.13.0", "2.14.0", "2.15.0", "2.15.1", "2.16.0", "2.16.1"):
            with self.subTest(version=version):
                path.write_bytes(markdown)
                self.rewrite(self.folder, dict(baseline,version=version))
                self.assertEqual(ev.archived(self.folder)["version"],version)
                path.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    ev.archived(self.folder)

    def test_2160_week_month_and_tamper(self):
        self.check_periods("2.16.0")

    def test_2161_week_month_and_tamper(self):
        self.check_periods("2.16.1")

    def check_periods(self, version):
        baseline=self.daily()
        for freq in ("week","month"):
            path=self.root/(freq+"-"+self.day)
            path.mkdir()
            doc=path/"report.md"
            doc.write_bytes((self.folder/"report.md").read_bytes())
            self.rewrite(path,dict(baseline,version=version,frequency=freq))
            self.assertEqual(ev.archived(path,period=True)["version"],version)
            with self.assertRaises(ValueError):
                ev.archived(path)
            doc.write_bytes(b"edited")
            with self.assertRaises(ValueError):
                ev.archived(path,period=True)

    def rewrite(self, folder, item):
        raw = serialize(item)
        (folder/"report.json").write_bytes(raw)
        (folder/"digest").write_text(sha(raw),"ascii")

    def test_inputs_are_effective_not_future_or_private(self):
        report = self.daily()
        lock = report["evidence_lock"]
        self.assertEqual(lock["configuration"], report["configuration"])
        self.assertEqual(lock["knowledge"]["role"],"reference_only")
        self.assertFalse(lock["knowledge"]["local_read"])
        self.assertFalse(lock["knowledge"]["used_batches"])
        self.assertEqual(set(lock["versions"]),{"signal","context","registry","calendar","reference"})
        self.assertTrue(lock["versions"]["registry"]["version"])
        self.assertNotIn(str(self.root),str(lock))
        self.assertEqual(lock["casebook_sha256"],report["casebook_sha256"])
        self.assertEqual(lock["study"]["mode"],"pool")
        self.assertIsNone(lock["portfolio_events_sha256"])
        active = json.loads(gzip.decompress((self.folder/ev.INPUTS).read_bytes()))
        self.assertLess(len(active),len(report["rows"]))
        for token,rows in active.items():
            self.assertEqual(token,sha(encoded(rows)))
            self.assertEqual(rows[-1]["date"],self.day)
            self.assertNotIn("active",rows[-1])
            self.assertNotIn("tests",rows[-1])
        self.assertIn("未读取本地增量稿",(self.folder/"report.md").read_text("utf8"))

    def test_source_to_rule_signal_and_study(self):
        folder = self.root/"2026-06-09"
        workflow.daily(self.cfg,folder.name,self.root)
        record=ev.verify(folder,trace="W362",replay=True)["trace"]
        self.assertEqual(record["matched"],["B2-20"])
        self.assertEqual([r["id"] for r in record["rules"] if r["profile"]=="base"],["B2-01"])
        self.assertEqual(record["study_mode"],"pool")
        self.assertTrue(record["rows"])
        for row in record["rows"]:
            self.assertTrue(row["signal"]["type"].startswith("B2 "))
            self.assertTrue(row["counter"])
            self.assertEqual(row["study"]["label"],"证据不足")
        self.assertEqual(ev.verify(folder,trace="B2")["trace"]["rows"],record["rows"])
        with self.assertRaises(ValueError):
            ev.verify(folder,trace="W00000")

    def test_replay_needs_no_original_inputs(self):
        self.daily()
        self.cfg.unlink()
        result = ev.verify(self.folder,replay=True)
        self.assertTrue(result["replayed"])
        self.assertEqual(result["symbols"],5)
        self.assertFalse(result["changes"])

    def test_failed_inputs_never_make_a_signal(self):
        self.daily(strict=True,at=self.day+"T21:00:00Z")
        result = ev.verify(self.folder)
        self.assertGreater(result["blocked"],0)
        self.assertEqual(result["symbols"],0)
        with self.assertRaisesRegex(ValueError,"缺少可复算行情"):
            ev.verify(self.folder,replay=True)

    def test_body_tamper_blocks_daily_and_summary(self):
        self.daily()
        (self.folder/"report.md").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"正文"):
            ev.verify(self.folder)
        with self.assertRaisesRegex(ValueError,"正文"):
            workflow.summary(self.root,self.day,"week")

    def test_previous_reference(self):
        self.daily()
        later = self.root/"2026-06-11"
        workflow.daily(self.cfg,later.name,self.root)
        self.assertIn("已核对",ev.verify(later)["previous"])
        (self.folder/"report.md").write_text("changed","utf8")
        with self.assertRaises(ValueError):
            ev.verify(later)
        self.folder.rename(self.root/"detached")
        self.assertIn("只核对本期",ev.verify(later,replay=True)["previous"])

    def test_snapshot_tamper_rejected(self):
        self.daily()
        (self.folder/ev.INPUTS).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"快照"):
            workflow.archived(self.folder)

    def test_signal_tamper_rejected_on_replay(self):
        self.daily()
        item = read(self.folder/"report.json")
        item["rows"][0]["close"] += 1
        self.rewrite(self.folder,item)
        with self.assertRaisesRegex(ValueError,"复算"):
            ev.verify(self.folder,replay=True)

    def test_market_or_rule_revision_requires_original_environment(self):
        self.daily()
        for group in ("signal","calendar"):
            revised = dict(ev.versions(), **{group:{}})
            with patch("report_evidence.versions",return_value=revised):
                self.assertEqual(ev.verify(self.folder)["changes"],[group])
                with self.assertRaisesRegex(ValueError,"日历"):
                    ev.verify(self.folder,replay=True)

    def test_reference_update_does_not_change_signal(self):
        self.daily()
        revised = dict(ev.versions(), reference={}, registry={})
        with patch("report_evidence.versions",return_value=revised):
            result = ev.verify(self.folder,replay=True)
        self.assertTrue(result["replayed"])
        self.assertEqual(set(result["changes"]),{"reference","registry"})

    def test_configuration_drift_cli(self):
        self.daily()
        self.cfg.write_bytes(encoded(dict(manifest="changed")))
        out = StringIO()
        with redirect_stdout(out):
            status = ev.main([str(self.folder),"--json","--config",str(self.cfg)])
        self.assertEqual(status,1)
        self.assertEqual(json.loads(out.getvalue())["changes"],["configuration"])
        with redirect_stderr(StringIO()):
            self.assertEqual(ev.main([str(self.root/"missing")]),2)

    def test_old_reports_not_backfilled(self):
        self.folder.mkdir()
        obj = dict(as_of=self.day,version="2.2.0")
        self.rewrite(self.folder,obj)
        self.assertEqual(workflow.archived(self.folder),obj)
        self.assertTrue(ev.verify(self.folder)["legacy"])
        with self.assertRaisesRegex(ValueError,"旧报告"):
            ev.verify(self.folder,replay=True)
        self.assertFalse((self.folder/ev.INPUTS).exists())

    def test_summary_is_bound_to_the_daily_record(self):
        self.daily()
        result = workflow.summary(self.root,self.day,"week")
        folder = self.root/("week-"+self.day)
        self.assertEqual(ev.verify(folder)["days"],1)
        self.assertEqual(result["evidence_lock"]["daily"][0]["sha256"],
                         (self.folder/"digest").read_text("ascii"))
        item = read(self.folder/"report.json")
        item["live"] = True
        self.rewrite(self.folder,item)
        with self.assertRaisesRegex(ValueError,"日报"):
            ev.verify(folder)


if __name__=="__main__":
    unittest.main()
