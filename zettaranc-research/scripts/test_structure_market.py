"""结构市场截面的独立对照。所有输入来自隔离的模拟资料。"""
import unittest

import quality
import quality_engine as qe
import structure as s
import structure_market as sm


class TestMarket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = qe.snapshot(quality.parse(s.DEMO.read_bytes()), s.DAY, s.AT)
        cls.stock = qe.resolve(cls.view, "PEAK")
        cls.fund = qe.resolve(cls.view, "MKT")

    def setUp(self):
        self.rows = [dict(r) for r in self.view["records"]]

    def frame(self, day=s.DAY, benchmark=True):
        return sm.analyze(self.rows, self.stock, self.fund if benchmark else None, day)

    def record(self, kind, uid="PEAK", day=s.DAY):
        return next(r for r in self.rows if (r["kind"], r["id"], r["date"]) == (kind, uid, day))

    def test_counts_include_flat_not_missing(self):
        market, series, context, _ = self.frame()
        self.assertEqual((market["total"], market["covered"]), (8, 7))
        self.assertEqual((market["up"], market["down"], market["flat"]), (2, 4, 1))
        self.assertEqual(context["breadth"], 2/7)
        self.assertEqual((market["strong"], market["weak"]), (1, 3))
        self.assertEqual(market["emotion"], "扩散偏弱")
        self.assertEqual(len(series), 32)

    def test_equal_weights_exclude_unknown(self):
        m = self.frame()[0]
        a, b = m["sectors"]
        self.assertEqual(a["leader"], "LIFT.US")
        self.assertEqual(b["five_count"], 3)
        self.assertIsNone(b["leader"])
        self.assertAlmostEqual(a["five"], sum(r["five"] for r in m["members"] if r["sector"] == a["name"])/4)
        self.assertAlmostEqual(m["sector_excess"], a["five"] - m["benchmark_five"])

    def test_missing_id_remains_in_denominator(self):
        self.rows.remove(self.record("identity", "LIFT", next(r["date"] for r in self.rows
                                                            if r["kind"] == "identity" and r["id"] == "LIFT")))
        m = self.frame()[0]
        self.assertEqual((m["total"], m["covered"]), (8, 6))
        self.assertTrue(next(x for x in m["members"] if x["id"] == "LIFT")["reason"])

    def test_duplicate_codes_do_not_create_two_votes(self):
        next(r for r in self.rows if r["kind"] == "identity" and r["id"] == "LIFT")["symbol"] = self.stock["symbol"]
        with self.assertRaises(ValueError):
            self.frame()

    def test_no_market_proxy_from_stock(self):
        m, series, context, _ = self.frame(benchmark=False)
        self.assertEqual(m["total"], 0)
        self.assertTrue(all(x is None for x in context.values()))
        self.assertTrue(series)
        self.assertIsNotNone(m["net_five"])

    def test_zero_coverage(self):
        self.rows[:] = [r for r in self.rows if r["kind"] != "bar" or r["date"] != s.DAY]
        m, series, context, _ = self.frame()
        self.assertFalse(series)
        self.assertIsNone(m["breadth"])
        self.assertEqual(m["emotion"], "资料不足")
        self.assertIsNone(context["excess"])

    def test_small_sample_is_descriptive_only(self):
        pool = self.record("universe", "MKT", "2026-06-01")
        pool["members"] = [dict(id="PEAK", sector="板块甲")]
        m, _, c, _ = self.frame()
        self.assertEqual(m["breadth"], 0)
        self.assertIsNone(c["breadth"])
        self.assertIsNone(c["sector_excess"])

    def test_historical_membership(self):
        m = self.frame("2026-05-29")[0]
        self.assertEqual(m["total"], 7)
        self.assertNotIn("GAP", [r["id"] for r in m["members"]])

    def test_missing_calendar_stops_traversal(self):
        self.rows.remove(self.record("calendar", "US", "2026-06-10"))
        m, b, c, _ = self.frame()
        self.assertEqual(len(b), 2)
        self.assertIsNone(m["net_five"])
        self.assertIsNone(c["excess"])
        self.assertIsNotNone(c["breadth"])

    def test_not_a_trading_day(self):
        m, b, _, _ = self.frame("2026-06-07")
        self.assertFalse(b)
        self.assertIsNone(m["etf_flow"])
        self.assertIsNone(m["benchmark_change"])

    def test_weekend_conflict_only_blocks_relevant_member_and_interval(self):
        self.rows.append(dict(self.record("bar", "LIFT"), date="2026-06-06"))
        m, bars, _, _ = self.frame()
        x = next(r for r in m["members"] if r["id"] == "LIFT")
        self.assertIsNone(x["five"])
        self.assertIn("休市", x["reason"])
        self.assertGreater(x["change"], 0)
        self.assertEqual(len(bars), 32)

    def test_stock_conflict_blocks_only_its_series(self):
        self.rows.append(dict(self.record("bar"), date="2026-06-06"))
        m, bars, context, _ = self.frame()
        self.assertEqual(len(bars), 5)
        self.assertIsNone(context["excess"])
        self.assertIsNotNone(m["benchmark_five"])

    def test_suspension_does_not_change_dates(self):
        self.record("bar", day="2026-06-11")["status"] = "suspended"
        m, b, _, _ = self.frame()
        self.assertEqual(len(b), 1)
        self.assertIsNone(next(r for r in m["members"] if r["id"] == "PEAK")["change"])
        self.assertEqual(m["covered"], 6)

    def test_early_price_and_early_flows(self):
        for kind, uid in (("tape","PEAK"), ("flow","MKT"), ("bar","LIFT")):
            self.record(kind, uid)["known"] = "2026-06-12T15:55:00-04:00"
        m, b, _, _ = self.frame()
        self.assertIsNone(m["etf_flow"])
        self.assertIsNone(b[-1]["net_flow"])
        self.assertEqual(m["covered"], 6)

    def test_net_fund_and_net_stock_not_added(self):
        m, b, _, _ = self.frame()
        self.assertEqual(m["etf_flow"], -8000000)
        self.assertEqual(m["flow_five"], 0)
        self.assertEqual(m["net_five"], sum(row["net_flow"] for row in b[-5:]))
        self.assertEqual(m["net_five"], 957040)

    def test_net_flow_need_five_comparable(self):
        self.record("tape", day="2026-06-11")["method"] = "另一口径"
        self.record("flow", "MKT", "2026-06-11")["subscription"] = None
        m = self.frame()[0]
        self.assertIsNone(m["net_five"])
        self.assertIsNone(m["flow_five"])
        self.assertEqual(m["etf_flow"], -8000000)

    def test_per_day_adjustment_of_band(self):
        bar = self.record("bar")
        bar["adjusted"] = bar["close"] / 2
        b = self.frame()[1]
        self.assertAlmostEqual(b[-1]["high"], bar["high"] / 2)
        self.assertAlmostEqual(b[-1]["chip_low"], self.record("tape")["band_low"] / 2)
        self.assertEqual(b[-2]["chip_low"], self.record("tape", day="2026-06-11")["band_low"])

    def test_split_resets_volume_history(self):
        self.rows.append(dict(kind="action", id="PEAK", date="2026-06-09", action="split", value=2))
        m, b, _, _ = self.frame()
        self.assertEqual(b[0]["date"], "2026-06-09")
        self.assertTrue(any("拆并股" in w for w in m["warnings"]))

    def test_baseline_price_not_substituted(self):
        self.record("bar", "MKT", day="2026-06-05")["adjusted"] = None
        m, _, c, _ = self.frame()
        self.assertIsNone(c["excess"])
        self.assertIsNone(m["sector_excess"])
        self.assertIsNotNone(m["sectors"][0]["five"])

    def test_delisted_benchmark(self):
        self.rows.append(dict(self.fund, state="delisted", date="2026-06-11"))
        m, _, c, _ = self.frame()
        self.assertIsNone(c["etf_flow"])
        self.assertIsNone(m["pool_day"])
        self.assertIsNone(c["breadth"])

    def test_evidence_minimized(self):
        _, _, _, used = self.frame()
        self.assertIn(qe._key(self.record("tape")), used)
        self.assertNotIn(qe._key(self.record("tape", "LIFT")), used)
        self.assertNotIn(qe._key(self.record("universe", "MKT", "2026-04-20")), used)


if __name__ == "__main__":
    unittest.main()
