"""构造多币种收盘账，独立核对资金、七项归因、回撤和缺项。"""
from copy import deepcopy
from datetime import date, timedelta
import json
import unittest

from attribution import PARTS, analyze


def day(n):
    return (date(2026, 1, 1) + timedelta(days=n)).isoformat()


def entry(n, op, **params):
    return dict({"id": op + str(n), "currency": "USD", "date": day(n), "type": op}, **params)


def buy(n, **params):
    return entry(n, "buy", **dict({"book": "core", "basis": "raw", "symbol": "SIM.US",
                                  "shares": 10, "price": "50", "fee": "1"}, **params))


def sell(n, **params):
    return entry(n, "sell", **dict({"lot": "buy1", "shares": 6, "price": "56", "fee": "2"}, **params))


def mark(n, *events, price=None, fix="7", benchmark="100"):
    return dict(id="SYN", date=day(n), previous=day(n - 1) if n else "", base="CNY",
                prices={"SIM.US": price}, fx={"USD": fix}, benchmark_name="模拟", benchmark=benchmark,
                events=list(events), statement=None)


def synthetic():
    return [
        mark(0, entry(0, "deposit", amount="1000")),
        mark(1, buy(1), price="51", benchmark="110"),
        mark(2, sell(2), entry(2, "dividend", amount="5", lot="buy1"),
             entry(2, "withdraw", amount="100"), price="53", fix="7.1", benchmark="121"),
    ]


