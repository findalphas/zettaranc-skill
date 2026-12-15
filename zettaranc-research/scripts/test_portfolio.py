"""离线核算与持仓边界。全部输入由公开演示数据构造。"""
from decimal import Decimal as D
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from portfolio import DEMO, SKILL, evaluate, guarded, read, serialize
from portfolio_report import render
from portfolio_risk import mark


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.data = read(DEMO / "ledger.json")
        self.events = self.data["events"]
        self.end = "2026-06-12"
        self.manifest = DEMO / "manifest.json"
        self.statement = read(DEMO / "statement.json")

    def review(self, prior=None):
        return evaluate(self.data, self.end, self.manifest, self.statement, prior)

    def test_split_books_and_cash(self):
        out = self.review()
        usd, hkd = (out["currencies"][k] for k in ("USD", "HKD"))
        self.assertEqual(out["reconciliation"]["status"], "matched")
        self.assertEqual(usd["cash"], D("3557.4"))
        self.assertEqual(hkd["cash"], 797)
        self.assertEqual(usd["books"]["core"]["pnl"], 87)
        self.assertEqual(usd["books"]["trade"]["pnl"], D("-17.6"))
        self.assertEqual(usd["securities"]["SIM.US"]["trade"]["pnl"], D("-30.8"))
        self.assertEqual(out["lots"][0]["pnl"], 87)
        self.assertEqual(usd["nav"], D("5069.4"))
        self.assertEqual(hkd["nav"], 1877)
        self.assertEqual(usd["fees"], D("2.6"))

    def test_partial_and_closed(self):
        c, t, _, closed = self.review()["lots"]
        self.assertEqual((c["shares"], t["shares"]), (100, 40))
        self.assertEqual(t["cost"], D("456.4"))
        self.assertEqual(t["realized"], D("-6.4"))
        self.assertEqual(closed["realized"], D("13.2"))
        self.assertEqual((closed["shares"], closed["cost"], closed["risk"]), (0, 0, 0))

    def test_rounding_conservation(self):
        rng = random.Random(160)
        for n in (3, 7, 23, 100):
            events = [self.events[0], dict(self.events[2], shares=n, fee="1")]
            remaining = n
            while remaining:
                sold = rng.randint(1, remaining)
                events.append(dict(self.events[6], id=str(remaining), lot="C1", shares=sold, price="11", fee="0"))
                remaining -= sold
            report = evaluate(dict(events=events), self.end)
            self.assertEqual(report["lots"][0]["cost"], 0)
            self.assertEqual(report["currencies"]["USD"]["realized"], n-1)
            self.assertEqual(report["currencies"]["USD"]["nav"], 4999+n)

    def test_trigger_persists_after_recovery_and_partial_sale(self):
        out = self.review()
        trade = out["lots"][1]
        self.assertGreater(trade["close"], trade["stop"])
        self.assertEqual(trade["hit"], "2026-06-04")
        self.assertEqual(trade["deadline"], "2026-06-03")
        self.assertIsNone(out["currencies"]["USD"]["risk"])
        self.assertEqual(out["lots"][0]["risk"], 102)
        self.assertEqual(out["lots"][0]["stress"], 151)

    def test_profit_reversal_and_holding_window(self):
        self.events[3].update(price="11.1", days=1)
        trade = self.review()["lots"][1]
        self.assertEqual(trade["first_win"], "2026-06-01")
        self.assertEqual(trade["back"], "2026-06-02")
        self.assertIsNone(trade["deadline"])

    def test_oversell_cannot_consume_core(self):
        self.events[6]["shares"] = 61
        with self.assertRaisesRegex(ValueError, "超过批次"):
            self.review()

    def test_no_implicit_reclassification(self):
        self.events[6]["book"] = "core"
        with self.assertRaises(ValueError):
            self.review()
        self.events[6].pop("book")
        self.events[6]["lot"] = "missing"
        with self.assertRaises(ValueError):
            self.review()

    def test_strict_amounts_and_identifiers(self):
        for field, value in (("price", -1), ("price", "NaN"), ("fee", "-2"), ("price", "1e2"),
                             ("fee", "0.1234567"), ("shares", True), ("shares", 1.1),
                             ("basis", "total"), ("currency", "HKD"), ("days", 2),
                             ("id", "usd-start"), ("date", "2026-05-11")):
            with self.subTest(field=field, value=value):
                events = self.events[:2] + [dict(self.events[2], **{field: value})]
                with self.assertRaises(ValueError):
                    evaluate(dict(events=events), self.end)

    def test_currency_isolation(self):
        self.events[1]["amount"] = "900"
        with self.assertRaisesRegex(ValueError, "现金不足"):
            self.review()
        self.events[1]["amount"] = "2000"
        self.events[6]["currency"] = "HKD"
        with self.assertRaisesRegex(ValueError, "币种"):
            self.review()

    def test_concentration_combines_books_and_symbols(self):
        self.data["limits"]["USD"].update(chain_pct="35", symbol_pct="30", trade_pct="10")
        out = evaluate(self.data, "2026-06-10", self.manifest)
        usd = out["currencies"]["USD"]
        self.assertEqual(next(x["value"] for x in usd["weights"] if x["kind"] == "产业链"), D("2026.8"))
        self.assertEqual(next(x["value"] for x in usd["weights"] if x["name"] == "SIM.US"), D("1576.4"))
        self.assertTrue(all(any(k in a for a in usd["alerts"]) for k in ("产业链", "证券", "仓别")))

    def test_missing_inputs_propagate(self):
        out = evaluate(self.data, self.end)
        self.assertEqual(out["reconciliation"]["status"], "unchecked")
        self.assertIsNone(out["currencies"]["USD"]["nav"])
        self.assertIsNone(out["currencies"]["USD"]["pnl"])
        self.assertEqual(out["currencies"]["USD"]["realized"], D("6.8"))
        del self.events[4]["exit_fee"]
        self.assertIsNone(self.review()["currencies"]["HKD"]["risk"])

    def test_mismatched_or_stale_prices(self):
        self.events[4]["basis"] = "split"
        with self.assertRaisesRegex(ValueError, "复权"):
            self.review()
        self.events[4]["basis"] = "raw"
        out = evaluate(self.data, "2026-06-13", self.manifest)
        self.assertIsNone(out["lots"][0]["close"])
        self.assertTrue(out["quotes"]["SIM.US"]["stale"])

    def test_missing_history_does_not_invent_deadline(self):
        lot = self.review()["lots"][1]
        info = dict(symbol="SIM.US", basis="raw", currency="USD", environment="未知", stage=None,
                    calendar={"2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04"},
                    closes={d: D("11") for d in ("2026-06-01", "2026-06-03", "2026-06-04")})
        row = mark(lot, info, "2026-06-04")
        self.assertFalse(row["complete"])
        self.assertIsNone(row["deadline"])
        self.assertIsNone(row["risk"])

    def test_cutoff_and_future_data(self):
        earlier = evaluate(self.data, "2026-06-03", self.manifest)
        self.assertIsNone(earlier["lots"][1]["hit"])
        self.assertEqual(earlier["lots"][1]["shares"], 60)
        self.assertEqual(earlier["lots"][1]["close"], D("10.85"))
        self.events[6]["price"] = "999"
        self.assertEqual(earlier, evaluate(self.data, "2026-06-03", self.manifest))

    def test_prior_rejects_rewriting_history(self):
        past = json.loads(serialize(evaluate(self.data, "2026-06-03", self.manifest)))
        self.assertEqual(self.review(past)["prior_as_of"], "2026-06-03")
        self.events[3].update(stop="8")
        with self.assertRaisesRegex(ValueError, "历史流水"):
            self.review(past)
        self.events[3].update(stop="10.7")
        past["quotes"]["SIM.US"]["close_sha256"] = "different"
        with self.assertRaisesRegex(ValueError, "修订"):
            self.review(past)

    def test_prior_and_real_demo_isolation(self):
        prior = evaluate(self.data, self.end, self.manifest, demo=True)
        with self.assertRaisesRegex(ValueError, "范围"):
            self.review(prior)
        with self.assertRaises(ValueError):
            guarded(SKILL / "data" / "myholdings.json")

    def test_statement_requires_matching_date(self):
        self.statement["date"] = "2026-06-11"
        with self.assertRaisesRegex(ValueError, "同"):
            self.review()

    def test_statement_differences(self):
        self.statement["cash"].pop("HKD")
        self.statement["shares"] = {"OTHER.US": 1, "0001.HK": 101}
        obj = self.review()
        audit = obj["reconciliation"]
        self.assertEqual(audit["status"], "mismatch")
        self.assertEqual({i["key"]: i["difference"] for i in audit["differences"]},
                         {"HKD": None, "SIM.US": 140, "OTHER.US": -1, "0001.HK": -1})
        self.assertIn("暂停", render(obj))

    def test_cli_mismatch_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            self.statement["cash"]["USD"] = "10"
            for name, obj in (("input", self.data), ("statement", self.statement)):
                (folder/name).write_bytes(serialize(obj))
            cmd = [sys.executable, "-B", "-X", "utf8", str(SKILL/"scripts"/"portfolio.py"),
                   "review", str(folder/"input"), "--as-of", self.end,
                   "--statement", str(folder/"statement"), "--out", str(folder/"run")]
            first = subprocess.run(cmd, capture_output=True)
            self.assertEqual(first.returncode, 1, first.stderr)
            self.assertNotIn(b"3557", first.stdout)
            report = folder/"run"/"portfolio.json"
            before = report.read_bytes()
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            self.assertEqual(report.read_bytes(), before)

    def test_cli_demo(self):
        with tempfile.TemporaryDirectory() as temp:
            dst = Path(temp)/"run"
            cmd = [sys.executable, "-B", "-X", "utf8", str(SKILL/"scripts"/"portfolio.py"),
                   "demo", "--out", str(dst)]
            subprocess.run(cmd, check=True, capture_output=True)
            obj = read(dst/"portfolio.json")
            self.assertEqual(obj["scope"], "synthetic")
            self.assertEqual(D(obj["currencies"]["USD"]["pnl"]), D("69.4"))
            self.assertIn("动态仓", (dst/"portfolio.md").read_text("utf8"))


if __name__ == "__main__":
    unittest.main()
