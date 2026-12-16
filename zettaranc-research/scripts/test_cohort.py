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


class ClassificationAndCorrections(unittest.TestCase):
    """短日历可以逐笔手算，避免仅核对汇总结构。"""
    days = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"]

    def setUp(self):
        self.leader = dict(id="s", symbol="AAA.US", benchmark="MKT.US", leader=1,
                           since=self.days[0], known_on=self.days[0])
        self.prices = []
        for symbol, series in (("AAA.US", [10, 10, 10, 12, 9]), ("MKT.US", [10]*5)):
            for d, price in zip(self.days, series):
                self.prices.append(dict(symbol=symbol, date=d, open=price, close=price,
                                        high=price, low=price, volume=10, status="open"))
        self.options = dict(start=self.days[0], test_start=self.days[1], end=self.days[4], horizon=1,
                            fee_bps=0, slippage_bps=0)

    def run_rows(self, *rows, **opts):
        return cohort.run(self.prices, list(rows), detail=True, **dict(self.options, **opts))

    def test_unavailable_group_never_takes_credit(self):
        r = self.run_rows(dict(self.leader, leader=""))
        book = r["markets"]["US"]["test"]["groups"]["B"]
        self.assertTrue(book["unavailable"])
        self.assertEqual((book["missed"], book["avoided"], book["missing_signal"]), (0, 0, 2))
        self.assertEqual(book["missing"], dict(up=1, down=1, flat=0, unknown=0))
        self.assertEqual(book["legacy"], book["missing"])
        text = cohort.render(r)
        self.assertIn("|B|0|0|0|0|1|1|0|0|1|1|", text)
        self.assertIn("旧口径含两类", text)

    def test_declared_rejection_is_not_missing(self):
        r = self.run_rows(dict(self.leader, leader=0))
        book = r["markets"]["US"]["test"]["groups"]["B"]
        self.assertEqual((book["missed"], book["avoided"], book["missing_signal"]), (1, 1, 0))
        self.assertEqual(book["filtered"], book["legacy"])
        self.assertIn("|B|1|1|0|0|0|0|0|0|1|1|", cohort.render(r))

    def test_unequal_sign_counts_and_flat_endpoints(self):
        data = dict(a=0, b=0.1, c=0.1, d=-0.2, e=None, f=0, g=100, h=-1, i=None)
        book = Book(self.days, 1)
        book.step(0, {}, data, {}, {"f", "g", "h", "i"})
        result = book.report(self.days, 1, 0, False)
        self.assertEqual(result["filtered"], dict(up=2, down=1, flat=1, unknown=1))
        self.assertEqual(result["missing"], dict(up=1, down=1, flat=1, unknown=1))
        self.assertEqual(result["legacy"], dict(up=3, down=2, flat=2, unknown=2))
        self.assertEqual(result["missing_signal"]+sum(result["filtered"].values()), 9)
        self.assertEqual((result["missed"], result["avoided"], result["unobserved"]), (2, 1, 1))

    def test_delayed_delisting_cannot_settle_stale_price(self):
        for known in (self.days[4], "2024-03-01"):
            update = dict(self.leader, decision="delist", since=self.days[3], known_on=known, source="复核资料")
            us = self.run_rows(self.leader, update)["markets"]["US"]
            split = us["test"]
            book = split["groups"]["B"]
            self.assertEqual((book["orders"], book["unknown"], book["blocked"], book["trades"]), (2, 1, 1, 0))
            self.assertEqual(book["unsettled"], {"退市且无清算价": 1})
            self.assertIsNone(book["net_pct"])
            self.assertEqual(split["diagnostics"]["failures"],
                             [dict(group="B", reason="退市且无清算价", count=1)])
            first, second, third, last = split["archive"]
            self.assertEqual(first["state"], "watch")
            self.assertEqual(first["sizes"]["B"], 1.)
            self.assertEqual(first["after"]["delisting"]["known_on"], known)
            self.assertEqual(first["after"]["trades"]["hold"]["status"], "unknown")
            self.assertIsNone(first["after"]["endpoint_pct"])
            self.assertEqual(second["after"]["trades"]["hold"]["status"], "blocked")
            self.assertEqual(third["state"], "watch")
            self.assertEqual(last["state"], "delist" if known <= self.days[4] else "watch")
            if known > self.days[4]:
                self.assertEqual(len(us["pool"]["s"]), 1)
                self.assertEqual(us["delistings"]["s"][0]["source"], "复核资料")

    def test_exit_before_effective_day_kept_and_rejection_does_not_cancel_settlement(self):
        v = dict(self.leader, known_on="2024-02-01", since=self.days[4], decision="delist")
        split = self.run_rows(self.leader, v)["markets"]["US"]["test"]
        self.assertEqual(split["groups"]["B"]["trades"], 1)
        self.assertIsNone(split["archive"][0]["after"]["delisting"])
        rejected = dict(v, known_on=self.days[2], since=self.days[2], decision="reject")
        book = self.run_rows(self.leader, rejected)["markets"]["US"]["test"]["groups"]["B"]
        self.assertEqual((book["trades"], book["unknown"]), (1, 0))
        self.assertAlmostEqual(book["net_pct"], 20.)

    def test_delisting_correction_uses_identity_rules(self):
        v = dict(self.leader, known_on="2024-04-05", since=self.days[2], decision="delist")
        for change in (dict(symbol="OTHER.US"), dict(benchmark="DIFF.US")):
            with self.assertRaises(ValueError):
                self.run_rows(self.leader, dict(v, **change))
        with self.assertRaises(ValueError):
            self.run_rows(self.leader, v, v)

    def test_frozen_parameters_lock_rules_not_outcomes(self):
        plan = cohort.protocol([self.leader], **self.options)
        digest = cohort.fingerprint(plan)
        original = self.run_rows(self.leader, expected_protocol=digest)
        self.prices[1].update(open=9, low=9)
        revised = self.run_rows(self.leader, expected_protocol=digest)
        self.assertNotEqual(original["sha256"], revised["sha256"])
        self.assertEqual(revised["plan"]["protocol_sha256"], digest)
        for change in (dict(fee_bps=1), dict(horizon=2), dict(require_flags=True)):
            with self.assertRaises(ValueError):
                self.run_rows(self.leader, expected_protocol=digest, **change)
        with self.assertRaises(ValueError):
            self.run_rows(dict(self.leader, leader=0), expected_protocol=digest)
        late = dict(self.leader, known_on=self.days[1])
        with self.assertRaises(ValueError):
            self.run_rows(late, expected_protocol=cohort.fingerprint(cohort.protocol([late], **self.options)))

    def test_freeze_before_prices_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            pool = Path(folder)/"pool.csv"
            bars = Path(folder)/"bars.csv"
            pool.write_bytes(csv_text([self.leader]).encode())
            cmd = [sys.executable, "-B", "-X", "utf8", cohort.__file__, "--pool", str(pool),
                   "--start", self.days[0], "--test-start", self.days[1], "--end", self.days[-1],
                   "--source", "手算", "--basis", "raw", "--horizon", "1"]
            digest = subprocess.check_output(cmd+["--freeze"]).decode().strip()
            self.assertRegex(digest, "^[a-f0-9]{64}$")
            bars.write_bytes(csv_text(self.prices).encode())
            complete = cmd+["--prices", str(bars), "--protocol", digest, "--format", "json"]
            result = json.loads(subprocess.check_output(complete))
            self.assertEqual(result["plan"]["protocol_sha256"], digest)
            pool.write_bytes(csv_text([dict(self.leader, known_on=self.days[1])]).encode())
            self.assertNotEqual(subprocess.run(complete, capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(cmd+["--freeze"], capture_output=True).returncode, 0)


class Sensitivity(unittest.TestCase):
    @staticmethod
    def trade(factor):
        return dict(status="filled", factor=factor, gross=factor, marks=[factor], trigger=None, sessions=1)

    def test_paired_observation_uses_whole_day_matching(self):
        from cohort_controls import Paired
        sample = Paired(list(range(8)), 1)
        match = {1: self.trade(1.02)}
        long = (1., self.trade(1.1))
        short = (1., self.trade(.8))
        both = {"C": {"a": long, "b": short}, "D": {"a": long}}
        sample.step(0, both, match)
        sample.step(1, dict(both, D={}), match)
        sample.step(2, both, {1: dict(status="unknown")})
        for i, bad in enumerate(("unknown", "blocked"), 3):
            sample.step(i, dict(both, C=dict(both["C"], b=(1., dict(status=bad)))), match)
        result = sample.report(True)
        self.assertEqual(result["eligible"], 1)
        for key in ("excluded_no_pair", "excluded_unknown", "excluded_blocked", "excluded_unmatched"):
            self.assertEqual(result[key], 1)
        self.assertAlmostEqual(result["mean_pp"], 15.)
        self.assertAlmostEqual(result["C"]["net_pct"], -5.)
        self.assertAlmostEqual(result["D"]["net_pct"], 10.)
        self.assertAlmostEqual(result["C"]["matched_pct"], 2.)
        self.assertEqual(result["C"]["cash_pct"], result["D"]["cash_pct"])
        self.assertEqual(result["wins"], 1)
        none = Paired(list(range(3)), 1).report(False)
        self.assertIsNone(none["C"])
        self.assertIsNone(none["mean_pp"])

    def test_coverage_does_not_assume_quality_when_fields_are_missing(self):
        base = cohort.demo()
        split = cohort.run(**base)["markets"]["US"]["test"]
        diagnostics = split["diagnostics"]
        self.assertEqual(split["groups"]["H"], diagnostics["coverage"])
        self.assertGreater(diagnostics["fields"]["filtered"], 0)
        base["pool"][0]["quality"] = None
        base["pool"][1]["fair_value"] = ""
        split = cohort.run(**base)["markets"]["US"]["test"]
        diagnostics = split["diagnostics"]
        self.assertEqual(diagnostics["coverage"]["orders"], 0)
        self.assertIsNone(diagnostics["coverage"]["net_pct"])
        self.assertGreater(diagnostics["fields"]["quality"], 0)
        self.assertGreater(diagnostics["fields"]["fair_value"], 0)
        self.assertEqual(diagnostics["fields"].get("pass", 0), 0)
        self.assertEqual(sum(diagnostics["fields"].values()), split["groups"]["H"]["orders"])

    def test_unresolved_shocks_reinvest_and_preserve_cash(self):
        from cohort_controls import Stress
        s = Stress(2)
        s.step(0, {"a": (1., self.trade(1.10)), "b": (1., dict(status="unknown"))})
        s.step(1, {"c": (1., dict(status="blocked"))})
        s.step(2, {"d": (1., self.trade(1.2))})
        self.assertAlmostEqual(s.report()["-100"], -17.)
        self.assertAlmostEqual(s.report()["50"], 28.)
        self.assertAlmostEqual(s.report()["100"], 43.)

    def test_aggregate_counts_match_archived_decisions(self):
        split = cohort.run(**cohort.demo(), detail=True)["markets"]["US"]["test"]
        rows = [r for r in split["archive"] if r["after"]["complete_window"] and r["state"] in ("watch", "focus")]
        for g in "BCDEFGHI":
            stats = split["groups"][g]
            self.assertEqual(sum(stats["legacy"].values())+stats["orders"], len(rows))
            self.assertEqual(sum(stats["missing"].values()), stats["missing_signal"])
            self.assertEqual(sum(stats["unsettled"].values()), stats["unknown"])
            for size, kind in ((0., "filtered"), (None, "missing")):
                values = [r["after"]["endpoint_pct"] for r in rows if r["sizes"][g] == size]
                known = [x for x in values if x is not None]
                self.assertEqual(stats[kind], dict(up=sum(x>0 for x in known), down=sum(x<0 for x in known),
                                                   flat=known.count(0), unknown=values.count(None)))
        pair = split["diagnostics"]["paired"]
        self.assertEqual(pair["eligible"]+sum(v for k, v in pair.items() if k.startswith("excluded_")), split["windows"])
        self.assertEqual(pair["eligible"], sum(x["observations"] for x in pair["offsets"]))


if __name__ == "__main__":
    unittest.main()
