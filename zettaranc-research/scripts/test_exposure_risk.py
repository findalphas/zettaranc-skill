"""虚构现金组合的独立风险账，手工核对重叠敞口、交叉损益和区间覆盖。"""
import json
import unittest

import exposure_risk as risk
import quality_engine as qe


DAY = "2026-06-12"


def record(kind, uid, **fields):
    return dict(kind=kind, id=uid, date=DAY, known=DAY + "T09:00:00Z", source="模拟", **fields)


def asset(uid, code, asset_type="stock", state="listed"):
    symbol, market = qe._symbol(code)
    return record("identity", uid, symbol=symbol, currency=qe.MARKETS[market][1], market=market,
                  name=uid, aliases=[], state=state, asset=asset_type)


def holding(uid, **weights):
    return record("holding", uid, members=[dict(id=k, weight=w) for k, w in weights.items()])


def position(code, value, shares, trade=0):
    currency = qe.MARKETS[qe._symbol(code)[1]][1]
    return dict(symbol=code, currency=currency, shares=shares, trade_shares=trade, value=value)


def history():
    rows = []
    for day, (a, fund, fx) in enumerate(((100, 100, 1), (110, 90, 1.1), (99, 99, .99), (99, 99, .99)), 9):
        rows.append(dict(date=f"2026-06-{day:02}", previous=rows[-1]["date"] if rows else "", base="USD",
                         prices={"A.US": str(a), "F.US": str(fund), "0001.HK": "100"}, fx={"HKD": str(fx)}))
    return rows


