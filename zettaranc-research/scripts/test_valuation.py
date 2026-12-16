"""仅用公开虚构数据和隔离版本库复核每个估值入口。"""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import quality
import valuation as v


class TestValuation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.demo = quality.parse(v.DEMO.read_bytes())
        p = patch("urllib.request.urlopen", side_effect=AssertionError("估值不能联网"))
        p.start()
        self.addCleanup(p.stop)

    def save(self):
        token = quality.preview(self.root, self.demo)["token"]
        return quality.save(self.root, self.demo, token)["revision"]

    def study(self, **overrides):
        options = dict(demo=True, q="GROWTH", day=v.DAY, at=v.AT)
        options.update(overrides)
        return v.run(self.root, options)

    def test_growth_and_program_defaults(self):
        r = v.run(self.root, dict(demo=True))
        self.assertEqual(r, self.study(q="成长股"))
        self.assertEqual(r["statement"]["net_income"], 300)
        self.assertEqual(r["estimate"]["net_income"], 360)
        self.assertEqual(r["statement"]["version"], 2)
        self.assertAlmostEqual(r["market_cap"], 5200000000)
        self.assertAlmostEqual(r["ev"], 5020000000)
        self.assertAlmostEqual(r["metrics"]["pe"]["value"], 52 / 3)
        self.assertAlmostEqual(r["scenarios"][1]["pe_value"], 57.6)
        self.assertEqual(r["sensitivity"][4]["value"], r["scenarios"][1]["dcf_value"])
        self.assertTrue(any(i["delta"] == -50000000 for i in r["changes"]))
        self.assertIn("经营现金流", r["markdown"])
        self.assertIn("预测", r["markdown"])
        self.assertFalse((self.root / "local").exists())

    def test_cycle_loss_does_not_hide_denominator(self):
        r = self.study(q="CYCLE.US")
        self.assertEqual(r["assumptions"]["style"], "cycle")
        self.assertIsNone(r["metrics"]["pe"]["value"])
        self.assertTrue(r["metrics"]["pe"]["reason"])
        self.assertAlmostEqual(r["normalized"]["income"], 3850000000 * 400 / 4700)
        self.assertAlmostEqual(r["metrics"]["normalized_pe"]["value"], 3600000000 / r["normalized"]["income"])
        self.assertIn("归母净利润非正", r["markdown"])
        self.assertIn("终值", r["markdown"])
        self.assertEqual(len(r["sensitivity"]), 9)

    def test_strict_replay_intraday(self):
        cutoff = "2026-06-12T10:30:00+08:00"
        public = self.study(at=cutoff)
        collected = self.study(at=cutoff, strict=True)
        self.assertEqual(public["estimate"]["net_income"], 360)
        self.assertEqual(collected["estimate"]["net_income"], 410)
        self.assertNotEqual(public["fingerprint"], collected["fingerprint"])
        self.assertIsNone(collected["price"])
        self.assertIsNone(public["market_cap"])
        self.assertFalse(any(x["kind"] == "bar" for x in collected["evidence"]))
        self.assertFalse(any(c["kind"] == "estimate" for c in collected["changes"]))
        self.assertEqual(self.study(strict=True, at="2026-06-12T11:00:00+08:00")["estimate"]["version"], 2)

    def test_old_statement_and_invisible_revisions(self):
        r = self.study(day="2026-03-31", at="2026-03-31T12:00:00+08:00")
        self.assertTrue(all(quality._moment(x["known"]) <= quality._moment(r["at"]) for x in r["evidence"]))
        self.assertNotIn("GROWTH FY2026 盈利预测 · 修订", r["markdown"])
        self.assertNotIn("CYCLE", r["markdown"])

    def test_personal_revisions_cannot_leak(self):
        extra = next(row for row in self.demo["records"] if row["id"] == "CYCLE")
        extra["name"] = "其他证券私人资料"
        old = self.save()
        r = self.study(demo=False)
        self.assertNotIn(extra["name"], quality.encoded(r).decode())
        self.assertNotIn("CYCLE", quality.encoded(r).decode())
        extra["name"] = "另一版"
        new = self.save()
        self.assertNotEqual(old, new)
        self.assertEqual(v.verify_report(self.root, r)["revision"], old)
        self.assertEqual(self.study(demo=False)["evidence_hash"], r["evidence_hash"])
        self.assertNotEqual(self.study(demo=False)["fingerprint"], r["fingerprint"])
        self.assertEqual(self.study(demo=False, revision=old), r)
        self.assertEqual(v.handle("valuation.list", {"demo": False}, self.root)["revision"], new)
        self.assertFalse(v.handle("valuation.list", {"demo": True}, self.root)["revisions"])
        with self.assertRaises(ValueError):
            self.study(demo=False, vintage="2000-01-01T00:00:00Z")
        with self.assertRaises(ValueError):
            self.study(revision=old)

    def test_only_related_evidence_used(self):
        first = self.study()
        for row in self.demo["records"]:
            if row["kind"] == "bar" and row["date"] != v.DAY:
                row["close"] *= .5
        self.assertEqual(self.study(demo=False, revision=self.save())["evidence_hash"], first["evidence_hash"])
        for row in first["evidence"]:
            self.assertIn(row["id"], ("GROWTH", "US"))

    def test_tamper_detection(self):
        report = self.study()
        self.assertTrue(v.verify_report(self.root, report)["verified"])
        for key in ("fingerprint", "markdown", "basis", "evidence_hash", "version", "revision"):
            with self.assertRaises(ValueError):
                v.verify_report(self.root, dict(report, **{key: "changed"}))
        for field in ("evidence", "scenarios", "history", "sensitivity", "warnings"):
            with self.assertRaises(ValueError):
                v.verify_report(self.root, dict(report, **{field: []}))
        change = deepcopy(report)
        change["assumptions"]["scenarios"][0]["pe"] += 1
        with self.assertRaises(ValueError):
            v.verify_report(self.root, change)

    def test_custom_scenarios_reproducible(self):
        original = self.study()
        settings = deepcopy(original["assumptions"])
        settings["scenarios"][1]["wacc"] = .13
        after = self.study(assumptions=settings)
        self.assertEqual(original["evidence_hash"], after["evidence_hash"])
        self.assertNotEqual(original["fingerprint"], after["fingerprint"])
        self.assertLess(after["scenarios"][1]["dcf_value"], original["scenarios"][1]["dcf_value"])
        self.assertTrue(v.verify_report(self.root, after)["verified"])

    def test_legacy_and_etf(self):
        self.demo = quality.parse(quality.DEMO.read_bytes())
        self.save()
        for name in ("FUND", "MEMORY"):
            report = self.study(demo=False, q=name)
            self.assertTrue(all(x["value"] is None for x in report["metrics"].values()))
            self.assertTrue(report["warnings"])
            self.assertIn("statement", report["markdown"])
            self.assertTrue(v.verify_report(self.root, report)["verified"])

    def test_ui_json_exact_round_trip(self):
        r = v.handle("valuation.run", {"demo": True, "q": "CYCLE"}, self.root)
        exported = json.loads(r.pop("json_text"))
        self.assertEqual(r, exported)
        self.assertTrue(v.verify_report(self.root, exported)["verified"])
        self.assertFalse(list(self.root.iterdir()))

    def test_web_verify_mode_and_limits(self):
        text = v.handle("valuation.run", {"demo": True}, self.root)["json_text"]
        def verify(raw, demo=True):
            return v.handle("valuation.verify", dict(report_text=raw, demo=demo), self.root)
        self.assertTrue(verify(text)["verified"])
        for raw in ("", "{", " " * (6 * 1024 * 1024 + 1), "[1,2]", '{"q":"a","q":"b"}'):
            with self.assertRaises(ValueError):
                verify(raw)
        with patch.object(quality, "load", side_effect=AssertionError("不能访问个人库")):
            with self.assertRaises(ValueError):
                verify(text, False)
            with self.assertRaises(ValueError):
                verify(json.dumps(dict(json.loads(text), demo=False)))

    def test_invalid_arguments_and_missing_batch(self):
        self.assertEqual(v.handle("valuation.list", {"demo": False}, self.root)["revisions"], [])
        for changes in ({"demo": False}, {"q": ""}, {"strict": 1}, {"demo": 1},
                        {"vintage": "2026-03-12"}, {"at": "2026-01-01T08:00:00"},
                        {"day": "20260101"}, {"assumptions": {"style": "auto"}}, {"path": "../other"}):
            with self.assertRaises(ValueError):
                self.study(**changes)
        for action in ("valuation.save", "valuation.preview", "valuation.list"):
            with self.assertRaises(ValueError):
                v.handle(action, {}, self.root)

    def test_uncomparable_revision_does_not_quantify_change(self):
        for row in self.demo["records"]:
            if row["kind"] == "estimate" and row["id"] == "GROWTH" and row["known"].startswith("2026-06-12"):
                row["currency"] = "EUR"
                row["source"] = "<script>fake()</script> [打开](https://example.org) |"
        self.save()
        r = self.study(demo=False)
        self.assertNotIn("<script>", r["markdown"])
        self.assertNotIn("[打开](", r["markdown"])
        self.assertIsNone(r["metrics"]["forward_pe"]["value"])
        items = [x for x in r["changes"] if x["kind"] == "estimate"]
        self.assertTrue(items)
        self.assertTrue(all(not x["comparable"] and x["delta"] is None for x in items))

    def test_unit_conversion_avoids_false_downgrade(self):
        for row in self.demo["records"]:
            if row["id"] != "GROWTH":
                continue
            if row["kind"] == "estimate":
                revised = row["known"].startswith("2026-06-12")
                row.update(unit=1000000 if revised else 1, net_income=1.001 if revised else 1001000,
                           fcff=1.001 if revised else 1001000)
            if row["kind"] == "statement" and row["net_income"] == 300:
                row["shares"] = 110
        self.save()
        r = self.study(demo=False)
        self.assertNotIn("预测较上一可见版本下调", str(r["warnings"]))
        self.assertNotIn("net_income", [c["metric"] for c in r["changes"] if c["kind"] == "estimate"])
        self.assertIn("110.00 百万股", r["markdown"])

    def test_source_revision_corrupt(self):
        k = self.save()
        result = self.study(demo=False)
        (self.root / "local/quality" / (k + ".json")).write_bytes(b"{}")
        with self.assertRaises(ValueError):
            v.verify_report(self.root, result)
        self.assertTrue(self.study()["demo"])

    def test_cli_verify_custom_report_and_no_overwrite(self):
        path = self.root / "估值报告.json"
        settings = self.root / "settings.json"
        opts = self.study()["assumptions"]
        opts["years"] = 3
        settings.write_bytes(quality.encoded(opts))
        params = ["--demo", "--assumptions", str(settings), "--out", str(path)]
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            v.main(params)
            self.assertIn("已保存", out.getvalue())
            before = path.read_bytes()
            self.assertEqual(json.loads(before)["assumptions"]["years"], 3)
            v.main(["--verify", str(path)])
            self.assertIn('"verified":true', out.getvalue())
            for invalid in (params, ["--verify", str(path), "--demo"], ["--demo", "--style", "other"]):
                with self.assertRaises(SystemExit):
                    v.main(invalid)
            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
