"""逐样本窗口的日历、时点、缺测、成本和隔离回归。"""
from copy import deepcopy
from datetime import date, timedelta
import unittest
from unittest.mock import patch

import quotes

from monitor_windows import HORIZONS, evaluate


DAY = "2026-06-12"
AT = DAY + "T23:00:00+08:00"
SIGNAL = "2026-02-13"
PATH = ("2026-02-24", "2026-02-25", "2026-02-26", "2026-02-27", "2026-03-02")
STOCK, BENCH = "000001.SZ", "510300.SH"


def plan(market="CN", stock=STOCK, bench=BENCH, days=(SIGNAL,)):
    return dict(id="TEST", universe=[stock], start="2026-01-01", split="2026-02-01",
                end="2026-12-31", benchmarks={market: bench}, rules={"R1": {"signal": "B1"}},
                cost_bps=25, schedule={market: list(days)})


def signal(day=SIGNAL, code=STOCK, trigger=True, rule="R1", env="平稳"):
    return dict(kind="observation", id="TEST", date=day, known=day + "T16:00:00+08:00",
                symbol=code, rule=rule, triggered=trigger, environment=env, reason="模拟观察",
                sha256="a" * 64)


def prices():
    rows = []
    for day in PATH:
        common = dict(kind="trackbar", id="TEST", date=day, known=day + "T15:30:00+08:00")
        rows.append(dict(common, symbol=STOCK, open=100, close=101,
                         high=118 if day == PATH[2] else 101, low=86 if day == PATH[3] else 100))
        rows.append(dict(common, symbol=BENCH, open=200, close=204, high=204, low=200))
    return rows


