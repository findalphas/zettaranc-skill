"""九组方案、独立时间留出和历史名单的离线回归。"""
import csv
from copy import deepcopy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cohort
from cohort_book import Book, factors, window
import cohort_data as data


def csv_text(records):
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=sorted(set().union(*(row.keys() for row in records))))
    writer.writeheader()
    writer.writerows(records)
    return text.getvalue()


class Timeline(unittest.TestCase):
    def setUp(self):
        self.a = dict(id="A", symbol="AAA.US", benchmark="MKT.US", sector="IND.US",
                      since="2024-01-01", known_on="2024-01-05", leader="1")

    def test_release_and_revision(self):
        second = dict(self.a, known_on="2024-01-09", leader="0", until="2024-01-10")
        history = data.pool_records([second, self.a], "2024-01-15")["US"]["members"]["A"]
        self.assertEqual(data.at(history, "2024-01-04"), (None, None))
        self.assertTrue(data.at(history, "2024-01-05")[0]["leader"])
        self.assertFalse(data.at(history, "2024-01-09")[0]["leader"])
        self.assertEqual(data.at(history, "2024-01-10")[1], "watch")
        self.assertEqual(data.at(history, "2024-01-11")[1], "expired")

    def test_late_backfill_does_not_revert_a_newer_period(self):
        a = dict(self.a, known_on="2024-03-01")
        b = dict(self.a, since="2024-02-01", decision="reject")
        rows = data.pool_records([a, b], "2024-04-01")["US"]["members"]["A"]
        self.assertEqual(data.at(rows, "2024-03-01")[1], "reject")

    def test_invalid_market_identity_reuse_and_overlap(self):
        for update in (dict(benchmark="0700.HK"), dict(sector="AAA.US"),
                       dict(known_on="bad"), dict(quality="false"), dict(fair_value="inf")):
            with self.subTest(update):
                with self.assertRaises(ValueError):
                    data.pool_records([dict(self.a, **update)], "2025-01-01")
        for update in ({}, dict(id="B"), dict(symbol="BBB.US")):
            with self.assertRaises(ValueError):
                data.pool_records([self.a, dict(self.a, **update)], "2025-01-01")

    def test_csv_errors(self):
        for malformed in ("date,date\n2024-01-01,2024-01-01\n", "a,b\n1,2,3\n"):
            with self.assertRaises(ValueError):
                data.prices(malformed, "2025-01-01")
        row = dict(date="2024-01-01", symbol="AAA.US", open=10, high=12, low=9, close=11, volume=1)
        for change in (dict(volume=0), dict(high=10), dict(close="NaN"), dict(known_on="2023-01-01")):
            with self.assertRaises(ValueError):
                data.prices([dict(row, **change)], "2025-01-01")
        with self.assertRaises(ValueError):
            data.prices([row, row], "2025-01-01")

    def test_member_and_valuation_may_not_be_known(self):
        signal = dict(b1=True, j=10, line=96, c=100)
        benchmark = dict(breadth=50, trend=1, r5=0, chg=0, ma20=100, ma60=90, c=102,
                         slope=1, ratio=1, amv=None, r20=4)
        row = dict(quality=True, fair_value=101, leader=True)
        def decision(state="watch", market=benchmark, sector=None, update=None):
            return cohort.choice(dict(row, **(update or {})), state, signal, market, sector, "other")[0]
        self.assertEqual(sum(decision(state="reject").values()), 0)
        self.assertEqual(decision()["E"], 1)
        self.assertIsNone(decision()["F"])
        self.assertEqual(decision(market=dict(benchmark, trend=-1))["E"], 0)
        self.assertEqual(decision(sector=dict(r20=4))["F"], 0)
        test = decision(sector=dict(r20=5))
        self.assertAlmostEqual(test["H"], .25)
        self.assertEqual(test["H"], test["I"])
        self.assertEqual(decision(sector=dict(r20=5), update=dict(fair_value=99))["I"], 0)
        self.assertIsNone(decision(sector=dict(r20=5), update=dict(quality=None))["I"])


