"""仅使用质量中心离线示例和手算产品数据，验证传导、反证、边际成本及压力情景。"""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import quality_engine as qe
import supply_engine as supply


DEMO = Path(__file__).resolve().parents[1] / "data/supply-demo.json"


def month(day, **fields):
    row = dict(kind="supply", id="ONE", product="DRAM", date=day, spec="DDR5 16Gb", volume_unit="GB",
               currency="USD", spot=9, contract=10, asp=10, shipments=100,
               inventory=40, capacity=120, capex=1200, unit_cost=6)
    return dict(row, **fields)


def demo(uid="MU", product="DRAM", at="2026-06-12T12:00:00+08:00", strict=False, day="2026-06-12"):
    view = qe.snapshot(json.loads(DEMO.read_text("utf8")), day, at, strict)
    return supply.analyze([r for r in view["records"] if r["kind"] == "supply"
                           and r["id"] == uid and r["product"] == product])


class TestObservations(unittest.TestCase):
    def setUp(self):
        self.first = month("2026-01-31")
        self.second = month("2026-02-28", spot=8, asp=8, shipments=130, unit_cost=5, capex=1800)
        self.third = month("2026-03-31", spot=7, contract=8)

    def test_price_and_shipments_bridge(self):
        r = supply.analyze([self.second, self.first])
        self.assertEqual(r["history"], [self.first, self.second])
        self.assertEqual(r["previous"], self.first)
        self.assertEqual(r["latest"], self.second)
        self.assertTrue(r["comparable"])
        self.assertEqual(r["bridge"], dict(price=-200, volume=300, interaction=-60, total=40))
        self.assertEqual(r["revenue"], 1040)
        self.assertEqual(r["gross_profit"], 390)
        self.assertEqual(r["margin"], .375)
        self.assertEqual(r["spot_premium"], -.2)
        self.assertAlmostEqual(r["inventory_months"], 40/130)
        self.assertEqual(r["changes"]["revenue"], .04)
        self.assertEqual(r["changes"]["gross_profit"], -.025)
        self.assertEqual(r["changes"]["unit_cost"], -1/6)
        self.assertEqual(r["changes"]["capex"], .5)
        self.assertIn("毛利额下降", str(r["warnings"]))
        self.assertIn("价跌量增", str(r["warnings"]))
        self.assertIn("合约尚未跟跌", str(r["warnings"]))

    def test_both_fall(self):
        latest = dict(self.second, shipments=90, inventory=55, capacity=133)
        r = supply.analyze([self.first, latest])
        self.assertEqual(r["bridge"], dict(price=-200, volume=-100, interaction=20, total=-280))
        self.assertEqual(r["changes"]["revenue"], -.28)
        self.assertIn("量价齐跌", str(r["warnings"]))
        self.assertIn("库存增加", str(r["warnings"]))
        self.assertIn("产能增速", str(r["warnings"]))

    def test_sparse_and_zero_base(self):
        old = dict(self.first, shipments=0, inventory=0, capacity=0, capex=0, unit_cost=0)
        r = supply.analyze([old, self.second])
        for field in ("shipments", "inventory", "capacity", "capex", "unit_cost", "revenue", "gross_profit"):
            self.assertIsNone(r["changes"][field])
        self.assertEqual(r["bridge"]["total"], 1040)
        self.assertEqual(r["changes"]["asp"], -.2)

    def test_never_use_quotes_as_realized_price(self):
        latest = dict(self.second, asp=None, reason="厂商未披露均价")
        r = supply.analyze([self.first, latest])
        self.assertIsNone(r["revenue"])
        self.assertIsNone(r["gross_profit"])
        self.assertIsNone(r["margin"])
        self.assertTrue(all(x is None for x in r["bridge"].values()))
        self.assertEqual(r["changes"]["contract"], 0)
        self.assertIn(latest["reason"], str(r["warnings"]))
        for item in r["scenarios"]:
            self.assertIsNone(item["asp"])
            self.assertIsNone(item["break_even_volume"])
            self.assertIsNone(item["revenue_change"])
            self.assertIn("缺实际均价", item["reason"])

    def test_missing_unit_cost_only_disables_profit(self):
        latest = dict(self.second, unit_cost=None, reason="成本待核")
        r = supply.analyze([self.first, latest])
        self.assertIsNone(r["gross_profit"])
        self.assertIsNone(r["margin"])
        self.assertEqual(r["bridge"]["total"], 40)
        p = r["scenarios"][0]
        self.assertIsNone(p["gross_profit"])
        self.assertIsNone(p["gross_break_even_volume"])
        self.assertEqual(p["break_even_volume"], .25)
        self.assertEqual(p["revenue_change"], .04)

    def test_product_or_company_mixing_rejected(self):
        for other in (dict(self.second, product="NAND"), dict(self.second, id="TWO"), self.first,
                      dict(self.second, kind="statement"), dict(self.second, date="2026-02-27")):
            with self.assertRaises(ValueError):
                supply.analyze([self.first, other])

    def test_never_compare_incompatible_periods(self):
        for field, value, reason in (("currency", "KRW", "币种"), ("spec", "DDR4", "规格"),
                                     ("volume_unit", "GiB", "数量单位"), ("date", "2026-03-31", "不连续")):
            r = supply.analyze([self.first, dict(self.second, **{field: value})])
            self.assertFalse(r["comparable"])
            self.assertIn(reason, r["comparison_reason"])
            self.assertIsNone(r["previous"])
            self.assertTrue(all(v is None for v in r["changes"].values()))
            self.assertTrue(all(v is None for v in r["bridge"].values()))
            self.assertEqual(r["gross_profit"], 390)

    def test_year_boundary_and_leap_february(self):
        for a, b in (("2023-12-31", "2024-01-31"), ("2024-01-31", "2024-02-29")):
            self.assertTrue(supply.analyze([month(a), month(b)])["comparable"])

    def test_empty_and_single_month(self):
        r = supply.analyze([])
        self.assertIsNone(r["latest"])
        self.assertIsNone(r["inventory_months"])
        self.assertFalse(r["comparable"])
        self.assertTrue(r["warnings"])
        self.assertTrue(all(x["reason"] and x["revenue"] is None for x in r["scenarios"]))
        r = supply.analyze([self.first])
        self.assertFalse(r["comparable"])
        self.assertEqual(r["revenue"], 1000)

    def test_leading_spot_does_not_imply_contract_move(self):
        rows = [self.first, self.second, self.third, month("2026-04-30", spot=6, contract=8),
                month("2026-05-31", spot=5, contract=9)]
        r = supply.analyze(rows)
        self.assertEqual(r["lead_check"], dict(eligible=3, drops=3, followed=1, flat=1, rose=1))
        self.assertEqual(supply.analyze(rows[:2])["lead_check"]["eligible"], 0)
        self.assertEqual(supply.analyze([self.first, dict(self.second, spot=11), self.third])
                         ["lead_check"]["drops"], 0)

    def test_incomplete_windows_excluded(self):
        for last in (dict(self.third, spec="新规格"), dict(self.third, volume_unit="颗"),
                     dict(self.third, contract=None, reason="合约未公开"), dict(self.third, date="2026-04-30")):
            self.assertEqual(supply.analyze([self.first, self.second, last])["lead_check"]["eligible"], 0)

    def test_revisions_and_cutoffs(self):
        t = "2026-06-08T10:30:00+08:00"
        r = demo(at=t)
        old = demo(at=t, strict=True)
        self.assertEqual(r["latest"]["version"], 2)
        self.assertEqual(old["latest"]["version"], 1)
        self.assertEqual(len(r["history"]), 3)
        self.assertEqual(r["revenue"], 416000000)
        self.assertEqual(r["gross_profit"], 52000000)
        self.assertEqual(old["revenue"], 384000000)
        self.assertEqual(old["changes"]["revenue"], -.04)
        self.assertEqual(r["changes"]["revenue"], .04)
        self.assertEqual(demo(day="2026-04-30")["latest"]["date"], "2026-04-30")
        self.assertEqual(demo(at="2026-06-08T03:00:00Z", strict=True), r)

    def test_scenario_does_not_cross_product_boundaries(self):
        self.assertEqual(demo("HYNIX")["changes"]["revenue"], -.28)
        self.assertIsNone(demo(product="HBM")["spot_premium"])
        self.assertIsNone(demo(product="HBM")["changes"]["spot"])
        self.assertGreater(demo(product="HBM")["revenue"], 0)
        self.assertEqual(demo(product="NAND")["latest"]["product"], "NAND")