class WindowsTests(unittest.TestCase):
    def test_entries_exits_and_extrema(self):
        rows = evaluate(plan(), [signal(), *prices()], DAY, AT)
        self.assertEqual([x["horizon"] for x in rows], [5, 10, 20, 60])
        self.assertEqual([x["status"] for x in rows], ["ok", "missing", "missing", "missing"])
        r = rows[0]
        self.assertEqual((r["entry_day"], r["exit_day"]), (PATH[0], PATH[-1]))
        self.assertEqual((r["entry_price"], r["exit_price"]), (100, 101))
        self.assertEqual((r["mfe"], r["mae"]), (.18, -.14))
        self.assertEqual((r["gross"], r["benchmark"], r["cost"]), (.01, .02, .0025))
        self.assertEqual((r["net"], r["excess"]), (.0075, -.0125))
        self.assertEqual((r["observation_hash"], r["observation_reason"]), ("a" * 64, "模拟观察"))

    def test_all_horizons_use_the_exact_nth_close(self):
        records = [signal()]
        day = date.fromisoformat(SIGNAL)
        n = 0
        while n < 60:
            day += timedelta(days=1)
            ready = quotes.available("CN", day)
            if ready:
                n += 1
                common = dict(kind="trackbar", id="TEST", date=str(day), known=ready.isoformat())
                records.append(dict(common, symbol=STOCK, open=100, high=100 + n, low=99, close=100 + n))
                records.append(dict(common, symbol=BENCH, open=50, high=50, low=50, close=50))
        rows = evaluate(plan(), records, DAY, AT)
        self.assertEqual([r["exit_day"] for r in rows], ["2026-03-02", "2026-03-09", "2026-03-23", "2026-05-22"])
        self.assertEqual([r["gross"] for r in rows], [.05, .10, .20, .60])
        self.assertEqual([r["excess"] for r in rows], [.0475, .0975, .1975, .5975])
        self.assertEqual([r["mae"] for r in rows], [-.01] * 4)

    def test_cost_does_not_disappear_in_large_offsetting_returns(self):
        records = prices()
        for row in records:
            row.update(open=1e-12, low=1e-12, high=1e12, close=1e12)
        matched = evaluate(plan(), [signal(), *records], DAY, AT)[0]
        self.assertEqual(matched["excess"], -.0025)

    def test_signal_cutoff(self):
        self.assertFalse(evaluate(plan(), [signal()], "2026-02-12", AT))
        self.assertFalse(evaluate(plan(), [signal()], DAY, SIGNAL + "T07:29:59Z"))
        early = evaluate(plan(), [signal()], DAY, SIGNAL + "T07:30:00Z")
        self.assertEqual(early[0]["status"], "absent")
        self.assertIsNone(early[0]["triggered"])
        self.assertEqual(early[0]["environment"], "未知")
        visible = evaluate(plan(), [signal()], DAY, SIGNAL + "T08:00:00Z")
        self.assertEqual(visible[0]["status"], "pending")

    def test_maturity_checks_both_cutoffs_and_late_quotes(self):
        records = [signal(), *prices()]
        close = PATH[-1]
        self.assertEqual(evaluate(plan(), records, PATH[-2], AT)[0]["status"], "pending")
        self.assertEqual(evaluate(plan(), records, DAY, close + "T07:29:59Z")[0]["status"], "pending")
        self.assertEqual(evaluate(plan(), records, DAY, close + "T07:30:00Z")[0]["status"], "ok")
        records[-2]["known"] = close + "T07:30:01Z"
        self.assertEqual(evaluate(plan(), records, DAY, close + "T07:30:00Z")[0]["status"], "missing")
        self.assertEqual(evaluate(plan(), records, DAY, AT)[0]["status"], "ok")

    def test_interior_gap_or_missing_benchmark_is_not_a_shorter_window(self):
        for lost in (0, 1, 4, 5, 8, 9):
            data = prices()
            gap = data.pop(lost)
            r = evaluate(plan(), [signal(), *data], DAY, AT)[0]
            self.assertEqual(r["status"], "missing")
            self.assertIn(gap["symbol"], r["reason"])
            self.assertIn(gap["date"], r["reason"])
            self.assertEqual(r["exit_day"], PATH[-1])
            for key in ("mfe", "mae", "gross", "benchmark", "net", "excess", "cost", "entry_price"):
                self.assertIsNone(r[key])

    def test_end_limits_signal_dates_only(self):
        p = dict(plan(), end=SIGNAL)
        rows = evaluate(p, [signal(), *prices()], DAY, AT)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertGreater(rows[0]["exit_day"], p["end"])

    def test_split_boundary_is_not_rolled(self):
        p = dict(plan(days=(SIGNAL, PATH[-1])), split=PATH[-1])
        rows = evaluate(p, [signal(), signal(PATH[-1]), *prices()], DAY, AT)
        self.assertEqual({r["status"] for r in rows[:4]}, {"purged"})
        self.assertEqual(rows[0]["period"], "reference")
        self.assertEqual((rows[4]["period"], rows[4]["status"]), ("recent", "missing"))
        p["split"] = "2026-03-03"
        self.assertEqual([r["status"] for r in evaluate(p, [signal(), *prices()], DAY, AT)[:2]],
                         ["ok", "purged"])

    def test_no_backfill_when_first_signal_lacks_prices(self):
        p = plan(days=(PATH[-1], PATH[0], SIGNAL))
        rows = evaluate(p, [signal(PATH[-1]), signal(PATH[0], env="急涨"), signal()], DAY, AT)
        self.assertEqual([r["status"] for r in rows[::4]], ["missing", "overlap", "missing"])
        self.assertEqual(rows[4]["overlap_date"], SIGNAL)
        self.assertEqual(rows[9]["status"], "overlap")
        self.assertEqual(rows[9]["overlap_date"], SIGNAL)

    def test_opportunities_and_occupancy_are_separate(self):
        p = plan(days=(SIGNAL, PATH[0]))
        p["rules"]["R2"] = {"signal": "B2"}
        second = "600000.SH"
        p["universe"].append(second)
        records = [signal(), signal(PATH[0], trigger=False), signal(PATH[0], rule="R2"),
                   signal(PATH[0], code=second)]
        old = deepcopy((p, records))
        rows = evaluate(p, records, DAY, AT)
        self.assertEqual(len(rows), 2 * 2 * 2 * len(HORIZONS))
        self.assertFalse(any(r["status"] == "overlap" for r in rows))
        self.assertEqual(sum(r["status"] == "absent" for r in rows), 16)
        self.assertEqual(sum(r["triggered"] is False for r in rows), 4)
        self.assertEqual(evaluate(p, reversed(records), DAY, AT), rows)
        self.assertEqual((p, records), old)

    def test_foreign_markets_use_local_clock(self):
        # 美股跨夏令时、港股半日市、韩国延迟收盘。各取第 5 日缓冲边界。
        cases = (("US", "TEST.US", "SPY.US", "2026-03-06", "2026-03-13", "20:29", "20:30"),
                 ("HK", "0700.HK", "2800.HK", "2026-02-09", "2026-02-16", "04:39", "04:40"),
                 ("KR", "000660.KS", "069500.KS", "2026-11-12", "2026-11-19", "07:59", "08:00"))
        for market, code, benchmark, start, end, before, ready in cases:
            p = plan(market, code, benchmark, (start,))
            records = [dict(signal(start, code), known=start + "T22:00:00Z")]
            early = evaluate(p, records, end, end + "T" + before + ":59Z")[0]
            self.assertEqual((early["exit_day"], early["status"]), (end, "pending"))
            mature = evaluate(p, records, end, end + "T" + ready + ":00Z")[0]
            self.assertEqual(mature["status"], "missing")

    def test_calendar_gap_never_assumes_weekdays(self):
        start, code = "2026-12-28", "000660.KS"
        p = plan("KR", code, "069500.KS", (start,))
        with patch("trading_calendar.covered", side_effect=lambda _, year: year == 2026):
            rows = evaluate(p, [signal(start, code)], start, start + "T22:00:00Z")
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["status"], "calendar")
            self.assertIsNone(r["exit_day"])
            self.assertIsNone(r["excess"])

    def test_panel_boundary_and_duplicate_guard(self):
        other = dict(signal(), id="OTHER")
        self.assertEqual(evaluate(plan(), [other], DAY, AT)[0]["status"], "absent")
        with self.assertRaisesRegex(ValueError, "单一可见版本"):
            evaluate(plan(), [signal(), signal()], DAY, AT)
        with self.assertRaisesRegex(ValueError, "单一可见版本"):
            evaluate(plan(), prices() * 2, DAY, AT)

    def test_invalid_sampling_days(self):
        for day in ("2026-02-16", "2026-02-21"):
            with self.assertRaisesRegex(ValueError, "无交易"):
                evaluate(plan(days=(day,)), [], DAY, AT)


if __name__ == "__main__":
    unittest.main()
