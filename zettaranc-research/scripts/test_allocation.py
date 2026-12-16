"""组合研究完整批次、历史隔离、异常和复核演练。"""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import allocation as a
import quality


class AllocationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = quality.parse(a.DEMO.read_bytes())
        self.rows = self.data["records"]
        self.days = [r for r in self.rows if r["kind"] == "account"]

    def save(self):
        result = quality.preview(self.root, self.data)
        return quality.save(self.root, self.data, result["token"])["revision"]

    def demo(self, **kw):
        return a.run(self.root, dict(demo=True, **kw))

    def personal(self, **kw):
        return a.run(self.root, dict({"demo": False, "day": a.DAY, "q": "SIMBOOK"}, **kw))

    def test_complete_account(self):
        r = self.demo()
        b = r["book"]
        self.assertEqual((r["day"], r["at"], r["account"]), (a.DAY, a.AT, "SIMBOOK"))
        self.assertEqual(b["reconciliation"], "matched")
        self.assertEqual((b["coverage"], b["covered"], b["intervals"]), (1, 7, 7))
        self.assertEqual(b["funding"], 153105)
        self.assertEqual(b["cash_value"], 50591.335)
        self.assertEqual(b["nav"], 154947.985)
        self.assertEqual(b["pnl"], b["attribution"]["total"])
        self.assertEqual(b["attribution"]["residual"], 0)
        self.assertAlmostEqual(b["max_drawdown"], -.08340765, places=7)
        self.assertAlmostEqual(b["total_return"], .01432619, places=7)
        self.assertFalse(list(self.root.iterdir()))

    def test_income_and_fees_once(self):
        b = self.demo()["book"]
        self.assertAlmostEqual(b["attribution"]["income"], 240 * .9 + 32000 * .00508)
        self.assertAlmostEqual(b["attribution"]["fees"], -49.673)
        self.assertLess(b["attribution"]["selection"], 0)
        self.assertGreater(b["attribution"]["timing"], 0)
        self.assertAlmostEqual(sum(x["pnl"] for x in b["history"][1:]), b["pnl"])

    def test_overlap_and_nav(self):
        r = self.demo()
        risk = r["risk"]
        x = risk["exposures"][0]
        self.assertEqual((x["symbol"], x["direct"], x["indirect"]), ("600123.SH", 33880, 15532.725))
        self.assertEqual(risk["uncovered"], 3106.545)
        self.assertAlmostEqual(sum(x["total"] for x in risk["exposures"]) + risk["uncovered"],
                               r["book"]["invested_value"])
        self.assertEqual({x["key"] for x in risk["budgets"] if x["status"] == "超限"}, {"single", "loss"})
        self.assertAlmostEqual(risk["scenarios"][-1]["pnl"], -27969.130792)

    def test_earlier_mapping_excludes_later_revisions(self):
        r = self.demo(day="2026-06-09")
        self.assertEqual(r["risk"]["uncovered_ratio"], 0)
        self.assertTrue(all(x["date"] <= r["day"] for x in r["evidence"]))
        self.assertFalse(r["revisions"])
        self.assertEqual(len(r["risk"]["correlations"]), 6)
        self.assertEqual(r["book"]["history"][-1]["flow"], 8000)

    def test_partial_history(self):
        r = self.demo(at="2026-06-12T20:30:00+08:00")
        b = r["book"]
        self.assertEqual((b["covered"], b["intervals"]), (5, 7))
        self.assertIsNone(b["max_drawdown"])
        self.assertIsNone(b["total_return"])
        self.assertIsNone(b["attribution"])
        self.assertIsNotNone(b["history"][-1]["period_return"])
        self.assertEqual(b["nav"], self.demo()["book"]["nav"])
        self.assertIn("28.57%", r["markdown"])
        for x in r["risk"]["correlations"]:
            self.assertEqual(x["covered"], 5 if "123456.KS" in (x["left"], x["right"]) else 7)

    def test_exact_cutoffs_and_strict_collection(self):
        for strict, cutoff in ((False, "13:00"), (True, "13:30")):
            clock = ("12:59" if not strict else "13:29") + ":59.999999"
            before = self.demo(at="2026-06-12T" + clock + "Z", strict=strict)
            exact = self.demo(at="2026-06-12T" + cutoff + ":00Z", strict=strict)
            self.assertEqual((before["book"]["covered"], exact["book"]["covered"]), (5, 7))
            self.assertNotIn("补回", before["markdown"])
            self.assertIn("补回", exact["markdown"])
            self.assertEqual(len(exact["evidence"]), len(before["evidence"]) + 1)

    def test_mismatch_prevents_unsupported_conclusions(self):
        r = self.demo(day="2026-06-11")
        self.assertEqual(r["book"]["reconciliation"], "mismatch")
        self.assertEqual(r["book"]["differences"][0]["difference"], 5)
        self.assertTrue(all(x["status"] == "待核" for x in r["risk"]["budgets"] + r["risk"]["scenarios"]))
        self.assertNotIn("撤销重复", r["markdown"])
        self.assertIsNone(r["book"]["attribution"])

    def test_missing_last_price(self):
        self.days[7]["prices"]["600123.SH"] = None
        self.days[7]["reason"] = "缺价"
        self.save()
        r = self.personal()
        self.assertIsNone(r["book"]["nav"])
        self.assertIsNone(r["risk"]["uncovered_ratio"])
        self.assertTrue(all(x["nav"] is None for x in r["risk"]["scenarios"]))
        self.assertTrue(a.verify_report(self.root, r)["verified"])

    def test_missing_statement_not_matched(self):
        self.days[7]["statement"] = None
        self.save()
        r = self.personal()
        self.assertEqual(r["book"]["reconciliation"], "unchecked")
        self.assertIn("内部核算", r["markdown"])

    def test_no_unseen_account_fallback(self):
        for opts in (dict(q="UNKNOWN"), dict(day="2026-06-13"), dict(at="2026-06-12T18:00:00+08:00"),
                     dict(day="2026-06-99"), dict(at="2026-06-12T23:00"), dict(at="2026-06-11T08:00Z"),
                     dict(strict=1), dict(benchmark="B"), dict(vintage=a.AT), dict(revision="wrong")):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.demo(**opts)
        with self.assertRaises(ValueError):
            self.personal()

    def test_missing_entire_period(self):
        self.rows.remove(self.days[3])
        self.save()
        with self.assertRaisesRegex(ValueError, "不连续"):
            self.personal()

    def test_first_and_empty_limits(self):
        self.days[0].update(scenarios=[], limits={})
        self.save()
        r = self.personal(day="2026-06-02")
        self.assertEqual(r["book"]["intervals"], 0)
        self.assertIsNone(r["book"]["coverage"])
        self.assertFalse(r["risk"]["exposures"])
        self.assertFalse(r["risk"]["scenarios"])
        self.assertIn("首期仅入金", r["markdown"])

    def test_missing_identity_is_unknown(self):
        self.rows[:] = [x for x in self.rows if x["id"] != "F"]
        self.save()
        risk = self.personal()["risk"]
        self.assertAlmostEqual(risk["uncovered"], 1300 * 26.7 * .895)
        self.assertNotIn("0900.HK", [x["symbol"] for x in risk["exposures"]])
        self.assertEqual(next(x for x in risk["budgets"] if x["key"] == "single")["status"], "待核")

    def test_ticker_reuse_must_not_erase_etf_exposure(self):
        fund = next(x for x in self.rows if x["kind"] == "identity" and x["id"] == "F")
        old = dict(fund, date="2026-06-10", known="2026-06-10T09:00Z", collected="2026-06-10T09:10Z", state="delisted")
        self.rows.extend([old, dict(old, id="NEW", asset="stock", state="listed")])
        self.save()
        self.assertEqual(self.personal(day="2026-06-09")["risk"]["uncovered_ratio"], 0)
        with self.assertRaisesRegex(ValueError, "代码复用"):
            self.personal()

    def test_rename_with_stable_id(self):
        row = next(x for x in self.rows if x["kind"] == "identity" and x["id"] == "C")
        self.rows.append(dict(row, symbol="600456.SH", date=a.DAY, known=a.AT, collected=a.AT))
        self.save()
        with self.assertRaisesRegex(ValueError, "换码"):
            self.personal()

    def test_raw_split_and_corrected_basis(self):
        self.rows.append(dict(kind="action", id="C", date="2026-06-11", known="2026-06-10T12:00Z",
                              collected="2026-06-10T13:00Z", action="split", value=2, source="模拟拆股"))
        self.save()
        with self.assertRaisesRegex(ValueError, "拆并股"):
            self.personal()
        self.assertEqual(self.personal(day="2026-06-09")["book"]["covered"], 4)
        for row in self.days:
            for event in row["events"]:
                if event.get("symbol") == "600123.SH":
                    event["basis"] = "split"
        self.save()
        result = self.personal()
        self.assertTrue(any(x["kind"] == "action" for x in result["evidence"]))
        self.assertIn("split", result["markdown"])

    def test_foreign_account_and_irrelevant_assets_omitted(self):
        other = dict(self.days[0], id="OTHER", source="不相关组合来源")
        asset = dict(self.rows[0], id="ANOTHER", symbol="DEMO.US", source="无关证券", market="US", currency="USD")
        self.rows.extend([other, asset])
        self.save()
        r = self.personal()
        self.assertNotIn("不相关组合来源", str(r))
        self.assertNotIn("无关证券", str(r))
        self.assertEqual(r["evidence_hash"], self.demo()["evidence_hash"])
        self.assertNotEqual(r["revision"], self.demo()["revision"])

    def test_evidence_anchor(self):
        r = self.demo()
        self.assertEqual(len(r["reading"]), 6)
        for ref in r["reading"]:
            text = (a.DEMO.parent / "notes" / (ref["note"] + ".md")).read_text("utf8")
            self.assertIn(f'id="{ref["anchor"]}"', text)
        self.assertFalse(self.demo(strict=True)["reading"])

    def test_historical_batch_verifiable_after_reimport(self):
        old = self.save()
        first = self.personal()
        self.rows.pop()
        self.save()
        self.assertEqual(self.personal()["book"]["covered"], 5)
        self.assertEqual(first, self.personal(revision=old))
        self.assertTrue(a.verify_report(self.root, first)["verified"])
        with self.assertRaises(ValueError):
            self.personal(revision=old, vintage="2020-01-01T00:00:00Z")

    def test_evidence_integrity_and_cli(self):
        r = self.demo()
        self.assertEqual(quality.digest(r["evidence"]), r["evidence_hash"])
        self.assertEqual(quality.digest({k: v for k, v in r.items() if k not in ("markdown", "fingerprint")}),
                         r["fingerprint"])
        out = StringIO()
        with redirect_stdout(out):
            a.main(["--demo"])
        self.assertEqual(json.loads(out.getvalue()), r)
        self.assertEqual(out.getvalue().strip(), a.handle("allocation.run", {"demo": True}, self.root)["json_text"])
        changed = deepcopy(r)
        changed["risk"]["budgets"][1]["status"] = "范围内"
        with self.assertRaises(ValueError):
            a.verify_report(self.root, changed)

    def test_verify_file_and_non_overwrite(self):
        target = self.root / "check.json"
        with redirect_stdout(StringIO()):
            a.main(["--demo", "--out", str(target)])
        original = target.read_bytes()
        verify = StringIO()
        with redirect_stdout(verify):
            a.main(["--verify", str(target)])
        self.assertTrue(json.loads(verify.getvalue())["verified"])
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            a.main(["--demo", "--out", str(target)])
        self.assertEqual(target.read_bytes(), original)

    def test_frozen_public_examples(self):
        for name, day, hour in (("complete", "12", "23:00"), ("missing", "12", "20:30"), ("mismatch", "11", "23:00")):
            date = "2026-06-" + day
            r = self.demo(day=date, at=date + "T" + hour + ":00+08:00")
            original = {k: v for k, v in r.items() if k not in ("fingerprint", "markdown")}
            original["version"] = "2.9.0"
            original["fingerprint"] = quality.digest(original)
            path = a.DEMO.parents[2] / "examples/reports/allocation" / (name + ".md")
            self.assertEqual(path.read_bytes(), a.render(original).encode())


if __name__ == "__main__":
    unittest.main()