def statement(n, cash, shares):
    return dict(date=day(n), cash={"USD": cash}, shares={"SIM.US": shares})


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.rows = synthetic()
        self.start, self.mid, self.end = self.rows

    def test_cash_positions_and_external_flows(self):
        r = analyze(self.rows)
        self.assertEqual(r["base"], "CNY")
        self.assertEqual((r["cash_value"], r["invested_value"], r["nav"]), (5239.8, 1505.2, 6745))
        self.assertEqual((r["pnl"], r["funding"]), (455, 6290))
        self.assertEqual([x["flow"] for x in r["history"]], [7000, 0, -710])
        self.assertEqual([x["pnl"] for x in r["history"]], [None, 63, 392])
        self.assertEqual(r["positions"][0]["shares"], 4)
        self.assertEqual(r["cash"][0]["amount"], 738)
        self.assertEqual(r["reconciliation"], "unchecked")

    def test_seven_parts(self):
        r = analyze(self.rows)
        first, last = (x["attribution"] for x in r["history"][1:])
        self.assertEqual(first["allocation"], -700)
        self.assertEqual(first["benchmark"], 700)
        self.assertEqual(first["timing"], 70)
        self.assertEqual(first["fees"], -7)
        # 期初 499 美元现金和 10 股以当期价 53 折算汇差，卖出择时只计 6 股。
        self.assertEqual(last, dict(benchmark=706.3, allocation=-349.3, selection=-217, fx=102.9,
                                    timing=127.8, fees=-14.2, income=35.5, total=392, residual=0))
        self.assertEqual(r["attribution"]["total"], 455)
        self.assertEqual((r["covered"], r["coverage"], r["intervals"]), (2, 1, 2))

    def test_benchmark_rounding_with_recurring_fraction(self):
        self.mid["benchmark"] = "113.000001"
        result = analyze(self.rows)
        for p in [result["attribution"]] + [x["attribution"] for x in result["history"][1:]]:
            self.assertEqual(p["residual"], 0)
            self.assertAlmostEqual(sum(p[key] for key in PARTS), p["total"])

    def test_no_future_balance_or_mutation(self):
        original = deepcopy(self.rows)
        r = analyze(self.rows)
        self.assertEqual(r["history"][:2], analyze(self.rows[:2])["history"])
        self.assertEqual(self.rows, original)
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)

    def test_opening_only(self):
        r = analyze([self.start])
        self.assertIsNone(r["attribution"])
        self.assertEqual((r["history"][0]["index"], r["pnl"]), (1, 0))
        self.assertIsNone(r["coverage"])
        self.assertIsNone(r["total_return"])
        self.assertIsNone(r["max_drawdown"])

    def test_time_weighted_return_excludes_withdrawal(self):
        result = analyze(self.rows)
        self.assertEqual(result["total_return"], .065)
        self.assertEqual(result["max_drawdown"], 0)
        last = result["history"][-1]
        self.assertAlmostEqual(last["period_return"], 392 / 7063)
        self.assertEqual(last["index"], 1.065)

    def test_cash_flows_cannot_mask_drawdown(self):
        rows = [self.start,
                mark(1, entry(1, "withdraw", amount="500"), fix="8"),
                mark(2, entry(2, "deposit", amount="3000"), fix="6"),
                mark(3, fix="7.2")]
        r = analyze(rows)
        self.assertEqual(r["max_drawdown"], -.25)
        self.assertAlmostEqual(r["history"][-1]["drawdown"], -.1)
        self.assertAlmostEqual(r["total_return"], 7.2 / 7 - 1)

    def test_multicurrency_deposits_and_dividends(self):
        self.start["events"].append(entry(0, "deposit", id="local", currency="CNY", amount="900"))
        self.end["events"].append(entry(2, "deposit", id="foreign", currency="HKD", amount="500"))
        self.end["fx"]["HKD"] = "0.91"
        r = analyze(self.rows)
        self.assertEqual(len(r["cash"]), 3)
        self.assertEqual(r["nav"], 6745 + 900 + 455)
        self.assertEqual(r["pnl"], 455)
        self.assertEqual(r["attribution"]["income"], 35.5)

    def test_trade_and_core_share_one_security(self):
        self.mid["events"].append(buy(1, id="tr", shares=2, book="trade", price="52"))
        r = analyze(self.rows)
        self.assertEqual(len(r["positions"]), 1)
        p = r["positions"][0]
        self.assertEqual((p["shares"], p["trade_shares"], p["value"]), (6, 2, 2257.8))

    def test_same_period_round_trip_and_dividend_after_exit(self):
        self.mid["events"].append(sell(1, shares=10))
        self.end["events"] = [entry(2, "dividend", lot="buy1", amount="2")]
        self.end["prices"] = {}
        r = analyze(self.rows)
        self.assertFalse(r["positions"])
        self.assertEqual(r["cash"][0]["amount"], 1059)
        self.assertEqual(r["attribution"]["timing"], 420)
        self.assertEqual(r["attribution"]["fees"], -21)
        self.assertEqual(r["attribution"]["income"], 14.2)

    def test_sold_out_without_close(self):
        self.end["events"] = [sell(2, shares=10)]
        self.end["prices"].clear()
        r = analyze(self.rows)
        self.assertEqual(r["invested_value"], 0)
        self.assertEqual(r["nav"], 7504.7)
        self.assertIsNotNone(r["total_return"])
        self.assertEqual(r["coverage"], .5)
        self.assertIsNone(r["attribution"])
        self.assertIn("已售证券", str(r["warnings"]))

    def test_missing_price_breaks_chain_not_future_periods(self):
        self.mid["prices"]["SIM.US"] = None
        self.rows.append(mark(3, price="53", fix="7.1", benchmark="121"))
        r = analyze(self.rows)
        self.assertEqual(r["pnl"], 455)
        self.assertIsNone(r["history"][1]["nav"])
        self.assertIsNone(r["history"][2]["period_return"])
        self.assertIsNone(r["max_drawdown"])
        self.assertIsNone(r["total_return"])
        self.assertIsNone(r["attribution"])
        self.assertEqual(r["covered"], 1)
        self.assertEqual(r["history"][-1]["attribution"]["total"], 0)
        self.assertEqual(r["history"][-1]["period_return"], 0)
        self.assertIsNone(r["history"][-1]["index"])

    def test_missing_fx_does_not_zero_balance(self):
        self.end["fx"]["USD"] = None
        r = analyze(self.rows)
        self.assertEqual(r["cash"][0]["amount"], 738)
        self.assertEqual(r["positions"][0]["price"], 53)
        for k in ("nav", "cash_value", "invested_value", "funding", "pnl", "attribution"):
            self.assertIsNone(r[k])
        self.assertIsNone(r["positions"][0]["value"])
        self.assertIsNone(r["cash"][0]["value"])

    def test_missing_fx_at_opening(self):
        self.start["fx"] = {}
        r = analyze(self.rows)
        self.assertEqual(r["nav"], 6745)
        self.assertIsNone(r["funding"])
        self.assertIsNone(r["pnl"])
        self.assertIsNone(r["total_return"])
        self.assertEqual(r["coverage"], .5)

    def test_no_exposure_does_not_require_unrelated_fx(self):
        self.start["events"].append(entry(0, "deposit", id="hk", currency="HKD", amount="1"))
        self.start["fx"]["HKD"] = "0.9"
        self.mid["events"].append(entry(1, "withdraw", currency="HKD", amount="1"))
        self.mid["fx"]["HKD"] = "0.8"
        r = analyze(self.rows)
        self.assertEqual(r["pnl"], 454.9)
        self.assertEqual(r["coverage"], 1)

    def test_missing_benchmark_preserves_gain_and_drawdown(self):
        self.mid["benchmark"] = None
        r = analyze(self.rows)
        self.assertEqual((r["pnl"], r["total_return"], r["max_drawdown"]), (455, .065, 0))
        self.assertIsNone(r["attribution"])
        self.assertEqual(r["coverage"], 0)

    def test_benchmark_change_breaks_only_transition(self):
        self.end["benchmark_name"] = "其他指数"
        r = analyze(self.rows)
        self.assertEqual(r["coverage"], .5)
        self.assertFalse(r["history"][-1]["attribution"])
        self.assertIn("基准口径变化", str(r["warnings"]))

    def test_current_statement_mismatch(self):
        self.end["statement"] = statement(2, "738.01", 3)
        r = analyze(self.rows)
        self.assertEqual(r["reconciliation"], "mismatch")
        self.assertEqual([x["difference"] for x in r["differences"]], [-.01, 1])
        self.assertEqual((r["nav"], r["pnl"]), (6745, 455))
        self.assertIsNone(r["total_return"])
        self.assertIsNone(r["attribution"])

    def test_historical_mismatch_retained(self):
        self.mid["statement"] = statement(1, "500", 10)
        self.end["statement"] = statement(2, "738", 4)
        r = analyze(self.rows)
        self.assertEqual(r["reconciliation"], "matched")
        self.assertEqual(r["history"][1]["differences"][0]["difference"], -1)
        self.assertIn(day(1), str(r["warnings"]))
        self.assertEqual(r["covered"], 0)
        self.assertIsNone(r["max_drawdown"])

    def test_initial_deposits_only(self):
        self.start["events"].append(buy(0))
        with self.assertRaisesRegex(ValueError, "首期"):
            analyze(self.rows)

    def test_out_of_window_or_duplicate_entry(self):
        for invalid in (day(0), day(2)):
            with self.subTest(date=invalid), self.assertRaisesRegex(ValueError, "流水日期"):
                self.mid["events"][0]["date"] = invalid
                analyze(self.rows)
        self.mid["events"] = [buy(1, id="deposit0")]
        with self.assertRaisesRegex(ValueError, "重复"):
            analyze(self.rows)

    def test_missing_period_not_replayed_as_no_trade(self):
        for rows in ([self.start, self.end], [self.mid], [self.start, self.start], []):
            with self.subTest(n=len(rows)), self.assertRaises(ValueError):
                analyze(rows)

    def test_base_and_account_cannot_change(self):
        for key in ("base", "id"):
            with self.subTest(field=key), self.assertRaises(ValueError):
                analyze([self.start, dict(self.mid, **{key: "HKD"})])

    def test_invalid_base_fx(self):
        for value in ("0", "1.01", None):
            with self.subTest(rate=value), self.assertRaises(ValueError):
                analyze([dict(self.start, fx={"CNY": value})])

    def test_zero_opening_nav_cannot_link_deposit(self):
        r = analyze([self.start, mark(1, entry(1, "withdraw", amount="1000")),
                     mark(2, entry(2, "deposit", amount="100"))])
        self.assertEqual(r["history"][1]["period_return"], 0)
        self.assertIsNone(r["history"][2]["period_return"])
        self.assertIsNone(r["total_return"])
        self.assertEqual(r["attribution"]["total"], 0)

    def test_loss_exceeds_initial_capital_under_terminal_flow_convention(self):
        r = analyze([self.start, mark(1, entry(1, "deposit", amount="5000"),
                                     buy(1, shares=100), price="5")])
        self.assertEqual(r["pnl"], -31507)
        self.assertIsNone(r["history"][-1]["period_return"])
        self.assertIsNone(r["max_drawdown"])
        self.assertEqual(r["attribution"]["total"], -31507)

    def test_out_of_range_linked_index_rejected(self):
        # 每个循环先大幅盈利，再全额提走利润。期初资金始终只剩 1。
        rows = [mark(0, entry(0, "deposit", amount="1"))]
        for n in range(1, 109, 2):
            rows.append(mark(n, buy(n, shares=1, price="1", fee="0"), price="1000001"))
            rows.append(mark(n + 1, sell(n + 1, lot="buy" + str(n), shares=1, price="1000001", fee="0"),
                             entry(n + 1, "withdraw", amount="1000000"), price="1000001"))
        with self.assertRaisesRegex(ValueError, "超过可显示范围"):
            analyze(rows)

    def test_currency_and_fee_at_six_decimal_places(self):
        self.start["fx"]["USD"] = "0.000001"
        self.mid.update(fx={"USD": "0.000001"}, prices={"SIM.US": "50.000002"},
                        events=[buy(1, price="50.000001", fee="0.000001")])
        r = analyze(self.rows[:2])
        self.assertEqual(r["attribution"]["fees"], -1e-12)
        self.assertEqual(r["attribution"]["timing"], 1e-11)
        self.assertEqual(r["pnl"], 9e-12)
        self.assertEqual(r["attribution"]["residual"], 0)


if __name__ == "__main__":
    unittest.main()
