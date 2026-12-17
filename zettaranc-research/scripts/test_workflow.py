"""从行情清单、采集适配器到不可覆盖的日报及汇总，离线执行。"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from casebook import encoded
from daily_evidence import frozen_study
from portfolio import DEMO, SKILL, read
from quotes import instant
import study
from test_market import sample
import workflow as w


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        deny = patch("urllib.request.urlopen", side_effect=AssertionError("禁止联网"))
        deny.start()
        self.addCleanup(deny.stop)
        self.root = Path(temp.name)
        self.out = self.root/"reports"
        self.config = self.root/"daily.json"
        self.manifest = self.root/"inputs.json"
        self.entries = read(SKILL/"data"/"workflow-manifest.json")
        for e in self.entries:
            for key in ("stock", "market", "sector"):
                if key in e:
                    e[key] = str(SKILL/"data"/e[key])
        self.cfg = dict(manifest=self.manifest.name)
        self.end = "2026-06-12"

    def daily(self, **kwargs):
        self.config.write_bytes(encoded(self.cfg))
        self.manifest.write_bytes(encoded(self.entries))
        return w.daily(self.config, self.end, self.out, **kwargs)

    def test_shared_pools_are_deduplicated(self):
        self.cfg["pools"] = {"科技":["sim1","sim2"], "观察":["sim1","sim3"]}
        out = self.daily()
        self.assertEqual(len(out["rows"]), 3)
        self.assertEqual(len(out["rows"][0]["pools"]), 2)
        self.assertEqual(len(out["markets"]), 2)
        self.assertEqual(sum(m["members"] for m in out["markets"]), 3)
        self.assertEqual(len(out["rows"][0]["score"]["parts"]), 8)
        self.assertTrue(all(s["label"] == "证据不足" for s in out["research"]["primary"]))

    def test_config_errors(self):
        self.cfg["pools"] = {"组1":["bad"]}
        with self.assertRaises(ValueError):
            self.daily()
        self.cfg.pop("pools")
        self.entries[1]["id"] = self.entries[0]["id"]
        with self.assertRaises(ValueError):
            self.daily()
        self.assertFalse(self.out.exists())

    def test_only_bad_security_blocked(self):
        self.entries[0]["stock"] = "missing.csv"
        result = self.daily()
        self.assertTrue(result["partial"])
        self.assertEqual(result["failures"][0]["id"], "sim1")
        self.assertEqual(len(result["rows"]), 4)
        self.assertNotIn(str(self.root), str(result["failures"]))

    def test_strict_blocks_later_snapshots(self):
        res = self.daily(strict=True, at="2026-06-12T21:00:00Z")
        self.assertTrue(res["partial"])
        self.assertFalse(res["rows"])
        self.assertFalse(res["markets"])
        self.assertEqual(len(res["failures"]), len(self.entries))

    def test_unavailable_close(self):
        self.entries = [self.entries[0]]
        out = self.daily(at="2026-06-12T15:00:00-04:00")
        self.assertIn("尚不可见", out["failures"][0]["reason"])

    def test_future_bars_do_not_change_signal(self):
        self.end = "2026-06-08"
        self.entries = [self.entries[0]]
        first = self.daily()["rows"][0]
        raw = Path(self.entries[0]["stock"]).read_text(encoding="utf8").splitlines()
        cut = self.root/"cut.csv"
        cut.write_text("\n".join([x for x in raw if x[:10] <= self.end or x.startswith("date,")])+"\n", encoding="utf8")
        self.entries[0]["stock"] = cut.name
        self.out = self.root/"replay"
        second = self.daily()["rows"][0]
        for key in ("close", "stage", "signal", "study", "score", "evidence", "plan"):
            self.assertEqual(first[key], second[key])
        self.assertTrue(first["signal"]["type"].startswith("B1 "))

    def test_future_flags_and_basis_do_not_block_daily_or_portfolio(self):
        from portfolio_risk import context
        self.end = "2026-06-10"
        original = self.entries[0]
        self.entries = [original]
        first = self.daily()["rows"][0]
        before = context(original, self.root, self.end)
        lines = Path(original["stock"]).read_text("utf8").splitlines()
        for role, field, value, reason in (("stock","close_flag","halt","停牌"),
                                           ("market","basis","split","口径"),
                                           ("sector","flag","halt","停牌")):
            with self.subTest(role=role):
                path = self.root/(role+".csv")
                raw = [lines[0]+","+field] + [line+","+(value if line.startswith("2026-06-11,") else "")
                                               for line in lines[1:]]
                path.write_text("\n".join(raw), "utf8")
                entry = dict(original, **{role:path.name})
                self.entries = [entry]
                self.out = self.root/role
                current = self.daily()["rows"][0]
                for key in ("stage","signal","score","study","plan"):
                    self.assertEqual(first[key], current[key])
                now = context(entry, self.root, self.end)
                self.assertEqual(before["signal"], now["signal"])
                self.assertEqual(before["closes"], now["closes"])
                self.assertNotEqual(before["hashes"][role], now["hashes"][role])
                self.end = "2026-06-11"
                self.assertIn(reason, self.daily()["failures"][0]["reason"])
                with self.assertRaisesRegex(ValueError, reason):
                    context(entry, self.root, self.end)
                self.end = "2026-06-10"

    def test_strict_still_checks_full_snapshot_against_observed_time(self):
        self.end = "2026-06-10"
        clock = self.end+"T22:00:00Z"
        self.entries = [dict(self.entries[0], observed_at=clock)]
        result = self.daily(strict=True, at=clock)
        self.assertFalse(result["rows"])
        self.assertIn("采集时间早于最后一行", result["failures"][0]["reason"])

    def test_casebook_and_study_failure_do_not_fabricate_evidence(self):
        self.cfg.update(casebook="absent", study="absent")
        result = self.daily()
        self.assertEqual({x["id"] for x in result["failures"]}, {"casebook","study"})
        self.assertTrue(all(not row["cases"] and not row["study"] for row in result["rows"]))

    def test_frozen_statistics_replayed_and_future_blocked(self):
        manifest = study.demo_inputs(self.root)
        plan = self.root/"plan.json"
        plan.write_bytes(encoded(dict(study.read_plan(study.DEFAULT), end="2026-05-29")))
        lock = self.root/"study.lock"
        target = self.root/"study"
        study.freeze(manifest, plan, lock)
        study.run(manifest, plan, lock, target)
        self.cfg["study"] = "study"
        self.end = "2026-06-10"
        row = self.daily()["rows"][0]
        self.assertEqual(row["study"]["signal"], "B3")
        cutoff = instant("2026-06-10T23:00:00Z")
        with self.assertRaisesRegex(ValueError, "早于"):
            frozen_study(target, "2026-05-29", False, cutoff, {}, True)
        with self.assertRaisesRegex(ValueError, "模拟"):
            frozen_study(target, self.end, False, cutoff, {}, False)
        with self.assertRaisesRegex(ValueError, "可见时间"):
            frozen_study(target, self.end, True, cutoff, {}, True)
        file = target/"statistics.json"
        obj = read(file)
        obj["primary"][0]["n"] = 9999
        file.write_bytes(encoded(obj))
        with self.assertRaisesRegex(ValueError, "重算"):
            frozen_study(target, self.end, False, cutoff, {}, True)

    def test_prior_statistics_do_not_score_new_reports(self):
        from casebook import sha
        manifest = study.demo_inputs(self.root)
        lock, target = self.root/"study.lock", self.root/"study"
        study.freeze(manifest, study.DEFAULT, lock)
        study.run(manifest, study.DEFAULT, lock, target)
        for field,reason in (("version","旧研究"),("engine.py","方法"),("price_math.py","方法")):
            obj = read(lock)
            if field == "version":
                obj[field] = "2.16.4"
            else:
                obj["code"][field] = "0"*64
            raw = encoded(obj)
            (target/"lock.json").write_bytes(raw)
            stats = target/"statistics.json"
            stats.write_bytes(encoded(dict(read(stats),lock=sha(raw))))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,reason):
                frozen_study(target, "2026-06-10", False, instant("2026-06-10T23:00:00Z"), {}, True)

    def test_live_adapter_and_offline_cache(self):
        self.cfg = dict(targets=[dict(id="t", symbol="SMH.US", sector="SOXX.US")])
        self.end = "2026-12-11"
        with patch("market.download", side_effect=sample) as network:
            first = self.daily(live=True)
        self.assertEqual(network.call_count, 3)
        self.assertFalse(first["partial"], first["failures"])
        self.assertEqual(first["rows"][0]["sector_symbol"], "SOXX.US")
        self.cfg["cache"] = str(self.out/".cache")
        self.out = self.root/"offline"
        second = self.daily(strict=True, at="2026-12-11T23:00:00Z")
        self.assertFalse(second["partial"], second["failures"])
        self.assertEqual(first["rows"][0]["score"], second["rows"][0]["score"])

    def test_default_no_network_and_failed_live(self):
        self.cfg = dict(targets=[dict(id="x", symbol="ABC.US")])
        with patch("market.download", side_effect=OSError("不可用")) as get:
            self.assertTrue(self.daily()["partial"])
            self.assertFalse(get.called)
            self.out = self.root/"new"
            self.assertTrue(self.daily(live=True)["partial"])
            self.assertTrue(get.called)
        with self.assertRaises(ValueError):
            self.daily(live=True, strict=True)

    def test_immutable_and_corrupt_history(self):
        self.end = "2026-06-09"
        self.daily()
        with self.assertRaises(w.Duplicate):
            self.daily()
        file = self.out/self.end/"report.json"
        file.write_bytes(file.read_bytes()+b" ")
        self.end = "2026-06-10"
        with self.assertRaisesRegex(ValueError, "校验"):
            self.daily()

    def test_portfolio_difference_visible(self):
        statement = read(DEMO/"statement.json")
        statement["shares"]["SIM.US"] = 139
        (self.root/"bad.json").write_bytes(encoded(statement))
        self.cfg["portfolio"] = dict(ledger=str(DEMO/"ledger.json"), statement="bad.json")
        result = self.daily()
        self.assertTrue(result["partial"])
        self.assertEqual(result["portfolio"]["reconciliation"]["differences"][0]["difference"], 1)
        md = (self.out/self.end/"report.md").read_text("utf8")
        self.assertIn("暂停持仓判断", md)
        self.assertNotIn("已观察 10 根", md)

    def test_notes_and_rotation(self):
        self.end = "2026-06-09"
        self.daily()
        self.end = "2026-06-10"
        self.cfg["notes"] = "notes-{date}.json"
        (self.root/"notes-2026-06-10.json").write_bytes(encoded(dict(date=self.end, notes={"sim1":"观察"})))
        result = self.daily()
        self.assertEqual(result["tracking"]["changes"][0]["review_note"], "观察")
        self.assertTrue(all(s["rotation"] == 0 for s in result["sectors"]))

    def test_demo_to_period_and_portfolio(self):
        last = w.demo(self.out)
        self.assertFalse(last["partial"])
        self.assertEqual(last["portfolio"]["reconciliation"]["status"], "matched")
        self.assertEqual(last["portfolio"]["lots"][1]["hit"], "2026-06-04")
        reports = [w.archived(p) for p in w.archives(self.out, "2026-06-08", self.end)]
        self.assertEqual(len(reports), 5)
        self.assertEqual({r["signal"]["type"].split()[0] for d in reports for r in d["rows"] if r["is_new"]},
                         {"B1", "SB1", "超级B1", "B2", "B3"})
        self.assertTrue(reports[2]["rows"][0]["cases"]["controls"])
        for d in reports:
            for r in d["rows"]:
                for match in r["cases"]["nearest"]:
                    self.assertLessEqual(match["outcome"]["through"], d["as_of"])
        for freq in ("week", "month"):
            totals = read(self.out/(freq+"-"+self.end)/"report.json")
            self.assertEqual(totals["count"], 5)
            self.assertGreater(totals["counts"]["失效"], 0)
            self.assertTrue(totals["account_checks"])

    def test_cli_exit_codes_and_no_raw_output(self):
        script = SKILL/"scripts"/"workflow.py"
        cmd = [sys.executable, "-B", "-X", "utf8", str(script), "run", "--out", str(self.out),
               "--as-of", self.end, "--config", str(SKILL/"data"/"workflow.json"), "--strict"]
        first = subprocess.run(cmd, capture_output=True)
        self.assertEqual(first.returncode, 1)
        self.assertNotIn(b"SIM.US", first.stdout)
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 3)
        with self.assertRaises(ValueError):
            w.summary(self.root/"empty", self.end, "week")


if __name__ == "__main__":
    unittest.main()
