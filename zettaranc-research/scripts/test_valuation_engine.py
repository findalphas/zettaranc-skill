"""对真实程序使用离线模拟报表。金额、修订、时点与模型边界独立核算。"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import quality_engine as quality
import valuation_engine as engine


DAY = "2026-06-12"
AT = "2026-06-13T06:00:00+08:00"
M = 1000000
SAMPLE = Path(__file__).resolve().parents[1] / "data" / "valuation-demo.json"


def row(kind, day, known, **fields):
    return dict(kind=kind, id="A", date=day, source="模拟", known=known, collected=known, **fields)


def report(year, **changes):
    fields = dict(period="FY", unit=1000, currency="USD", standard="US-GAAP", scope="consolidated",
                  revenue=1000, net_income=100, equity=500, cfo=120, capex=50, fcff=80, ebitda=200,
                  debt=150, cash=110, preferred=20, minority=10, shares=100)
    fields.update(changes)
    return row("statement", f"{year}-12-31", f"{year+1}-03-01T12:00:00Z", **fields)


def result(*rows, settings=None, day=DAY, at=AT, strict=False, uid="A"):
    view = quality.snapshot(dict(schema=1, records=list(rows)), day, at, strict)
    return engine.analyze(view, quality.resolve(view, uid), day, settings)


class ValuationTests(unittest.TestCase):
    def setUp(self):
        self.stock = row("identity", "2020-01-01", "2020-01-01T18:00Z", symbol="A.US", market="US",
                         currency="USD", name="模拟", aliases=[], asset="stock", state="listed")
        self.bar = row("bar", DAY, "2026-06-12T20:01Z", status="trading", close=50, adjusted=25)
        self.cal = dict(row("calendar", DAY, "2025-12-23T12:00Z", market="US", open=True, close="16:00",
                            timezone="America/New_York"), id="US")
        self.fy = report(2025)
        self.pred = row("estimate", "2026-12-31", "2026-03-12T00:00Z", currency="USD", standard="US-GAAP",
                        scope="consolidated", unit=1, revenue=1100000, net_income=110000, fcff=100000)
        self.rows = [self.stock, self.bar, self.cal, self.fy, self.pred]

    def test_market_multiples_unadjusted_price_and_bridge(self):
        r = result(*self.rows)
        self.assertEqual((r["price"], r["shares"], r["market_cap"]), (50, 100000, 5000000))
        self.assertEqual((r["net_debt"], r["bridge"], r["ev"]), (40000, 70000, 5070000))
        for key, value in dict(pe=50, pb=10, ps=5, ev_ebitda=25.35, forward_pe=5000/110).items():
            self.assertAlmostEqual(r["metrics"][key]["value"], value)
            self.assertFalse(r["metrics"][key]["reason"])
        self.assertEqual(r["statement"]["unit"], 1000)
        self.assertEqual(r["estimate"]["unit"], 1)
        self.assertEqual(r["history"][-1]["unit"], 1)

    def test_demo_growth_revisions_and_cash(self):
        rows = json.loads(SAMPLE.read_text("utf8"))["records"]
        r = result(*rows, uid="GROWTH")
        self.assertEqual((r["market_cap"], r["ev"]), (5200*M, 5020*M))
        self.assertEqual(r["history"][-1]["fcf"], 160*M)
        self.assertEqual(r["history"][-1]["fcff"], 185*M)
        self.assertEqual(r["statement"]["net_income"], 300)
        self.assertEqual(r["scenarios"][1]["pe_value"], 57.6)
        self.assertAlmostEqual(r["scenarios"][1]["dcf_value"], 38.9883057424)
        self.assertIn("下调", str(r["warnings"]))
        self.assertNotIn("CYCLE", str(r))

    def test_demo_cycle_loss_does_not_remove_all_metrics(self):
        rows = json.loads(SAMPLE.read_text("utf8"))["records"]
        r = result(*rows, uid="CYCLE", settings={"style": "cycle"})
        self.assertIsNone(r["metrics"]["pe"]["value"])
        self.assertAlmostEqual(r["metrics"]["pb"]["value"], 3600/2380)
        self.assertAlmostEqual(r["normalized"]["margin"], 400/4700)
        self.assertAlmostEqual(r["scenarios"][1]["income"], 3850*M*400/4700)
        self.assertAlmostEqual(r["scenarios"][1]["dcf_value"], 3.858404107)
        self.assertIn("由非正转正", str(r["warnings"]))

    def test_nonpositive_denominators_disabled_independently(self):
        for key, field in [("pe", "net_income"), ("ps", "revenue"), ("pb", "equity"), ("ev_ebitda", "ebitda")]:
            for value in (-5, 0, None):
                with self.subTest(key=key, value=value):
                    statements = dict(self.fy, **{field: value}, reason="模拟缺项")
                    r = result(self.stock, self.bar, self.cal, statements, self.pred)
                    self.assertIsNone(r["metrics"][key]["value"])
                    self.assertTrue(r["metrics"][key]["reason"])
                    self.assertIsNotNone(r["metrics"]["forward_pe"]["value"])
                    self.assertIsNotNone(r["scenarios"][1]["dcf_value"])

    def test_no_substitution_for_missing_bridge(self):
        self.fy.update(minority=None, reason="未披露")
        r = result(*self.rows)
        self.assertIsNone(r["ev"])
        self.assertIsNone(r["metrics"]["ev_ebitda"]["value"])
        self.assertEqual(r["metrics"]["pe"]["value"], 50)
        self.assertIsNotNone(r["scenarios"][0]["enterprise"])
        self.assertTrue(all(x["dcf_value"] is None for x in r["scenarios"]))
        self.assertTrue(all(x["value"] is None for x in r["sensitivity"]))

    def test_equity_bridge_signs(self):
        self.fy.update(cash=6000, debt=0)
        r = result(*self.rows)
        self.assertLess(r["ev"], 0)
        self.assertIsNone(r["metrics"]["ev_ebitda"]["value"])
        self.assertGreater(r["scenarios"][1]["equity"], r["scenarios"][1]["enterprise"])
        self.fy.update(cash=0, debt=5000)
        r = result(*self.rows)
        self.assertLess(r["scenarios"][1]["equity"], 0)
        self.assertIsNone(r["scenarios"][1]["dcf_value"])
        self.assertIn("权益", r["scenarios"][1]["dcf_reason"])

    def test_no_quarterly_annualization_or_stale_income(self):
        for period in ("YTD", "Q"):
            interim = dict(self.fy, period=period, date="2026-03-31", known="2026-05-05T12:00Z",
                           collected="2026-05-06T12:00Z", equity=600)
            r = result(*self.rows, interim)
            for key in ("pe", "ps", "ev_ebitda", "normalized_pe"):
                self.assertIsNone(r["metrics"][key]["value"])
            self.assertAlmostEqual(r["metrics"]["pb"]["value"], 5000/600)
            self.assertIsNotNone(r["metrics"]["forward_pe"]["value"])
            ttm = dict(interim, period="TTM", net_income=125)
            self.assertEqual(result(*self.rows, ttm, interim)["metrics"]["pe"]["value"], 40)

    def test_incomparable_statements_and_forecasts(self):
        for bad in (dict(currency="EUR"), dict(scope="standalone"), dict(standard="other")):
            r = result(self.stock, self.bar, self.cal, dict(self.fy, **bad), self.pred)
            self.assertTrue(all(m["value"] is None and m["reason"] for m in r["metrics"].values()))
            self.assertIsNone(r["scenarios"][0]["dcf_value"])
        for bad in (dict(currency="EUR"), dict(scope="standalone"), dict(standard="IFRS")):
            r = result(self.stock, self.bar, self.fy, self.cal, dict(self.pred, **bad))
            self.assertIsNone(r["metrics"]["forward_pe"]["value"])
            self.assertIsNone(r["scenarios"][0]["dcf_value"])
            self.assertEqual(r["metrics"]["pe"]["value"], 50)

    def test_shares_and_split_events(self):
        split = row("action", "2026-04-01", "2026-03-01T00:00Z", action="split", value=2)
        old = dict(split, date="2025-12-31", value=5)
        future = dict(split, date="2026-07-02", value=3)
        dividend = dict(split, action="dividend", value=3)
        r = result(*self.rows, split, old, future, dividend)
        self.assertEqual(r["split_factor"], 2)
        self.assertEqual(r["shares"], 200000)
        self.assertEqual(r["price"], 50)
        self.assertEqual(r["metrics"]["pe"]["value"], 100)
        self.assertAlmostEqual(r["scenarios"][1]["pe_value"], 8.8)
        self.assertEqual(r["statement"]["shares"], 100)
        self.fy.update(shares=None, reason="未知股数")
        r = result(*self.rows)
        self.assertIsNone(r["market_cap"])
        self.assertIsNone(r["scenarios"][1]["dcf_value"])
        self.assertIsNotNone(r["scenarios"][1]["enterprise"])

    def test_price_cutoff_and_suspension(self):
        prev = dict(self.bar, date="2026-06-11", known="2026-06-11T21:00Z", collected="2026-06-11T21:05Z")
        r = result(*self.rows, prev, at="2026-06-12T20:00Z")
        self.assertIsNone(r["price"])
        self.assertIsNone(r["market_cap"])
        self.assertIsNotNone(r["scenarios"][1]["dcf_value"])
        for status in ("suspended", "missing"):
            self.bar.update(status=status, close=None, adjusted=None, reason="无报价")
            self.assertIsNone(result(*self.rows, prev)["price"])

    def test_price_rejects_closed_session_and_premature_close(self):
        for changes in (dict(open=False, close=None), dict(close="17:00")):
            r = result(self.stock, self.bar, self.fy, dict(self.cal, **changes))
            self.assertIsNone(r["price"])
            self.assertIsNone(r["metrics"]["pe"]["value"])
            self.assertIn("收市" if changes.get("close") else "休市", str(r["warnings"]))
        r = result(self.stock, self.bar, self.fy)
        self.assertIsNone(r["price"])
        self.assertIn("交易日历", str(r["warnings"]))

    def test_unverified_intraday_quote_does_not_become_close(self):
        early = dict(self.bar, known="2026-06-12T00:01:00-04:00", collected="2026-06-12T00:01:00-04:00")
        r = result(self.stock, early, self.fy, self.pred, at="2026-06-12T00:02:00-04:00")
        self.assertIsNone(r["price"])
        self.assertIsNone(r["metrics"]["pe"]["value"])
        self.assertIsNotNone(r["scenarios"][1]["dcf_value"])

    def test_price_independent_of_forecast_restatement(self):
        revision = dict(self.pred, known="2026-06-12T01:00Z", collected="2026-06-12T22:30Z", net_income=90000)
        before = result(*self.rows, revision, at="2026-06-12T21:00Z", strict=True)
        after = result(*self.rows, revision, at="2026-06-12T21:00Z")
        self.assertEqual(before["estimate"]["net_income"], 110000)
        self.assertEqual(after["estimate"]["net_income"], 90000)
        self.assertEqual(before["market_cap"], after["market_cap"])
        self.assertNotIn("下调", str(before["warnings"]))
        self.assertIn("下调", str(after["warnings"]))

    def test_withdrawal_never_fills_previous_value(self):
        revision = dict(self.fy, known="2026-03-31T00:00Z", collected="2026-03-31T01:00Z",
                        net_income=None, reason="撤回部分披露")
        r = result(*self.rows, revision)
        self.assertIsNone(r["metrics"]["pe"]["value"])
        self.assertIsNone(r["history"][-1]["net_income"])
        self.assertEqual(r["statement"]["version"], 2)
        self.assertEqual(len(r["history"]), 1)
        self.assertIn("撤回", str(r["warnings"]))

    def test_history_quality_and_prior_period_unit_change(self):
        previous = report(2024, net_income=8, revenue=90, unit=10000, cfo=14)
        current = result(*self.rows, previous)["history"][-1]
        self.assertAlmostEqual(current["revenue_growth"], 100/900)
        self.assertAlmostEqual(current["profit_growth"], .25)
        self.assertAlmostEqual(current["cash_conversion"], 1.2)
        self.assertAlmostEqual(current["capex_ratio"], .05)
        self.assertEqual(current["fcf"], 70000)
        self.assertIn("现金流下降", str(result(*self.rows, previous)["warnings"]))
        previous["net_income"] = -1
        self.assertIsNone(result(*self.rows, previous)["history"][-1]["profit_growth"])

    def test_no_comparison_across_standards_gaps_or_units_of_time(self):
        for other in (report(2024, standard="IFRS"), report(2024, currency="CNY"), report(2024, period="Q"),
                      report(2024, scope="standalone"), report(2023)):
            current = result(*self.rows, other)["history"][-1]
            self.assertIsNone(current["profit_growth"])
            self.assertIsNone(current["revenue_growth"])


    def test_normalization_keeps_loss_year_and_limits_to_five(self):
        rows = [report(y, net_income=x) for y, x in zip(range(2020, 2025), [10000, 400, 300, 200, -100])]
        r = result(*self.rows, *rows, settings={"style": "cycle"})
        self.assertEqual(len(r["normalized"]["years"]), 5)
        self.assertAlmostEqual(r["normalized"]["margin"], .2)
        self.assertEqual(r["normalized"]["income"], 200000)
        self.assertEqual(r["scenarios"][1]["pe_value"], 32)

    def test_normalization_stops_at_first_bad_year(self):
        for item in (report(2024, revenue=0), report(2024, standard="CAS"), report(2024, currency="HKD"),
                     report(2024, net_income=None, reason="撤回"), report(2024, period="TTM")):
            r = result(*self.rows, item, report(2023), report(2022), report(2021), settings={"style": "cycle"})
            self.assertIsNone(r["normalized"]["income"])
            self.assertIsNone(r["scenarios"][1]["pe_value"])
            self.assertTrue(r["normalized"]["reason"])
            self.assertIsNotNone(r["scenarios"][1]["dcf_value"])

    def test_negative_normalized_margin_retains_history(self):
        r = result(*self.rows, report(2023, net_income=-120), report(2024, net_income=-20),
                   settings={"style": "cycle"})
        self.assertEqual(r["normalized"]["income"], -20000)
        self.assertIsNone(r["metrics"]["normalized_pe"]["value"])
        self.assertIsNone(r["scenarios"][1]["pe_value"])

    def test_dcf_cash_flows_and_terminal_timing(self):
        sc = result(*self.rows)["scenarios"][1]
        self.assertEqual(len(sc["flows"]), 5)
        for t, item in enumerate(sc["flows"], 1):
            self.assertAlmostEqual(item["fcff"], 100000 * 1.05 ** (t - 1))
            self.assertAlmostEqual(item["pv"], item["fcff"] / 1.1 ** t)
        terminal = 100000 * 1.05 ** 4 * 1.02 / .08
        pv = terminal / 1.1 ** 5
        ev = pv + sum(100000 * 1.05 ** (t - 1) / 1.1 ** t for t in range(1, 6))
        self.assertAlmostEqual(sc["terminal_value"], terminal)
        self.assertAlmostEqual(sc["terminal_pv"], pv)
        self.assertAlmostEqual(sc["terminal_share"], pv/ev)
        self.assertAlmostEqual(sc["equity"], ev - 70000)
        self.assertAlmostEqual(sc["dcf_value"], (ev - 70000)/100000)

    def test_dcf_constant_cash_flow_reduces_to_perpetuity(self):
        config = engine.defaults()
        config["scenarios"][1].update(growth=0, terminal=0)
        for years in (1, 5, 10):
            config["years"] = years
            self.assertAlmostEqual(result(*self.rows, settings=config)["scenarios"][1]["enterprise"], 100000/.1)

    def test_no_estimate_can_model_actual_fcff_but_not_growth_pe(self):
        r = result(self.stock, self.bar, self.fy)
        self.assertIsNone(r["scenarios"][1]["pe_value"])
        self.assertIsNone(r["metrics"]["forward_pe"]["value"])
        self.assertAlmostEqual(r["scenarios"][1]["flows"][0]["fcff"], 84000)
        self.assertIn("增长一次", r["basis"])
        self.fy.update(fcff=None, reason="无企业自由现金流")
        r = result(self.stock, self.bar, self.fy)
        self.assertIsNone(r["scenarios"][1]["dcf_value"])
        self.assertGreater(r["history"][-1]["fcf"], 0)

    def test_do_not_skip_unfavorable_estimate(self):
        self.pred.update(fcff=-1, net_income=0)
        r = result(*self.rows, dict(self.pred, date="2027-12-31", net_income=999, fcff=10000))
        self.assertEqual(r["estimate"]["date"], "2026-12-31")
        self.assertIsNone(r["scenarios"][1]["dcf_value"])
        self.assertIsNone(r["scenarios"][1]["pe_value"])
        self.assertEqual(r["metrics"]["pe"]["value"], 50)

    def test_past_and_distant_estimates_are_not_next_year(self):
        self.pred.update(date="2026-06-10")
        r = result(*self.rows)
        self.assertIsNone(r["estimate"])
        self.assertIsNone(r["metrics"]["forward_pe"]["value"])
        self.pred.update(date="2028-12-31")
        r = result(*self.rows)
        self.assertIsNone(r["metrics"]["forward_pe"]["value"])
        self.assertIsNone(r["scenarios"][1]["dcf_value"])

    def test_sensitivity_center_matches_and_axes_monotone(self):
        r = result(*self.rows)
        grid = r["sensitivity"]
        self.assertEqual(len(grid), 9)
        self.assertEqual(grid[4]["value"], r["scenarios"][1]["dcf_value"])
        self.assertEqual((grid[0]["wacc"], grid[0]["terminal"]), (.09, .015))
        self.assertLess(grid[3]["value"], grid[4]["value"])
        self.assertGreater(grid[1]["value"], grid[4]["value"])

    def test_sensitivity_invalid_cells_do_not_disable_base(self):
        config = engine.defaults()
        config["scenarios"][1].update(wacc=.04, terminal=.03)
        r = result(*self.rows, settings=config)
        self.assertIsNone(r["sensitivity"][1]["value"])
        self.assertTrue(r["sensitivity"][1]["reason"])
        self.assertIsNotNone(r["sensitivity"][4]["value"])
        self.assertIn("70%", str(r["warnings"]))
        json.dumps(r, allow_nan=False)

    def test_reject_out_of_range_settings(self):
        for key, value in (("growth", -1), ("growth", 1.001), ("growth", True), ("terminal", .1),
                           ("terminal", float("nan")), ("wacc", 0), ("pe", -7), ("pe", float("inf")),
                           ("wacc", "0.10"), ("terminal", -1), ("pe", 501), ("wacc", 1.2)):
            config = engine.defaults()
            config["scenarios"][1][key] = value
            with self.assertRaises(ValueError, msg=key):
                result(*self.rows, settings=config)

    def test_reject_incomplete_scenarios(self):
        config = engine.defaults()
        for obj in ([], {}, {"style": "other"}, dict(config, years=True), dict(config, years=2.5),
                    dict(config, years=11), dict(config, years=0), dict(config, scenarios=[]),
                    dict(config, extra=1), dict(config, scenarios=[{}, {}, {}])):
            with self.assertRaises(ValueError, msg=str(obj)):
                result(*self.rows, settings=obj)

    def test_ineligible_assets_or_missing_statements(self):
        for rows in ([dict(self.stock, asset="etf"), self.bar], [self.stock, self.bar],
                     [dict(self.stock, state="delisted"), self.bar, self.fy, self.pred]):
            r = result(*rows)
            self.assertTrue(all(m["value"] is None and m["reason"] for m in r["metrics"].values()))
            self.assertTrue(all(s["dcf_value"] is None and s["pe_value"] is None for s in r["scenarios"]))
            self.assertTrue(r["warnings"])
            json.dumps(r, allow_nan=False)

    def test_no_mutation_or_input_order_dependency(self):
        config = engine.defaults()
        original = deepcopy(config)
        view = quality.snapshot(dict(schema=1, records=self.rows), DAY, AT)
        before = deepcopy(view)
        r = engine.analyze(view, quality.resolve(view, "A"), DAY, config)
        self.assertEqual(r, result(*reversed(self.rows)))
        r["statement"]["net_income"] = 0
        r["estimate"]["fcff"] = 0
        r["assumptions"]["scenarios"][0]["wacc"] = 0
        self.assertEqual(view, before)
        self.assertEqual(config, original)


if __name__ == "__main__":
    unittest.main()
