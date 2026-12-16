"""事件窗口离线回归。交易日历、报价和披露全部为测试虚构值。"""
from copy import deepcopy
from datetime import date
import unittest

import event_window
import quality_engine as qe


class EventWindowTest(unittest.TestCase):
    def setUp(self):
        self.target = dict(kind="identity", id="S", symbol="EXAMPLE.US", name="模拟公司", market="US",
                           currency="USD", aliases=[], asset="stock", date="2025-01-01", state="listed",
                           known="2025-01-01T20:00:00Z", source="模拟")
        self.index = dict(self.target, id="B", symbol="SAMPLE.US", asset="etf")
        self.rows = [self.target, self.index]
        self.release = dict(id="S", role="release", known="2026-06-10T20:10:00Z", date="2026-06-10")
        s = {3: 100, 10: 120, 11: 126, 15: 114, 17: 108}
        b = {3: 200, 10: 204, 11: 206, 15: 202, 17: 200}
        for i in range(1, 19):
            day = date(2026, 6, i)
            d = day.isoformat()
            trading = day.weekday() < 5
            cal = dict(kind="calendar", id="US", market="US", date=d, timezone="America/New_York",
                       open=trading, close="16:00" if trading else None, source="模拟", known="2026-05-01T15:00:00Z")
            self.rows.append(cal)
            if trading:
                cal["start"] = "09:30"
                for key, value in (("S", s.get(i, 100 + i)), ("B", b.get(i, 200 + i))):
                    self.rows.append(dict(kind="bar", id=key, date=d, close=value * 2, adjusted=value,
                                          status="trading", source="模拟", known=d + "T20:01:00Z"))

    def point(self, offset):
        return next(r for r in self.result["points"] if r["offset"] == offset)

    def row(self, key, num):
        return next(r for r in self.rows if r["id"] == key and r["date"] == f"2026-06-{num:02}")

    def run_window(self, day="2026-06-18", benchmark=True, rows=None):
        self.result = event_window.analyze(self.rows if rows is None else rows, self.target, self.release,
                                           day, self.index if benchmark else None)
        return self.result

    def test_advance_and_reversal(self):
        original = deepcopy(self.rows)
        r = self.run_window()
        self.assertEqual(r["session"], "post")
        self.assertEqual(r["base_day"], "2026-06-10")
        self.assertEqual([p["offset"] for p in r["points"]], [-5, -3, -1, 0, 1, 3, 5])
        self.assertEqual(self.point(-5)["close"], 200)
        self.assertEqual(self.point(-5)["adjusted"], 100)
        self.assertEqual(self.point(-5)["benchmark_close"], 400)
        self.assertEqual(self.point(-5)["benchmark"], 200)
        self.assertAlmostEqual(self.point(-5)["change"], .2)
        self.assertAlmostEqual(self.point(-5)["excess"], .18)
        self.assertAlmostEqual(self.point(0)["change"], 0)
        self.assertAlmostEqual(self.point(1)["change"], .05)
        self.assertAlmostEqual(self.point(1)["excess"], .05 - 2 / 204)
        self.assertAlmostEqual(self.point(3)["change"], -.05)
        self.assertAlmostEqual(self.point(5)["change"], -.1)
        self.assertEqual(len(r["calendar_days"]), 15)
        self.assertEqual(self.rows, original)
        self.assertEqual(r, self.run_window(rows=self.rows[::-1]))

    def test_cross_midnight_and_boundaries(self):
        for stamp, expected, base in [
            ("2026-06-10T13:29:59.999999Z", "pre", "2026-06-09"),
            ("2026-06-10T13:30:00Z", "during", "2026-06-09"),
            ("2026-06-11T03:59:59+08:00", "during", "2026-06-09"),
            ("2026-06-11T04:00:00+08:00", "post", "2026-06-10"),
            ("2026-06-11T00:01:00Z", "post", "2026-06-10"),
        ]:
            with self.subTest(stamp=stamp):
                self.release["known"] = stamp
                r = self.run_window()
                self.assertEqual((r["session"], r["base_day"]), (expected, base))
                self.assertTrue(r["local_time"].endswith("-04:00"))
                if stamp.endswith("04:00:00+08:00"):
                    self.assertTrue(any("相同" in x for x in r["warnings"]))
                if expected == "during":
                    self.assertTrue(any("午间" in x for x in r["warnings"]))

    def test_short_session_uses_imported_hours(self):
        self.row("US", 10)["close"] = "13:00"
        self.release["known"] = "2026-06-10T18:00:00Z"
        self.assertEqual(self.run_window()["session"], "post")
        self.assertEqual(self.point(1)["date"], "2026-06-11")

    def test_missing_start_preserves_known_closing_boundary(self):
        del self.row("US", 10)["start"]
        self.assertEqual(self.run_window()["session"], "post")
        self.release["known"] = "2026-06-10T12:00:00Z"
        r = self.run_window()
        self.assertEqual(r["session"], "unknown")
        self.assertEqual(r["base_day"], "2026-06-09")
        self.assertEqual(self.point(1)["date"], "2026-06-10")
        self.assertTrue(any("开市时刻" in x for x in r["warnings"]))

    def test_weekend_release(self):
        self.release.update(known="2026-06-13T18:00:00Z", date="2026-06-13")
        r = self.run_window()
        self.assertEqual(r["session"], "closed")
        self.assertEqual(r["base_day"], "2026-06-12")
        self.assertEqual(self.point(1)["date"], "2026-06-15")
        self.assertIsNone(self.point(5)["date"])

    def test_nontrading_data_conflict(self):
        self.rows.append(dict(self.row("S", 12), date="2026-06-13"))
        r = self.run_window()
        self.assertEqual(self.point(1)["date"], "2026-06-11")
        self.assertIsNone(self.point(3)["date"])
        self.assertTrue(any("冲突" in x for x in r["warnings"]))

    def test_gap_never_skipped(self):
        self.rows.remove(self.row("US", 13))
        self.run_window()
        self.assertIsNotNone(self.point(1)["change"])
        self.assertIsNone(self.point(3)["change"])
        self.assertIn("2026-06-13", self.point(5)["reason"])

    def test_gap_before_only_affects_older_endpoints(self):
        self.rows.remove(self.row("US", 4))
        self.run_window()
        self.assertIsNone(self.point(-5)["date"])
        self.assertIsNotNone(self.point(-3)["date"])
        self.assertIsNotNone(self.point(3)["change"])

    def test_missing_day_zero_calendar(self):
        self.rows.remove(self.row("US", 10))
        r = self.run_window()
        self.assertIsNone(r["base_day"])
        self.assertEqual(r["session"], "unknown")
        self.assertTrue(all(p["date"] is None and p["reason"] for p in r["points"]))

    def test_suspension_and_missing_bar_keep_dates(self):
        self.row("S", 11).update(status="suspended", close=None, adjusted=None, reason="模拟停牌")
        self.rows.remove(self.row("S", 15))
        self.run_window()
        self.assertIsNone(self.point(1)["change"])
        self.assertIn("停牌", self.point(1)["reason"])
        self.assertIsNone(self.point(3)["change"])
        self.assertIsNotNone(self.point(3)["benchmark_change"])
        self.assertEqual(self.point(5)["date"], "2026-06-17")
        self.assertAlmostEqual(self.point(5)["change"], -.1)

    def test_no_raw_substitution(self):
        self.row("S", 10)["adjusted"] = None
        self.run_window()
        self.assertEqual(self.point(0)["close"], 240)
        self.assertIsNone(self.point(0)["adjusted"])
        self.assertIsNone(self.point(1)["change"])
        self.assertIsNone(self.point(1)["excess"])
        self.assertIn("基线", self.point(1)["reason"])
        self.assertIsNotNone(self.point(1)["benchmark_change"])

    def test_unconfirmed_bar_before_close(self):
        self.row("S", 11)["known"] = "2026-06-11T19:59:59Z"
        self.run_window()
        self.assertIsNone(self.point(1)["close"])
        self.assertIn("早于", self.point(1)["reason"])

    def test_first_listing_and_delisting(self):
        self.target["date"] = "2026-06-08"
        self.rows.append(dict(self.target, date="2026-06-16", state="delisted"))
        self.run_window()
        self.assertIsNone(self.point(-5)["close"])
        self.assertIsNotNone(self.point(-1)["close"])
        self.assertIsNotNone(self.point(3)["close"])
        self.assertIsNone(self.point(5)["close"])

    def test_no_benchmark(self):
        r = self.run_window(benchmark=False)
        self.assertTrue(all(p["benchmark"] is None and p["excess"] is None for p in r["points"]))
        self.assertIsNotNone(self.point(1)["change"])
        self.assertTrue(any("基准" in x for x in r["warnings"]))

    def test_absent_benchmark_anchor(self):
        self.rows.remove(self.row("B", 10))
        self.run_window()
        self.assertIsNone(self.point(1)["benchmark_change"])
        self.assertIsNone(self.point(1)["excess"])
        self.assertAlmostEqual(self.point(1)["change"], .05)

    def test_no_cross_market_or_self_benchmark(self):
        for bad in [self.target, dict(self.index, market="KR")]:
            with self.assertRaises(ValueError):
                event_window.analyze(self.rows, self.target, self.release, "2026-06-18", bad)

    def test_strict_history_cutoff(self):
        self.row("S", 11)["collected"] = "2026-06-11T21:00:00Z"
        for row in self.rows:
            row.setdefault("collected", row["known"])
        for strict in [False, True]:
            snapshot = qe.snapshot({"schema": 1, "records": self.rows}, "2026-06-11", "2026-06-11T20:30:00Z", strict)
            r = self.run_window("2026-06-11", rows=snapshot["records"])
            self.assertEqual(self.point(1)["change"] is None, strict)
            self.assertIsNone(self.point(3)["date"])
            self.assertLessEqual(max(r["calendar_days"]), "2026-06-11")

    def test_no_future_day_even_with_later_records(self):
        self.run_window("2026-06-10")
        self.assertIsNone(self.point(1)["date"])
        self.assertIsNone(self.point(5)["adjusted"])
        with self.assertRaises(ValueError):
            self.run_window("2026-06-09")

    def test_no_revision_instead_of_release(self):
        for update in ({"role": "repost"}, {"role": "revision"}, {"id": "B"}, {"date": "2026-06-11"}):
            with self.assertRaises(ValueError):
                event_window.analyze(self.rows, self.target, dict(self.release, **update), "2026-06-18")

    def test_other_market_and_unrelated_rows_ignored(self):
        earlier = self.run_window()
        self.rows.append(dict(self.row("S", 11), id="X", date="2026-06-13"))
        self.rows.append(dict(self.row("US", 13), id="KR", market="KR", open=True, close="15:30"))
        self.assertEqual(self.run_window(), earlier)

    def test_exchange_midnight_korea(self):
        self.target["market"] = "KR"
        self.release["known"] = "2026-06-09T15:10:00Z"
        for row in self.rows:
            if row["kind"] == "calendar":
                row.update(id="KR", market="KR", timezone="Asia/Seoul")
        r = self.run_window(benchmark=False)
        self.assertEqual(r["local_time"], "2026-06-10T00:10:00+09:00")
        self.assertEqual((r["session"], r["base_day"]), ("pre", "2026-06-09"))

    def test_dst_transition_is_hour_aware(self):
        self.release.update(known="2026-03-08T06:40:00Z", date="2026-03-08")
        self.assertEqual(self.run_window()["local_time"], "2026-03-08T01:40:00-05:00")
        self.release.update(known="2026-03-08T07:40:00Z")
        self.assertEqual(self.run_window()["local_time"], "2026-03-08T03:40:00-04:00")


if __name__ == "__main__":
    unittest.main()