class TestStress(unittest.TestCase):
    def setUp(self):
        self.row = month("2025-12-31")

    def test_default_pair_same_price_and_different_volume(self):
        first, second = supply.analyze([self.row])["scenarios"]
        self.assertEqual(first["asp"], second["asp"])
        self.assertEqual(first["revenue"], 1040)
        self.assertEqual(second["revenue"], 720)
        self.assertEqual(first["revenue_change"], .04)
        self.assertEqual(second["revenue_change"], -.28)
        self.assertEqual(first["gross_profit"], 260)
        self.assertEqual(first["profit_change"], -.35)
        self.assertEqual(first["break_even_volume"], .25)
        self.assertEqual(first["gross_break_even_volume"], 1.0)

    def test_extreme_decline_and_revenue_threshold(self):
        params = supply.defaults()
        for decline, threshold in [(.2, .25), (.3, 3/7), (.5, 1), (.7, 7/3), (.8, 4)]:
            params[0].update(price=-decline, volume=threshold)
            sc = supply.analyze([self.row], params)["scenarios"][0]
            self.assertAlmostEqual(sc["break_even_volume"], threshold)
            self.assertAlmostEqual(sc["revenue_change"], 0)
            self.assertAlmostEqual(sc["revenue"], 1000)

    def test_margin_pressure_and_supply_limit(self):
        params = supply.defaults()
        params[0].update(price=-.5, volume=1)
        sc = supply.analyze([self.row], params)["scenarios"][0]
        self.assertEqual(sc["revenue_change"], 0)
        self.assertEqual(sc["supply_shortfall"], 40)
        self.assertIn("产能", sc["reason"])
        self.assertIsNone(sc["gross_break_even_volume"])
        self.assertLess(sc["gross_profit"], 0)
        self.assertLess(sc["profit_change"], -1)
        self.assertIn("单位毛利非正", sc["reason"])

    def test_break_even_profit_with_lower_cost(self):
        params = supply.defaults()
        params[0].update(price=-.2, volume=1/3, cost=-.25)
        sc = supply.analyze([dict(self.row, unit_cost=8)], params)["scenarios"][0]
        self.assertEqual(sc["unit_cost"], 6)
        self.assertEqual(sc["gross_break_even_volume"], 0)
        self.assertAlmostEqual(sc["profit_change"], 1/3)

    def test_missing_capacity_is_not_zero(self):
        sc = supply.analyze([dict(self.row, capacity=None, reason="未披露")])["scenarios"][0]
        self.assertIsNone(sc["supply_shortfall"])
        self.assertEqual(sc["gross_profit"], 260)

    def test_zero_shipments_and_rate_limits(self):
        params = supply.defaults()
        params[1].update(volume=-1, cost=-1)
        sc = supply.analyze([self.row], params)["scenarios"][1]
        self.assertEqual(sc["gross_profit"], 0)
        self.assertEqual(sc["revenue_change"], -1)
        self.assertIsNone(sc["margin"])
        r = supply.analyze([dict(self.row, shipments=0)])
        self.assertEqual(r["revenue"], 0)
        self.assertIsNone(r["margin"])
        self.assertIsNone(r["inventory_months"])
        self.assertIsNone(r["scenarios"][0]["break_even_volume"])
        self.assertIsNone(r["scenarios"][0]["profit_change"])

    def test_negative_gross_profit_baseline(self):
        first = dict(self.row, unit_cost=11)
        r = supply.analyze([first, month("2026-01-31", unit_cost=12)])
        self.assertEqual(r["gross_profit"], -200)
        self.assertIsNone(r["changes"]["gross_profit"])
        self.assertIsNone(r["scenarios"][0]["profit_change"])
        self.assertIsNone(r["scenarios"][0]["gross_break_even_volume"])
        self.assertIn("原毛利额非正", r["scenarios"][0]["reason"])

    def test_bad_parameters_not_coerced(self):
        invalid = [{}, [], [None, None], [supply.defaults()[0]], "auto"]
        for i, key, value in [(0, "price", v) for v in (0, -1, -3, .5, float("nan"), None, "-20%")] + [
                (1, "price", 1), (0, "volume", 0), (0, "volume", -.1), (0, "volume", True),
                (0, "volume", 11), (1, "volume", 0), (1, "volume", -1.1), (1, "volume", .1),
                (1, "cost", float("inf")), (0, "cost", -1.01), (0, "cost", False), (0, "x", 1)]:
            params = supply.defaults()
            params[i][key] = value
            invalid.append(params)
        for obj in invalid:
            with self.assertRaises(ValueError, msg=str(obj)):
                supply.analyze([self.row], obj)

    def test_numeric_boundaries_rejected(self):
        for value in (True, 0, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                supply.analyze([dict(self.row, asp=value)])
        with self.assertRaises(ValueError):
            supply.analyze([dict(self.row, asp=1e-250, shipments=1e-250)])

    def test_input_order_immutability_and_finite_json(self):
        rows = [self.row, month("2025-11-30")]
        original = deepcopy(rows)
        params = supply.defaults()
        r = supply.analyze(rows, params)
        self.assertEqual(r, supply.analyze(list(reversed(rows))))
        json.dumps(r, allow_nan=False)
        r["history"][0]["asp"] = 27
        r["assumptions"][0]["price"] = .2
        self.assertEqual(rows, original)
        self.assertEqual(params, supply.defaults())


if __name__ == "__main__":
    unittest.main()