class ExposureRiskTest(unittest.TestCase):
    def setUp(self):
        self.assets = [asset("A", "A.US"), asset("H", "0001.HK"), asset("F", "F.US", "etf")]
        self.holdings = [holding("F", A=.5, H=.5)]
        self.rows = history()
        self.limits = dict(invested=.9, trade=.1, single=.5, loss=.178)
        self.shock = dict(name="复合压力", price=-.1, overrides={"A.US": -.2}, fx={"HKD": -.2})
        self.rows[-1].update(limits=self.limits, scenarios=[self.shock])
        self.book = dict(nav=1000, reconciliation="matched", cash=[dict(currency="HKD", value=100)],
                         positions=[position("F.US", 600, 6, 1), position("A.US", 200, 2), position("0001.HK", 100, 1)])

    def calc(self, at=DAY + "T12:00:00Z", strict=False):
        view = qe.snapshot(dict(schema=1, records=self.assets + self.holdings), DAY, at, strict)
        result = risk.analyze(self.rows, view, self.book)
        json.dumps(result, allow_nan=False)
        return result

    def test_direct_plus_fund_without_double_count(self):
        report = self.calc()
        self.assertEqual(report["invested"], .9)
        self.assertEqual(report["trade"], .1)
        self.assertEqual((report["direct"], report["indirect"]), (300, 600))
        self.assertEqual(report["overlap"], 900)
        self.assertEqual(sum(row["total"] for row in report["exposures"]), 900)
        self.assertEqual(report["uncovered"], 0)
        first = report["exposures"][0]
        self.assertEqual((first["symbol"], first["weight"]), ("A.US", .5))
        self.assertEqual((first["direct"], first["indirect"]), (200, 300))
        self.assertEqual(set(first["sources"]), {"直持", "F.US"})

    def test_recursive_weights_and_distinct_origins(self):
        self.assets.extend([asset("N", "N.US", "etf"), asset("B", "B.US")])
        self.holdings = [holding("F", N=.6, A=.4), holding("N", A=.5, B=.5)]
        self.book["positions"][0]["value"] = 500
        self.book["positions"].append(position("N.US", 100, 1))
        result = self.calc()
        by_code = {x["symbol"]: x for x in result["exposures"]}
        self.assertEqual(set(by_code), {"A.US", "B.US", "0001.HK"})
        self.assertEqual(by_code["A.US"]["indirect"], 400)
        self.assertEqual(set(by_code["A.US"]["sources"]), {"直持", "N.US", "F.US"})
        self.assertEqual(by_code["B.US"]["indirect"], 200)
        self.assertEqual(result["overlap"], 600)

    def test_gap_is_not_redistributed(self):
        self.holdings = [holding("F", A=.5, H=.25)]
        r = self.calc()
        self.assertEqual((r["indirect"], r["uncovered"], r["overlap"]), (450, 150, 750))
        self.assertAlmostEqual(r["uncovered_ratio"], 1 / 6)
        self.assertAlmostEqual(r["scenarios"][0]["coverage"], 5 / 6)
        self.assertEqual(r["scenarios"][0]["pnl"], -178)
        self.assertIn("未穿透", r["scenarios"][0]["detail"])
        self.assertEqual([b["status"] for b in r["budgets"]], ["范围内", "待核", "范围内", "待核"])

    def test_confirmed_lower_bound_over_budget(self):
        self.holdings = [holding("F", A=.5)]
        self.limits.update(single=.49, loss=.17)
        result = self.calc()
        self.assertEqual([b["status"] for b in result["budgets"]], ["范围内", "超限", "范围内", "超限"])

    def test_cycles_delisted_unknown_are_uncovered(self):
        self.assets.extend([asset("N", "N.US", "etf"), asset("D", "D.US", state="delisted")])
        self.holdings = [holding("F", A=.1, N=.9), holding("N", F=.5, UNKNOWN=.25, D=.25)]
        result = self.calc()
        self.assertEqual(result["indirect"], 60)
        self.assertEqual(result["uncovered"], 540)
        for msg in ("循环", "退市", "UNKNOWN"):
            self.assertIn(msg, str(result["warnings"]))

    def test_unavailable_fund_holdings(self):
        self.holdings = []
        r = self.calc()
        self.assertEqual((r["direct"], r["indirect"], r["uncovered"]), (300, 0, 600))
        self.assertEqual(r["overlap"], 0)
        self.assertEqual(r["scenarios"][0]["status"], "待核")

    def test_no_identity_does_not_imply_stock(self):
        self.assets = []
        self.holdings = []
        r = self.calc()
        self.assertEqual(r["uncovered_ratio"], 1)
        self.assertEqual(r["exposures"], [])
        self.assertEqual(r["scenarios"][0]["coverage"], 0)
        self.assertEqual(r["budgets"][1]["status"], "待核")

    def test_dual_ids_do_not_merge_distinct_instruments(self):
        self.assets.append(asset("SECOND", "A.US"))
        r = self.calc()
        self.assertEqual(r["direct"], 100)
        self.assertEqual(r["uncovered"], 500)
        self.assertEqual(r["overlap"], 400)
        self.assertIn("不唯一", str(r["warnings"]))

    def test_published_and_collected_compositions(self):
        self.holdings.append(dict(holding("F", A=1), known=DAY + "T11:00:00Z", collected=DAY + "T11:30:00Z"))
        for x in self.assets + self.holdings[:1]:
            x["collected"] = x["known"]
        moment = DAY + "T11:15:00Z"
        self.assertEqual(self.calc(moment)["exposures"][0]["total"], 800)
        self.assertEqual(self.calc(moment, True)["exposures"][0]["total"], 500)
        self.assertEqual(self.calc(strict=True)["exposures"][0]["total"], 800)

    def test_price_then_fx_including_cash(self):
        s = self.calc()["scenarios"][0]
        # 基金含 A 与港股各 300，直接持有 A 200、港股 100，另有港元现金 100。
        self.assertEqual(s["price_pnl"], -140)
        self.assertEqual(s["fx_pnl"], -38)
        self.assertEqual(s["pnl"], -178)
        self.assertEqual(s["nav"], 822)
        self.assertEqual(s["loss"], .178)
        self.assertEqual(s["status"], "范围内")

    def test_shock_parent_etf_not_applied_twice(self):
        self.shock["overrides"]["F.US"] = -.8
        scenario = self.calc()["scenarios"][0]
        self.assertEqual(scenario["pnl"], -178)
        self.assertIn("未匹配", scenario["detail"])

    def test_worst_scenario_and_favorable_change(self):
        self.rows[-1]["scenarios"].extend([dict(name="上行", price=.2, fx={}, overrides={}),
                                           dict(name="下行", price=-.4, fx={}, overrides={})])
        r = self.calc()
        self.assertEqual(r["scenarios"][1]["pnl"], 180)
        self.assertEqual(r["scenarios"][1]["loss"], 0)
        self.assertEqual(r["budgets"][-1]["actual"], .36)
        self.assertEqual(r["budgets"][-1]["status"], "超限")

    def test_budget_edges_and_trade_fraction(self):
        self.assertTrue(all(b["status"] == "范围内" for b in self.calc()["budgets"]))
        self.limits.update(invested=.89, single=.49, trade=.09, loss=.17)
        self.assertTrue(all(b["status"] == "超限" for b in self.calc()["budgets"]))
        self.book.update(nav=10000.005000000001, cash=[dict(currency="HKD", value=8900.00445)],
                         positions=[position("A.US", 1100.0005500000002, 1)])
        self.limits["invested"] = .11
        self.assertEqual(self.calc()["budgets"][0]["status"], "范围内")
        self.shock.update(price=-1, overrides={}, fx={"HKD": -1})
        s = self.calc()["scenarios"][0]
        self.assertEqual(s["nav"], 0)
        self.assertEqual(s["loss"], 1)

    def test_optional_budgets(self):
        self.limits.clear()
        r = self.calc()
        self.assertTrue(all(b["status"] == "未设置" for b in r["budgets"]))
        self.assertEqual(r["scenarios"][0]["status"], "未设置")

    def test_mismatch_pauses_budget_verdicts(self):
        self.book["reconciliation"] = "mismatch"
        self.limits.update(loss=.01)
        result = self.calc()
        self.assertTrue(all(b["status"] == "待核" for b in result["budgets"]))
        self.assertEqual(result["scenarios"][0]["status"], "待核")
        self.assertIn("对账", str(result["warnings"]))

    def test_missing_quote_does_not_become_zero(self):
        self.book.update(nav=None)
        self.book["positions"][0]["value"] = None
        r = self.calc()
        for key in ("overlap", "indirect", "invested", "trade", "uncovered_ratio"):
            self.assertIsNone(r[key])
        self.assertIsNone(r["scenarios"][0]["pnl"])
        self.assertIsNone(r["scenarios"][0]["coverage"])
        self.assertTrue(all(b["status"] == "待核" for b in r["budgets"]))

    def test_cash_only_under_fx_stress(self):
        self.book.update(nav=100, positions=[])
        r = self.calc()
        self.assertEqual(r["invested"], 0)
        self.assertEqual(r["exposures"], [])
        self.assertEqual(r["correlations"], [])
        self.assertEqual(r["scenarios"][0]["pnl"], -20)
        self.assertEqual(r["scenarios"][0]["loss"], .2)

    def test_zero_net_value_is_not_a_pass(self):
        self.book.update(nav=0, cash=[], positions=[])
        r = self.calc()
        self.assertIsNone(r["invested"])
        self.assertIsNone(r["scenarios"][0]["loss"])
        self.assertTrue(all(b["status"] == "待核" for b in r["budgets"]))

    def test_joint_base_currency_returns(self):
        r = self.calc()
        pairs = {(c["left"], c["right"]): c for c in r["correlations"]}
        self.assertEqual(len(pairs), 3)
        self.assertEqual(pairs["A.US", "F.US"]["value"], -1)
        # 港股本币价格不变，汇率使其本位币收益率与 A 完全同步。
        self.assertEqual(pairs["0001.HK", "A.US"]["value"], 1)
        self.assertTrue(all(c["coverage"] == 1 for c in r["correlations"]))

    def test_missing_price_removes_both_neighboring_intervals(self):
        self.rows[1]["prices"]["A.US"] = None
        for pair in self.calc()["correlations"]:
            if "A.US" in (pair["left"], pair["right"]):
                self.assertEqual((pair["covered"], pair["intervals"]), (1, 3))
                self.assertAlmostEqual(pair["coverage"], 1 / 3)
                self.assertIsNone(pair["value"])
            else:
                self.assertEqual(pair["covered"], 3)

    def test_missing_fx_is_not_forward_filled(self):
        self.rows[2]["fx"] = {}
        pair = self.calc()["correlations"][0]
        self.assertEqual(pair["covered"], 1)
        self.assertIn("不足", pair["reason"])

    def test_constant_returns_are_not_zero_correlation(self):
        for row in self.rows:
            row["prices"]["A.US"] = "100"
        pair = self.calc()["correlations"][0]
        self.assertEqual(pair["covered"], 3)
        self.assertIn("无波动", pair["reason"])
        self.assertIsNone(pair["value"])

    def test_break_in_day_chain_not_bridged(self):
        self.rows[2]["previous"] = "2026-06-08"
        self.assertTrue(all(c["covered"] == 2 for c in self.calc()["correlations"]))

    def test_single_valuation_date(self):
        self.rows = self.rows[-1:]
        self.assertTrue(all(p["coverage"] is None for p in self.calc()["correlations"]))


if __name__ == "__main__":
    unittest.main()
