"""以虚构资料测试完整结构报告、逐日取版、反证及可复现性。"""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import quality
import structure as s


class TestStructure(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.data = quality.parse(s.DEMO.read_bytes())
        self.rows = self.data["records"]
        guard = patch("urllib.request.urlopen", side_effect=AssertionError("结构研究不得联网"))
        guard.start()
        self.addCleanup(guard.stop)

    def save(self):
        token = quality.preview(self.root, self.data)["token"]
        return quality.save(self.root, self.data, token)["revision"]

    def read(self, q="PEAK.US", **options):
        return s.run(self.root, dict({"demo": True, "q": q, "benchmark": "MKT.US"}, **options))

    def local(self, q="PEAK", **options):
        options.setdefault("day", s.DAY)
        return self.read(q, demo=False, revision=self.save(), **options)

    def row(self, kind, uid="PEAK", day="2026-06-11"):
        return next(r for r in self.rows if (r["kind"], r["id"], r["date"]) == (kind, uid, day))

    def test_default_and_verification(self):
        r = s.run(self.root, dict(demo=True))
        self.assertEqual(r, self.read("PEAK"))
        self.assertEqual(r["at"], s.AT)
        self.assertEqual(r["history"][-1]["date"], s.DAY)
        self.assertEqual(len(r["history"]), 6)
        self.assertTrue(s.verify_report(self.root, r)["verified"])
        self.assertFalse(list(self.root.iterdir()))

    def test_failed_breakout_preserves_prior_observation(self):
        r = self.read()
        prior = self.read(day="2026-06-11")
        self.assertEqual(prior["phase"]["stage"], "拉升")
        self.assertEqual(prior["history"][-1], r["history"][-2])
        self.assertNotIn("假突破", prior["markdown"].split("## 方法对照")[0])
        self.assertNotIn("假突破", str(prior["history"]))
        self.assertIsNone(prior["phase"]["metrics"]["anchor_price"])
        p = r["phase"]
        self.assertEqual((p["stage"], p["pattern"]), ("待辨", "假突破"))
        self.assertEqual(p["metrics"]["anchor_price"], prior["phase"]["metrics"]["resistance"])
        self.assertEqual(p["metrics"]["anchor_price"], 104.42)
        self.assertNotEqual(p["metrics"]["anchor_price"], p["metrics"]["resistance"])

    def test_pullback_weakened(self):
        r = self.read("WAVE.US")
        self.assertEqual(r["history"][-2]["stage"], "洗盘")
        self.assertEqual(r["phase"]["stage"], "出货")
        self.assertEqual(r["phase"]["pattern"], "洗盘转弱")
        self.assertEqual(r["phase"]["metrics"]["anchor_price"], r["history"][-2]["support"])
        self.assertIn("原回踩防线失守", r["markdown"])

    def test_hypotheses_and_conflict(self):
        for uid, expected in (("LIFT","拉升"), ("BASE","建仓"), ("FALL","出货"), ("FLAT","待辨")):
            p = self.read(uid)["phase"]
            self.assertEqual(p["stage"], expected)
            self.assertEqual({h["name"] for h in p["hypotheses"]}, {"建仓", "洗盘", "拉升", "出货"})
            for h in p["hypotheses"]:
                self.assertTrue(all(h[k] for k in ("support","against","alternative","invalidation")))
        self.assertIn("方向相反", p["summary"])

    def test_market_rotation(self):
        path = self.read()["history"]
        self.assertEqual(path[-2]["breadth"], .75)
        self.assertAlmostEqual(path[-1]["breadth"], 2/7)
        self.assertEqual(path[-2]["etf_flow"], 2000000)
        self.assertEqual(path[-1]["etf_flow"], -8000000)
        self.assertEqual(path[-1]["covered"], 7)

    def test_reading_is_separate_and_anchored(self):
        r = self.read()
        self.assertEqual(len(r["phase"]["reading"]), 6)
        for row in r["phase"]["reading"]:
            note = s.DEMO.parent / "notes" / (row["note"] + ".md")
            self.assertIn('id="' + row["anchor"] + '"', note.read_text("utf8"))
        self.assertFalse(self.read(strict=True)["phase"]["reading"])
        self.assertEqual(len(s._reading("2025-03-02", s.qe._instant(s.AT), False)), 1)

    def test_strict_tape_revision(self):
        at = "2026-06-13T05:15:00+08:00"
        normal, strict = self.read(at=at), self.read(at=at, strict=True)
        self.assertLess(normal["bars"][-1]["net_flow"], 0)
        self.assertGreater(strict["bars"][-1]["net_flow"], 0)
        self.assertNotIn("同日资金方向更正", str(strict))
        self.assertNotEqual(strict["evidence_hash"], normal["evidence_hash"])
        self.assertEqual(normal["bars"], self.read(at="2026-06-13T05:30:00+08:00", strict=True)["bars"])

    def test_next_day_revision_does_not_redraw_frozen_history(self):
        self.rows.append(dict(self.row("tape"), known="2026-06-12T09:45:00-04:00",
                              collected="2026-06-12T09:46:00-04:00", net_flow=-1000, source="模拟次日修订"))
        r = self.local()
        old = self.read(demo=False, day="2026-06-11")
        self.assertEqual(r["history"][-2], old["history"][-1])
        self.assertEqual(r["history"][-2]["stage"], "拉升")
        self.assertEqual(r["bars"][-2]["net_flow"], -1000)
        self.assertGreater(old["history"][-1]["net_flow"], 0)
        self.assertNotIn("模拟次日修订", str(old))

    def test_no_retroactive_breakout(self):
        self.row("bar").update(known="2026-06-12T11:30:00-04:00", collected="2026-06-12T11:31:00-04:00")
        r = self.local()
        self.assertEqual(r["phase"]["pattern"], "前版待核")
        self.assertEqual(r["phase"]["stage"], "待辨")
        self.assertIsNone(r["phase"]["metrics"]["anchor_price"])
        self.assertNotIn("原突破失效", r["markdown"])
        self.assertNotIn("前一日突破未能守住", r["markdown"])

    def test_no_retroactive_washout(self):
        self.row("tape", "WAVE")["net_flow"] = -1000000
        r = self.local("WAVE")
        self.assertEqual(r["history"][-2]["stage"], "待辨")
        self.assertEqual(r["phase"]["pattern"], "回踩转弱")
        self.assertNotIn("洗盘转弱", r["markdown"])

    def test_price_revision_changes_level(self):
        new = dict(self.row("bar", day="2026-06-10"), known="2026-06-12T09:45:00-04:00",
                   collected="2026-06-12T09:46:00-04:00", high=108)
        self.rows.append(new)
        r = self.local()
        self.assertEqual(r["history"][-2]["resistance"], 104.42)
        self.assertEqual(r["phase"]["pattern"], "前版待核")

    def test_unknown_ticker_and_invalid_options(self):
        for obj in (dict(q="MKT"), dict(q=""), dict(q="XX"), dict(benchmark="PEAK"), dict(benchmark=1),
                    dict(demo=False), dict(demo=1), dict(strict="true"), dict(external=True),
                    dict(day="2026-02-30"), dict(at="2026-06-13"), dict(revision="1")):
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                self.read(**obj)

    def test_mismatched_benchmark_market(self):
        self.rows.append(dict(self.rows[0],kind="identity", id="HK", asset="etf", name="模拟港股基准",
                              symbol="02800.HK", currency="HKD", market="HK", aliases=[]))
        with self.assertRaises(ValueError):
            self.local(benchmark="HK")

    def test_no_exposure_outside_selected_stocks(self):
        self.row("tape","LIFT")["source"] = "另一只股票的非公开资料"
        self.assertNotIn("另一只股票的非公开资料", str(self.local()))
        r = self.local(benchmark="")
        self.assertTrue(all(row["id"] in {"PEAK", "US"} for row in r["evidence"]))
        self.assertFalse(r["market"]["members"])
        self.assertTrue(s.verify_report(self.root, r)["verified"])

    def test_no_unrelated_records_in_report(self):
        self.rows.append(dict(kind="financial", id="PEAK", date="2026-05-01", known="2026-06-01T00:00:00Z",
                              currency="USD", metric="其他资料", value=3, source="仅限内部参考"))
        self.assertNotIn("仅限内部参考", str(self.local()))

    def test_history_not_todays_pool(self):
        r = self.read(day="2026-06-03")
        self.assertEqual(r["history"][0]["total"], 7)
        self.assertEqual(r["history"][-1]["total"], 8)
        self.assertEqual({w["date"] for w in r["evidence"] if w["kind"] == "universe"},
                         {"2026-04-20", "2026-06-01"})

    def test_explicit_before_close(self):
        r = self.read(at="2026-06-12T23:59:00+08:00")
        self.assertEqual(r["phase"]["stage"], "待辨")
        self.assertIsNone(r["market"]["breadth"])
        self.assertFalse(r["bars"])
        self.assertIsNone(r["history"][-1]["close"])

    def test_missing_day_and_holiday(self):
        for r in (self.read("GAP"), self.read(day="2026-06-07")):
            self.assertEqual(r["phase"]["pattern"], "缺当日报价")
            self.assertEqual(r["phase"]["stage"], "待辨")
            self.assertFalse(r["bars"])
            self.assertFalse(any(x["date"] > r["day"] for x in r["evidence"]))

    def test_personal_versions_and_vintage(self):
        old = self.local(day=s.DAY)
        self.assertEqual(old["at"], s.AT)
        self.row("tape")["net_flow"] = -3000000
        new = self.local()
        self.assertNotEqual(new["revision"], old["revision"])
        self.assertEqual(s.verify_report(self.root, old)["revision"], old["revision"])
        self.assertEqual(s.handle("structure.list", {"demo": False}, self.root)["revision"], new["revision"])
        with self.assertRaises(ValueError):
            self.read(demo=False, vintage="2001-01-01T00:00:00Z")

    def test_escaped_markdown(self):
        self.row("tape")["source"] = "<script>bad()</script> | [a](b)"
        report = self.local()["markdown"]
        self.assertNotIn("<script>", report)
        self.assertNotIn("[a](b)", report)
        self.assertIn("&#124;", report)

    def test_modes_and_report_tampering(self):
        result = s.handle("structure.run", dict(demo=True), self.root)
        arg = dict(demo=True, report_text=result["json_text"])
        self.assertTrue(s.handle("structure.verify", arg, self.root)["verified"])
        with self.assertRaises(ValueError):
            s.handle("structure.verify", dict(arg,demo=False), self.root)
        report = json.loads(result["json_text"])
        report["phase"]["stage"] = "拉升"
        with self.assertRaises(ValueError):
            s.verify_report(self.root, report)
        with self.assertRaises(ValueError):
            s.verify_report(self.root, dict(report, schema="events-1"))

    def test_cli_round_trip(self):
        out = self.root / "study.json"
        args = ["--demo", "--q", "WAVE.US", "--out", str(out)]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            s.main(args)
            raw = out.read_bytes()
            self.assertEqual(json.loads(raw), self.read("WAVE"))
            s.main(["--verify", str(out)])
            with self.assertRaises(SystemExit):
                s.main(args)
            self.assertEqual(out.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
