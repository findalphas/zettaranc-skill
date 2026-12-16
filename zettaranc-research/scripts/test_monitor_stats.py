"""监测分层、时间块、证据不足及预警边界的离线验收。"""
from copy import deepcopy
from datetime import date, timedelta
from math import sqrt
import unittest

from monitor_stats import summarize


PLAN = dict(rules={"A": dict(signal="B1", version="1"), "B": dict(signal="B1", version="2")},
            min_count=3, min_coverage=.8, decay=.02, cost_bps=20)


def sample(i, excess=.04, period="reference", symbol="A.US", status="ok", **fields):
    start = date(2026, 1 if period == "reference" else 4, 1) + timedelta(days=i * 7)
    row = dict(rule="A", market="US", environment="震荡", symbol=symbol, period=period,
               triggered=True, horizon=5, date=str(start), entry_day=str(start + timedelta(days=1)),
               exit_day=str(start + timedelta(days=5)), status=status)
    if status == "ok":
        row.update(excess=excess, net=excess + .01, gross=excess + .012, benchmark=.01,
                   mfe=.2, mae=-.1, cost=.002)
    return dict(row, **fields)


def comparison(early=(.03, .04, .05), late=(-.05, -.04, -.03)):
    return ([sample(i, v) for i, v in enumerate(early)]
            + [sample(i, v, "recent") for i, v in enumerate(late)])


