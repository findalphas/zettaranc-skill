"""独立模拟面板。检查两端版本、有效期、方向判断及局部暴露，不依赖演示文件。"""
import copy
import json
import unittest

import macro_engine as engine
import quality_engine as qe


DAY = "2026-06-12"
PREV = "2026-06-11"


def observation(metric, value, day=DAY, **options):
    row = dict(kind="macro", id="A", date=day, known=day + "T17:00:00+08:00", source="模拟",
               metric=metric, value=value, unit="点", name=metric, direction=1, max_age=3, release="first")
    row.update(options)
    return row


def panel(*changes):
    changes = changes or (1, 1, 1, 1, 1)
    return [r for metric, delta in zip(qe.MACRO_METRICS, changes)
            for r in (observation(metric, 100, PREV), observation(metric, 100 + delta))]


def exposure(day=PREV, **directions):
    weights = dict.fromkeys(qe.MACRO_METRICS, 0)
    weights.update(directions)
    member = dict(market="US", style="成长", sector="模拟行业", weights=weights, thesis="模拟假设")
    return dict(kind="exposure", id="A", date=day, known=day + "T09:00:00+08:00", source="模拟",
                members=[member])


def revision(row, value, known=DAY + "T18:00:00+08:00"):
    return dict(row, release="withdrawn" if value is None else "revision",
                value=value, known=known, reason="修正模拟值")


def history(rows):
    return qe.snapshot(dict(schema=1, records=rows), DAY, DAY + "T23:59:59+08:00")["history"]


def study(rows, day=DAY):
    return engine.analyze(history(rows), day)


def impact(rows, **directions):
    return study(rows + [exposure(**directions)])["exposures"][0]["latest"]


