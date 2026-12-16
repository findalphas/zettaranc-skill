"""独立日线样本。验证阈值、历史参考位、竞争解释和数据边界。"""
import copy
from datetime import date, timedelta
import json
import unittest

import structure_phase as phase


def bar(index, close, volume=100, flow=10, *, opening=None, band=0, holders=100):
    op = close - .25 if opening is None else opening
    return dict(date=(date(2026, 1, 1) + timedelta(days=index)).isoformat(),
                open=op, high=max(op, close) + .25, low=min(op, close) - .25,
                close=close, volume=volume, net_flow=flow, turnover=1000,
                method="同口径甲", chip_low=95 + band, chip_high=100 + band, holders=holders)


def trend():
    return [bar(i, 88 + i) for i in range(13)]


def breakout():
    return trend() + [bar(13, 105, 180, band=1)]


def pullback():
    return trend() + [bar(13, 98, 60, opening=99)]


def base():
    return [bar(i, 100) for i in range(12)] + [bar(12, 100, holders=90)]


def study(rows, **context):
    return phase.analyze(rows, context)


class PhaseTest(unittest.TestCase):
    def test_all_explanations_visible(self):
        r = study(breakout())
        self.assertEqual(["建仓", "洗盘", "拉升", "出货"], [x["name"] for x in r["hypotheses"]])
        for card in r["hypotheses"]:
            for field in ("support", "against", "alternative", "invalidation"):
                self.assertTrue(card[field])
        self.assertIn("意图", str(r["warnings"]))
        self.assertNotIn("probability", r)
        json.dumps(r, allow_nan=False)

    def test_empty_input(self):
        r = study([])
        self.assertEqual(r["stage"], "待辨")
        self.assertEqual(r["pattern"], "缺当日报价")
        self.assertIsNone(r["metrics"]["support"])
        self.assertIsNone(r["metrics"]["volume_ratio"])
        self.assertEqual(len(r["hypotheses"]), 4)

    def test_no_reordering_or_duplicate_sessions(self):
        r = trend()
        for rows in (r[::-1], r + [r[-1]]):
            with self.assertRaises(ValueError):
                study(rows)

    def test_no_mutation_or_lookahead(self):
        series = breakout()
        old = copy.deepcopy(series)
        original = study(series)
        self.assertEqual(series, old)
        series.append(bar(14, 90, 230, -15, opening=102, band=-1))
        study(series)
        self.assertEqual(study(series[:-1]), original)
        self.assertIsNone(original["metrics"]["anchor_date"])

    def test_level_excludes_today(self):
        r = study(breakout())
        self.assertEqual(r["stage"], "拉升")
        self.assertEqual(r["pattern"], "放量突破")
        self.assertEqual(r["metrics"]["support"], 95.5)
        self.assertEqual(r["metrics"]["resistance"], 100.25)
        self.assertEqual(r["metrics"]["volume_ratio"], 1.8)
        self.assertEqual(r["metrics"]["change"], .05)

    def test_heavy_boundary(self):
        series = breakout()
        series[-1]["volume"] = 150
        self.assertEqual(study(series)["stage"], "拉升")
        series[-1]["volume"] = 149
        self.assertEqual(study(series)["stage"], "待辨")

    def test_candle_colour_matters(self):
        series = trend() + [bar(13, 105, 180, opening=106, band=1)]
        self.assertEqual(study(series)["stage"], "待辨")
        self.assertNotEqual(study(series)["pattern"], "放量突破")

    def test_false_breakout_checks_fixed_previous_resistance(self):
        series = breakout() + [bar(14, 100.25, 145, -20, opening=104, band=-2)]
        r = study(series)
        self.assertEqual(r["pattern"], "假突破")
        self.assertEqual(r["stage"], "待辨")
        self.assertEqual(r["metrics"]["anchor_date"], series[-2]["date"])
        self.assertEqual(r["metrics"]["anchor_price"], 100.25)
        self.assertNotEqual(r["metrics"]["resistance"], 100.25)
        self.assertIn("100.25", r["hypotheses"][2]["invalidation"])

    def test_small_pullback_holding_old_high_is_not_failure(self):
        series = breakout() + [bar(14, 101, 180, -20, opening=104, band=-2)]
        self.assertNotEqual(study(series)["pattern"], "假突破")

    def test_shrink_boundary(self):
        series = pullback()
        series[-1]["volume"] = 70
        self.assertEqual(study(series)["stage"], "洗盘")
        series[-1]["volume"] = 71
        self.assertEqual(study(series)["stage"], "待辨")

    def test_pullback_requires_prior_advance(self):
        series = pullback()
        series[-12]["close"] = 99
        self.assertNotEqual(study(series)["stage"], "洗盘")

    def test_intraday_low_below_support(self):
        series = pullback()
        series[-1]["low"] = 95.49
        self.assertNotEqual(study(series)["stage"], "洗盘")
        series[-1]["low"] = 95.50
        self.assertEqual(study(series)["stage"], "洗盘")

    def test_failed_pullback_uses_previous_floor(self):
        series = pullback() + [bar(14, 94, 185, -25, opening=99, band=-2)]
        r = study(series)
        self.assertEqual(r["pattern"], "洗盘转弱")
        self.assertEqual(r["stage"], "出货")
        self.assertEqual(r["metrics"]["anchor_price"], 95.5)
        self.assertIn("95.5", r["hypotheses"][1]["invalidation"])
        self.assertNotEqual(r["metrics"]["support"], 95.5)
        self.assertEqual(study(series[:-1])["stage"], "洗盘")

    def test_break_with_low_volume_is_not_distribution(self):
        series = pullback() + [bar(14, 94, 50, -25, opening=99, band=-2)]
        r = study(series)
        self.assertEqual(r["pattern"], "洗盘转弱")
        self.assertEqual(r["stage"], "待辨")

    def test_heavy_stall_after_rise(self):
        series = trend() + [bar(13, 100, 165, -12, opening=100.1, band=-1)]
        r = study(series)
        self.assertEqual(r["pattern"], "放量滞涨")
        self.assertEqual(r["stage"], "出货")

    def test_no_distribution_on_break_without_prior_trend(self):
        series = base() + [bar(13, 90, 200, -20, opening=98, band=-2)]
        self.assertEqual(study(series)["stage"], "待辨")

    def test_base_without_chip_movement_has_holder_evidence(self):
        r = study(base())
        self.assertEqual(r["stage"], "建仓")
        self.assertEqual(r["metrics"]["holder_change"], -.1)
        self.assertEqual(r["metrics"]["flow_ratio"], .01)
        self.assertEqual(r["metrics"]["chip_shift"], "双沿持平")

    def test_base_requires_corroboration(self):
        series = base()
        series[-1]["holders"] = 100
        self.assertEqual(study(series)["stage"], "待辨")
        series[-1].update(chip_low=96, chip_high=101)
        self.assertEqual(study(series)["stage"], "建仓")
        series[-1]["net_flow"] = None
        self.assertEqual(study(series)["stage"], "待辨")

    def test_mixed_chip_edges_do_not_confirm(self):
        series = base()
        series[-1].update(chip_low=94, chip_high=101, holders=100)
        r = study(series)
        self.assertEqual(r["metrics"]["chip_shift"], "双沿未同步")
        self.assertEqual(r["stage"], "待辨")

    def test_uses_exact_five_day_reference(self):
        series = base()
        series[-6]["holders"] = None
        r = study(series)
        self.assertIsNone(r["metrics"]["holder_change"])
        self.assertEqual(r["stage"], "待辨")

    def test_incomparable_method(self):
        series = base()
        series[-6]["method"] = "另一口径"
        r = study(series)
        self.assertEqual(r["metrics"]["chip_shift"], "不可比")
        self.assertIsNone(r["metrics"]["holder_change"])
        self.assertEqual(r["stage"], "待辨")

    def test_conflict_suspends_classification(self):
        series = breakout()
        series[-1]["net_flow"] = -2
        r = study(series)
        self.assertEqual(r["pattern"], "放量突破")
        self.assertEqual(r["stage"], "待辨")
        self.assertIn("冲突", str(r["warnings"]))

    def test_no_single_market_factor_can_prove_stage(self):
        series = breakout()
        series[-1].update(net_flow=None, holders=None, chip_low=None, chip_high=None)
        r = study(series, breadth=.9, excess=.05, sector_excess=.02, etf_flow=50000)
        self.assertEqual(r["stage"], "待辨")
        self.assertEqual(r["pattern"], "放量突破")
        self.assertIn("ETF", str(r["hypotheses"][2]["against"]))
        self.assertIn("标的五日", str(r["hypotheses"][2]["support"]))

    def test_market_and_sector_counterevidence(self):
        r = study(breakout(), breadth=.3, excess=-.05, sector_excess=-.02, etf_flow=-50000)
        self.assertEqual(r["stage"], "拉升")
        notes = str(r["hypotheses"][2]["against"])
        self.assertIn("30.00%", notes)
        self.assertIn("-2.00", notes)
        self.assertIn("-5.00", notes)
        self.assertIn("净赎回", str(r["hypotheses"][3]["against"]))

    def test_missing_high_and_missing_open(self):
        for index, field in ((-8, "high"), (-3, "low"), (-1, "open"), (-1, "high")):
            series = breakout()
            series[index][field] = None
            self.assertEqual(study(series)["stage"], "待辨")

    def test_no_shrink_from_zero_or_missing_volume(self):
        for n in (None, 0):
            for i in (-6, -1):
                series = pullback()
                series[i]["volume"] = n
                r = study(series)
                self.assertEqual(r["stage"], "待辨")
                self.assertIsNone(r["metrics"]["volume_ratio"])

    def test_minimum_lookback(self):
        self.assertEqual(study(breakout()[-12:])["stage"], "拉升")
        self.assertEqual(study(breakout()[-11:])["stage"], "待辨")
        for n in range(12):
            self.assertEqual(study(breakout()[:n])["stage"], "待辨")


if __name__ == "__main__":
    unittest.main()