class MonitorStatsTests(unittest.TestCase):
    def test_group_keys_and_order(self):
        rows = [sample(0), sample(1, rule="B"), sample(2, market="CN", symbol="123456.SH"),
                sample(3, environment="趋势"), sample(4, horizon=10)]
        groups = summarize(PLAN, rows)
        self.assertEqual(len(groups), 5)
        self.assertEqual(groups, summarize(PLAN, rows[::-1]))
        self.assertEqual(sum(g["reference"]["n"] for g in groups), 5)
        self.assertEqual([(g["signal"], g["version"]) for g in groups if g["rule"] == "B"],
                         [("B1", "2")])

    def test_wins_require_positive_net_excess(self):
        group = summarize(PLAN, [sample(0, .04), sample(1, 0), sample(2, -.01)])[0]
        part = group["reference"]
        self.assertEqual((part["n"], part["wins"], part["losses"]), (3, 1, 2))
        for key, value in dict(cost=.002, excess=.01, benchmark=.01, net=.02,
                               gross=.022, mfe=.2, mae=-.1).items():
            self.assertAlmostEqual(part[key], value)
        self.assertIsNone(group["change"])
        self.assertIsNone(part["paired_gap"])

    def test_coverage_excludes_purged_pending_and_overlaps(self):
        statuses = ("ok", "ok", "missing", "calendar", "pending", "purged", "overlap")
        group = summarize(PLAN, [sample(i, status=s) for i, s in enumerate(statuses)])[0]
        part = group["reference"]
        self.assertEqual((part["n"], part["total"], part["eligible"], part["coverage"]), (2, 7, 4, .5))
        self.assertEqual(part["signal_coverage"], 1)
        self.assertIn("窗口覆盖不足", group["reason"])

    def test_pending_only(self):
        group = summarize(PLAN, [sample(0, status="pending")])[0]
        part = group["reference"]
        self.assertEqual((part["n"], part["clusters"], part["total"]), (0, 0, 1))
        for field in ("gross", "net", "benchmark", "excess", "coverage", "cost", "mfe", "mae", "se"):
            self.assertIsNone(part[field])
        self.assertIn("暂无可结算", group["reason"])

    def test_absent_observations_gate_all_environments_but_not_other_rules(self):
        absent = sample(4, triggered=None, environment="未知", status="absent")
        self.assertEqual(summarize(PLAN, [absent]), [])
        rows = comparison() + [absent, sample(5, environment="趋势", status="missing")]
        other = [dict(r, rule="B") for r in comparison()]
        groups = summarize(dict(PLAN, min_coverage=.9), rows + other)
        self.assertEqual(len(groups), 3)
        for g in groups:
            if g["rule"] == "A":
                self.assertEqual(g["reference"]["signal_coverage"], .8)
                self.assertEqual(g["control_reference"]["total"], 0)
                self.assertIn("信号覆盖不足", g["reason"])
            else:
                self.assertEqual(g["state"], "alert")

    def test_insufficient_data_does_not_cross_threshold(self):
        rows = comparison() + [sample(3, status="missing")]
        for plan, cause in ((PLAN, "窗口覆盖不足"), (dict(PLAN, min_count=4), "样本不足")):
            group = summarize(plan, rows)[0]
            self.assertEqual(group["state"], "insufficient")
            self.assertIsNone(group["high"])
            self.assertIsNone(group["low"])
            self.assertIn(cause, group["reason"])
        self.assertEqual(summarize(dict(PLAN, min_coverage=.75), rows)[0]["state"], "alert")

    def test_untriggered_controls_stay_separate(self):
        controls = [sample(i, .1, triggered=False, symbol="B.US") for i in range(3)]
        control_only = summarize(PLAN, controls)[0]
        self.assertEqual(control_only["control_reference"]["n"], 3)
        self.assertEqual(control_only["reference"]["n"], 0)
        self.assertEqual(control_only["state"], "insufficient")
        result = summarize(PLAN, controls + comparison())[0]
        self.assertEqual(result["state"], "alert")
        self.assertEqual(result["change"], -.08)

    def test_comparable_days_get_equal_weight(self):
        rows = [sample(0, .04), sample(0, .08, symbol="B.US"), sample(1, -.03), sample(2, .19),
                sample(0, .01, symbol="C.US", triggered=False),
                sample(1, 0, symbol="C.US", triggered=False),
                sample(2, symbol="C.US", triggered=False, status="missing")]
        part = summarize(PLAN, rows)[0]["reference"]
        self.assertEqual(part["paired_days"], 2)
        self.assertAlmostEqual(part["paired_gap"], ((.06 - .01) - .03) / 2)

    def test_same_day_securities_do_not_tighten_interval(self):
        rows = comparison()
        expanded = [dict(r, symbol=code) for r in rows for code in ("A.US", "B.US", "C.US")]
        first = summarize(PLAN, rows)[0]
        second = summarize(PLAN, expanded)[0]
        self.assertEqual((second["reference"]["clusters"], second["reference"]["n"]), (3, 9))
        self.assertAlmostEqual(first["low"], second["low"])
        self.assertAlmostEqual(first["high"], second["high"])

    def test_transitive_overlap_joins_time_blocks(self):
        rows = comparison()
        rows[1].update(symbol="B.US", entry_day="2026-01-06", exit_day="2026-01-10")
        rows[2].update(symbol="C.US", entry_day="2026-01-10", exit_day="2026-01-14")
        result = summarize(PLAN, rows)[0]
        self.assertEqual(result["reference"]["clusters"], 1)
        self.assertEqual(result["state"], "insufficient")
        self.assertIn("时间块不足", result["reason"])

    def test_uneven_blocks_keep_observation_weights(self):
        rows = [sample(0, .01), sample(0, .01, symbol="B.US"), sample(1, .03), sample(2, .07)]
        part = summarize(PLAN, rows)[0]["reference"]
        self.assertAlmostEqual(part["excess"], .03)
        self.assertAlmostEqual(part["se"], sqrt(3 / 2 * (.04 ** 2 + .04 ** 2) / 16))

    def test_no_uncertainty_estimate_if_uniform(self):
        result = summarize(PLAN, comparison([.06] * 4, [-.03] * 4))[0]
        self.assertEqual(result["state"], "insufficient")
        self.assertIsNone(result["low"])
        self.assertIn("变动", result["reason"])

    def test_warning_reports_two_sided_interval_without_mutation(self):
        plan, rows = deepcopy(PLAN), comparison()
        untouched = deepcopy(rows)
        result = summarize(plan, rows)[0]
        self.assertEqual(plan, PLAN)
        self.assertEqual(rows, untouched)
        self.assertEqual(result["state"], "alert")
        self.assertEqual(result["change"], -.08)
        width = 4.303 * sqrt(2 * .01 ** 2 / 3)
        self.assertAlmostEqual(result["low"], -.08 - width)
        self.assertAlmostEqual(result["high"], -.08 + width)
        self.assertLess(result["high"], -PLAN["decay"])

    def test_exact_decline_with_uncertain_interval_is_watch(self):
        rows = comparison((.02, .03, .04), (0, .01, .02))
        result = summarize(PLAN, rows)[0]
        self.assertEqual(result["change"], -.02)
        self.assertEqual(result["state"], "watch")
        self.assertGreater(result["high"], -PLAN["decay"])

    def test_below_threshold_or_improving(self):
        for recent in [(.029, .03, .031), (.04, .05, .06)]:
            result = summarize(PLAN, comparison(late=recent))[0]
            self.assertEqual(result["state"], "stable")


if __name__ == "__main__":
    unittest.main()