class MacroEngineTest(unittest.TestCase):
    def test_empty(self):
        result = study([])
        self.assertEqual(result["latest"]["status"], "资料不足")
        self.assertEqual(result["first"]["missing"], 5)
        self.assertEqual([r["label"] for r in result["latest"]["factors"]],
                         ["利率", "汇率", "信用", "流动性", "风险偏好"])
        self.assertIsNone(result["exposure_date"])
        self.assertEqual(result["exposures"], [])
        self.assertTrue(result["warnings"])
        json.dumps(result, allow_nan=False)

    def test_no_mutation_and_input_order(self):
        rows = history(panel() + [exposure(rate=1), revision(panel()[1], 98)])
        original = copy.deepcopy(rows)
        self.assertEqual(engine.analyze(rows, DAY), engine.analyze(rows[::-1], DAY))
        self.assertEqual(original, rows)

    def test_no_cross_panel_blending(self):
        with self.assertRaisesRegex(ValueError, "面板"):
            study(panel() + [dict(exposure(rate=1), id="B")])

    def test_day_upper_bound(self):
        rows = panel() + [exposure(DAY, rate=1)]
        result = study(rows, PREV)
        self.assertEqual(result["latest"]["missing"], 5)
        self.assertNotIn(DAY, str(result))
        self.assertIsNone(result["exposure_date"])

    def test_minimum_agreement(self):
        for sign, status in ((1, "偏支持"), (-1, "偏承压")):
            enough = study(panel(sign, sign, sign, 0, 0))["latest"]
            self.assertEqual(enough["status"], status)
            self.assertEqual(enough["neutral"], 2)
            self.assertEqual(study(panel(sign, sign, 0, 0, 0))["latest"]["status"], "方向不明")

    def test_one_dissent_vetoes_direction(self):
        state = study(panel(-1, 1, 1, 1, 1))["latest"]
        self.assertEqual(state["status"], "方向冲突")
        self.assertEqual((state["support"], state["pressure"]), (4, 1))

    def test_missing_precedes_disagreement(self):
        state = study(panel(-1, 1, 1, 1))["latest"]
        self.assertEqual(state["status"], "资料不足")
        self.assertEqual((state["support"], state["pressure"], state["missing"]), (3, 1, 1))
        self.assertIsNone(state["factors"][-1]["signal"])

    def test_inverse_series_and_decimal_change(self):
        rows = panel()
        rows[0].update(direction=-1, value=-0.1)
        rows[1].update(direction=-1, value=-0.3)
        rate = study(rows)["latest"]["factors"][0]
        self.assertEqual(rate["delta"], -0.2)
        self.assertEqual(rate["signal"], 1)

    def test_flat_is_not_missing(self):
        rows = panel(0, 0, 0, 0, 0)
        rows[0]["value"] = rows[1]["value"] = 0
        state = study(rows)["latest"]
        self.assertEqual(state["neutral"], 5)
        self.assertEqual(state["status"], "方向不明")
        self.assertEqual(state["factors"][0]["delta"], 0)

    def test_both_revisions_affect_comparison(self):
        rows = panel()
        rows.extend([revision(rows[0], 103), revision(rows[1], 102)])
        result = study(rows)
        first, last = (result[k]["factors"][0] for k in ("first", "latest"))
        self.assertEqual((first["previous"], first["value"], first["delta"]), (100, 101, 1))
        self.assertEqual((last["previous"], last["value"], last["delta"]), (103, 102, -1))
        self.assertEqual(result["revisions"], ["利率"])
        self.assertNotEqual(first["previous_sha256"], last["previous_sha256"])
        self.assertNotEqual(first["sha256"], last["sha256"])

    def test_only_previous_revised(self):
        rows = panel()
        result = study(rows + [revision(rows[0], 105)])
        self.assertEqual(result["revisions"], ["利率"])
        self.assertEqual(result["latest"]["status"], "方向冲突")
        self.assertEqual(result["first"]["status"], "偏支持")

    def test_select_by_instant_not_timestamp_string(self):
        rows = panel()
        rows.extend([revision(rows[1], 95, DAY + "T08:00:00-04:00"),
                     revision(rows[1], 107, DAY + "T18:00:00+08:00")])
        rate = study(rows)["latest"]["factors"][0]
        self.assertEqual(rate["value"], 95)
        self.assertEqual(rate["release"], "revision")
        self.assertEqual(rate["known"], DAY + "T08:00:00-04:00")

    def test_missing_first_never_backfilled(self):
        for index, field in ((0, "previous"), (1, "value")):
            rows = panel()
            rows[index] = revision(rows[index], rows[index]["value"])
            result = study(rows)
            factor = result["first"]["factors"][0]
            self.assertIsNone(factor[field])
            self.assertIsNone(factor["signal"])
            self.assertIn("首发", factor["reason"])
            self.assertEqual(result["latest"]["status"], "偏支持")

    def test_withdrawal_prevents_fallback(self):
        for index in (0, 1):
            rows = panel() + [observation("rate", 99, "2026-06-10")]
            result = study(rows + [revision(rows[index], None)])
            self.assertEqual(result["first"]["status"], "偏支持")
            self.assertEqual(result["latest"]["missing"], 1)
            rate = result["latest"]["factors"][0]
            self.assertIn("撤回", rate["reason"])
            self.assertEqual((rate["date"], rate["previous_date"]), (DAY, PREV))
            self.assertIsNone(rate["delta"])

    def test_missing_value_is_not_zero(self):
        rows = panel()
        rows[1].update(value=None, reason="无有效报价")
        rate = study(rows)["latest"]["factors"][0]
        self.assertIn("缺失", rate["reason"])
        self.assertIsNone(rate["signal"])

    def test_earlier_revision_cannot_displace_newer_periods(self):
        rows = panel()
        old = observation("rate", 50, "2026-06-10")
        self.assertEqual(study(rows + [old, revision(old, None)]), study(rows))

    def test_definition_breaks(self):
        for key, value in (("direction", -1), ("unit", "万元"), ("name", "替换指标")):
            rows = panel()
            rows[1][key] = value
            rate = study(rows)["latest"]["factors"][0]
            self.assertEqual(rate[key], value)
            self.assertEqual(rate["previous_" + key], rows[0][key])
            self.assertIn("跨期变化", rate["reason"])
            self.assertIsNone(rate["signal"])
            self.assertIsNone(rate["delta"])

    def test_current_staleness_boundary(self):
        self.assertEqual(study(panel(), "2026-06-15")["latest"]["status"], "偏支持")
        stale = study(panel(), "2026-06-16")["latest"]
        self.assertEqual(stale["missing"], 5)
        self.assertIn("过期", stale["factors"][0]["reason"])

    def test_prior_gap_uses_previous_limit(self):
        rows = panel()
        rows[0]["date"] = "2026-06-09"
        rows[1]["max_age"] = 1
        self.assertEqual(study(rows)["latest"]["status"], "偏支持")
        rows[0]["date"] = "2026-06-08"
        state = study(rows)["latest"]
        self.assertEqual(state["missing"], 1)
        self.assertIn("相隔", state["factors"][0]["reason"])

    def test_lagging_series_even_if_not_expired(self):
        rows = panel()
        rows[1] = observation("rate", 99, "2026-06-10")
        result = study(rows)
        self.assertEqual(result["latest"]["missing"], 1)
        self.assertIn("未同步", result["latest"]["factors"][0]["reason"])
        self.assertIn("本期观测日未同步", str(result["warnings"]))

    def test_different_prior_dates_warn(self):
        rows = panel()
        rows[0]["date"] = "2026-06-10"
        result = study(rows)
        self.assertEqual(result["latest"]["status"], "偏支持")
        self.assertIn("上期观测日未同步", str(result["warnings"]))

    def test_latest_exposure_table_replaces_previous(self):
        result = study(panel() + [exposure(credit=1), exposure(DAY, rate=-1)])
        self.assertEqual(result["exposure_date"], DAY)
        self.assertEqual(len(result["exposures"]), 1)
        item = result["exposures"][0]["latest"]
        self.assertEqual(item["status"], "承压")
        self.assertEqual(item["pressures"], ["利率"])

    def test_exposure_withdrawal(self):
        active = exposure(rate=1)
        removed = dict(active, known=DAY + "T10:00:00Z", reason="撤销登记", members=[])
        result = study(panel() + [active, removed])
        self.assertEqual(result["exposures"], [])
        self.assertEqual(result["exposure_date"], PREV)
        self.assertIn("暴露表", str(result["warnings"]))

    def test_only_selected_signals_matter(self):
        rows = panel(1, -1, 0)
        item = impact(rows, fx=-1)
        self.assertEqual(item["status"], "支持")
        self.assertEqual(item["supports"], ["汇率"])
        self.assertEqual(item["missing"], [])
        self.assertEqual(impact(rows, risk=1)["status"], "资料不足")
        self.assertEqual(impact(rows, credit=-1)["status"], "方向不明")
        self.assertEqual(impact(rows)["status"], "资料不足")

    def test_exposure_conflict_and_missing(self):
        item = impact(panel(), rate=1, risk=-1)
        self.assertEqual(item["status"], "方向冲突")
        self.assertIn("利率", item["review"])
        self.assertIn("风险偏好", item["review"])
        item = impact(panel(1, 1, 0), rate=1, fx=-1, credit=1, risk=-1)
        self.assertEqual(item["status"], "资料不足")
        self.assertEqual(item["missing"], ["风险偏好"])
        self.assertEqual(item["neutral"], ["信用"])
        self.assertEqual(item["pressures"], ["汇率"])
        self.assertEqual(item["supports"], ["利率"])

    def test_exposure_rechecks_same_thesis_on_revision(self):
        rows = panel() + [exposure(credit=1)]
        examples = study(rows + [revision(rows[5], 98)])["exposures"]
        self.assertEqual(examples[0]["first"]["status"], "支持")
        self.assertEqual(examples[0]["latest"]["status"], "承压")
        self.assertIn("信用", examples[0]["latest"]["review"])
        self.assertEqual(examples[0]["thesis"], "模拟假设")


if __name__ == "__main__":
    unittest.main()