class Settlement(unittest.TestCase):
    def setUp(self):
        self.dates = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
        self.panel = {d:dict(o=p, c=p-2, late=False, status="open") for p, d in zip([100, 95, 90, 110], self.dates)}
        self.costs = (1., 1.)

    def trade(self, line=None, **kwargs):
        return window(self.panel, self.dates, self.costs, line, **kwargs)

    def test_close_trigger_next_open_and_delay(self):
        trade = self.trade(99)
        self.assertEqual(trade["trigger"], self.dates[0])
        self.assertAlmostEqual(trade["factor"], .95)
        self.panel[self.dates[1]]["status"] = "limit_down"
        self.assertAlmostEqual(self.trade(99)["factor"], .9)
        self.assertEqual(self.trade(99)["delays"], 1)

    def test_unsettled_deletion_and_buy_locked(self):
        self.assertEqual(self.trade(delist=self.dates[2])["status"], "unknown")
        self.panel[self.dates[-1]]["status"] = "halt"
        self.assertEqual(self.trade()["status"], "unknown")
        self.panel[self.dates[0]]["status"] = "limit_up"
        self.assertEqual(self.trade()["status"], "blocked")

    def test_late_price_and_strict_flags(self):
        self.panel[self.dates[1]]["status"] = ""
        self.assertEqual(self.trade()["status"], "filled")
        self.assertEqual(self.trade(strict=True)["status"], "unknown")
        self.panel[self.dates[1]]["late"] = True
        self.assertEqual(self.trade()["status"], "unknown")

    def test_costs_and_cash(self):
        self.costs = factors(dict(fee_bps=10, slippage_bps=50, sell_tax_bps=15))
        trade = self.trade()
        self.assertAlmostEqual(trade["factor"], 110*.995*.9975/(100*1.005*1.001))
        dates = ["2024-01-01"]+self.dates
        book = Book(dates, 3)
        book.step(0, {"a": (1., trade), "b": (1., dict(status="blocked", reason="停牌"))}, {}, {3:trade})
        out = book.report(dates, 3, 0, True)
        self.assertAlmostEqual(out["net_pct"], 100*(trade["factor"]-1)/6)
        self.assertAlmostEqual(out["cash_pct"], 100*5/6)
        self.assertAlmostEqual(out["selection_pct"], 0)

    def test_no_zero_substitution(self):
        dates = ["2024-01-01"]+self.dates
        book = Book(dates, 3)
        book.step(0, {"a": (1., self.trade(delist=self.dates[-1]))}, {}, {})
        out = book.report(dates, 3, 0, True)
        self.assertIsNone(out["net_pct"])
        self.assertEqual(out["unknown"], 1)
        self.assertNotIn("curve", out)


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = cohort.demo()
        cls.report = cohort.run(**cls.inputs, detail=True)
        cls.us = cls.report["markets"]["US"]

    def test_sample_exercises_all_groups(self):
        groups = self.us["test"]["groups"]
        self.assertEqual(set(groups), set("ABCDEFGHI"))
        self.assertTrue(all(x["trades"] > 0 for x in groups.values()))
        self.assertGreater(groups["G"]["stopped"], 0)
        self.assertNotEqual(groups["G"]["net_pct"], groups["H"]["net_pct"])
        self.assertLess(groups["I"]["trades"], groups["H"]["trades"])
        self.assertIn("人工模拟", cohort.render(self.report))
        self.assertTrue(self.us["test"]["failures"])
        self.assertTrue(self.us["test"]["rejections"])
        self.assertTrue(self.us["test"]["missing"])

    def test_frozen_endpoints_and_purge(self):
        split = self.us["train"]
        self.assertEqual(split["windows"], split["sessions"]-21)
        for a in split["archive"]:
            after = a["after"]
            if after["complete_window"]:
                self.assertLess(a["date"], after["start"])
                self.assertLess(after["end"], self.inputs["test_start"])
            else:
                self.assertIsNone(after["endpoint_pct"])
                self.assertFalse(after["trades"])

    def test_no_future_price_or_late_record_leak(self):
        args = deepcopy(self.inputs)
        t = args["test_start"]
        for r in args["prices"]:
            if r["date"] >= t and r["symbol"] == "AAA.US":
                for k in ("open", "high", "low", "close"):
                    r[k] = float(r[k])*1.2
        args["pool"].append(dict(args["pool"][0], known_on=t, decision="reject"))
        amended = cohort.run(**args, detail=True)
        self.assertNotEqual(amended["sha256"], self.report["sha256"])
        self.assertEqual(amended["markets"]["US"]["train"], self.us["train"])
        self.assertNotEqual(amended["markets"]["US"]["test"], self.us["test"])

    def test_csv_stream_and_determinism(self):
        kwargs = dict(self.inputs, prices=csv_text(self.inputs["prices"]), pool=csv_text(self.inputs["pool"]))
        stream = []
        a = cohort.run(**kwargs, archive=stream.append)
        b = cohort.run(**kwargs)
        self.assertEqual(a, b)
        self.assertEqual(len(stream), len(self.us["train"]["archive"])+len(self.us["test"]["archive"]))
        self.assertEqual(self.us["test"]["groups"]["G"]["net_pct"],
                         a["markets"]["US"]["test"]["groups"]["G"]["net_pct"])
        self.assertFalse(a["markets"]["US"]["test"]["archive"])

    def test_market_separation_and_missing_sector(self):
        mapping = {"AAA.US": "000660.KS", "MKT.US":"069500.KS"}
        args = deepcopy(self.inputs)
        args["prices"].extend([dict(r, symbol=mapping[r["symbol"]])
                               for r in self.inputs["prices"] if r["symbol"] in mapping])
        args["pool"].append(dict(args["pool"][0], id="kr", symbol="000660.KS", benchmark="069500.KS", sector=""))
        out = cohort.run(**args, detail=True)
        self.assertEqual(out["markets"]["US"], self.us)
        kr = out["markets"]["KR"]
        self.assertEqual(kr["currency"], "KRW")
        test = kr["test"]["groups"]
        self.assertGreater(test["E"]["trades"], 0)
        self.assertIsNone(test["F"]["net_pct"])
        self.assertTrue(test["F"]["unavailable"])

    def test_reject_invalid_plan(self):
        for change in (dict(horizon=True), dict(horizon=0), dict(fee_bps=float("nan")),
                       dict(test_start=self.inputs["start"]), dict(require_flags="yes")):
            with self.assertRaises(ValueError):
                cohort.run(**dict(self.inputs, **change))

    def test_cli_archive_and_expected_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)/"archive.jsonl"
            cmd = [sys.executable, "-B", "-X", "utf8", cohort.__file__, "--demo", "--format", "json",
                   "--archive", str(dest), "--expect", self.report["sha256"]]
            summary = json.loads(subprocess.check_output(cmd))
            last = json.loads(dest.read_bytes().splitlines()[-1])
            self.assertTrue(last["complete"])
            self.assertEqual(summary["sha256"], last["sha256"])
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(cmd[:-4]+["--expect", "wrong"], capture_output=True).returncode, 0)


if __name__ == "__main__":
    unittest.main()
