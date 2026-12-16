"""用小型离线台账核验监测计划、跨批次留存约束及质量中心可见截面。"""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import monitor_data as md
import quality


CN, US = "000001.SZ", "SAMPLE.US"
DAY, LATER = "2026-06-01", "2026-06-05"
AT = "2026-06-12T18:00:00+08:00"


def dataset(*rows):
    return dict(schema=1, records=list(rows))


def plan(**changes):
    rules = {"ONE": dict(signal="B1", version="V1", definition="模拟规则一"),
             "TWO": dict(signal="B1", version="V2", definition="模拟规则二")}
    row = dict(kind="monitor", id="WATCH", date="2026-05-31", known="2026-05-31T09:00Z",
               source="模拟计划", start=DAY, split="2026-06-04", end=LATER,
               universe=[CN, US], benchmarks={"CN": "510300.SH", "US": "SPY.US"},
               schedule={"CN": [DAY, LATER], "US": [DAY, LATER]}, rules=rules,
               environments=["上行", "平稳"], basis="模拟复权价与收盘分类",
               cost_bps=25, min_count=3, min_coverage=.8, decay=.025)
    return dict(row, **changes)


def signal(**changes):
    row = dict(kind="observation", id="WATCH", date=DAY, known=DAY + "T07:30Z", source="模拟观察",
               symbol=CN, rule="ONE", environment="上行", triggered=False, reason="缺触发条件")
    return dict(row, **changes)


def bar(**changes):
    row = dict(kind="trackbar", id="WATCH", date="2026-06-02", known="2026-06-02T07:30Z",
               source="模拟价格", symbol=CN, open=10, high=13, low=9, close=12)
    return dict(row, **changes)


class MonitorDataTests(unittest.TestCase):
    def invalid(self, *rows):
        with self.assertRaises(ValueError):
            quality.checked(dataset(*rows))

    def test_cross_market_same_session_multiple_rules(self):
        data = dataset(signal(), signal(rule="TWO", triggered=True, reason="满足第二版"),
                       signal(symbol=US, known="2026-06-02T04:30+08:00"),
                       bar(), bar(symbol="510300.SH"), bar(symbol=US, known="2026-06-02T20:30Z"),
                       bar(symbol="SPY.US", known="2026-06-02T20:30Z"), plan())
        report = quality.inspect_dataset(data, LATER, AT)
        self.assertEqual(report["monitor"], "WATCH")
        self.assertEqual(report["counts"], dict(monitor=1, observation=3, trackbar=4))
        self.assertEqual(len(report["records"]), 8)
        self.assertFalse(report["issues"])
        data["records"].reverse()
        self.assertEqual(quality.inspect_dataset(data, LATER, AT, "WATCH"), report)

    def test_selection_and_diagnostics_are_panel_local(self):
        stock = dict(kind="identity", symbol=CN, id="EQUITY", asset="stock", aliases=[],
                     market="CN", name="模拟股票", currency="CNY", state="listed",
                     date=DAY, known=DAY + "T07:30Z", source="模拟标的")
        data = dataset(plan(), signal(), bar(), plan(id="OTHER"), stock)
        default = quality.inspect_dataset(data, LATER, AT)
        self.assertEqual(default["identity"]["id"], "EQUITY")
        self.assertEqual(default["monitors"], ["OTHER", "WATCH"])
        self.assertFalse(default["monitor"])
        main = quality.inspect_dataset(data, LATER, AT, "WATCH")
        self.assertEqual({r["id"] for r in main["history"]}, {"WATCH"})
        self.assertFalse(main["issues"])
        empty = quality.inspect_dataset(data, LATER, AT, "OTHER")
        self.assertEqual(len(empty["records"]), 1)
        self.assertIn("缺信号", "".join(empty["issues"]))
        self.assertIn("日线", "".join(empty["issues"]))
        self.invalid(plan(), dict(stock, id="WATCH"))

    def test_freeze_before_earliest_market_midnight(self):
        quality.checked(dataset(plan(known="2026-05-31T15:59:59Z")))
        self.invalid(plan(known="2026-05-31T16:00:00Z"))
        self.invalid(plan(known="2026-05-30T16:00:00Z"))
        self.invalid(plan(known="2026-05-31T09:00"))
        self.invalid(plan(collected="2026-05-31T08:59:59Z"))

    def test_dates_must_cover_both_segments_and_known_sessions(self):
        for changes in ({"split": DAY}, {"split": "2026-06-06"}, {"start": "2026-05-31"},
                        {"end": "2026-06-04"}, {"split": "2026-02-29"}):
            self.invalid(plan(**changes))
        for dates in ([LATER, DAY], [DAY, DAY, LATER], [DAY], [DAY, "2026-06-02"],
                      ["2026-05-29", LATER], [DAY, LATER, "2026-06-06"]):
            self.invalid(plan(schedule={"CN": dates, "US": [DAY, LATER]}))
        with patch("trading_calendar.covered", return_value=False):
            self.invalid(plan())

    def test_universe_and_benchmark_membership(self):
        for symbols in ([], [CN, CN, US], [CN, "SAMPLE"], [CN, "sample.us"], [CN, "SPY.US"], [US]):
            self.invalid(plan(universe=symbols))
        for bench in ({"CN": "510300.SH"}, {"CN": "SPY.US", "US": "SPY.US"},
                      {"CN": CN, "US": "SPY.US"}, {"CN": "510300.SS", "US": "SPY.US"}):
            self.invalid(plan(benchmarks=bench))
        self.invalid(plan(schedule={"CN": [DAY, LATER]}))

    def test_capacity_counts_every_symbol_rule_and_sampling_date(self):
        pool = [f"{i:06d}.SZ" for i in range(100)]
        args = dict(universe=pool, benchmarks={"CN": "510300.SH"}, schedule={"CN": [DAY, LATER]})
        quality.checked(dataset(plan(**args)))
        self.invalid(plan(**dict(args, schedule={"CN": [DAY, "2026-06-02", LATER]})))
        self.invalid(plan(**dict(args, universe=pool + ["900001.SZ"])))

    def test_rule_version_and_environment_identity(self):
        item = plan()["rules"]["ONE"]
        for bad in (dict(item, signal="B9"), dict(item, definition=" "),
                    dict(item, version="v1"), dict(item, version="Ｖ１"), dict(item, tag="新")):
            self.invalid(plan(rules={"ONE": item, "TWO": bad}))
        for environments in ([], ["未知"], ["A", "ａ"], ["平稳", "平稳"], [" 前段"]):
            self.invalid(plan(environments=environments))
        self.invalid(plan(basis=""))
        self.invalid(plan(rules={}))

    def test_numeric_bounds_and_types(self):
        quality.checked(dataset(plan(cost_bps=0, min_count=400, min_coverage=1, decay=1)))
        quality.checked(dataset(plan(cost_bps=1000)))
        for name, bad in {"cost_bps": (True, 0.5, -1, 1001), "min_count": (False, 2, 401, 3.0),
                          "decay": (True, 0, 1.01), "min_coverage": (False, "0.75", 0, 2)}.items():
            for value in bad:
                with self.subTest(field=name, value=value):
                    self.invalid(plan(**{name: value}))

    def test_observation_release_clock_and_environment(self):
        for stamp in (DAY + "T07:29:59Z", DAY + "T16:00:00Z"):
            self.invalid(plan(), signal(known=stamp))
        for stamp in (DAY + "T20:29:59Z", "2026-06-02T04:00:00Z"):
            self.invalid(plan(), signal(symbol=US, known=stamp))
        quality.checked(dataset(plan(), signal(symbol=US, known="2026-06-02T03:59:59Z")))
        for changes in ({"environment": "未定义"}, {"rule": "THREE"}, {"symbol": "510300.SH"},
                        {"date": "2026-06-02", "known": "2026-06-02T08:00Z"}, {"triggered": 1},
                        {"reason": ""}, {"id": "OTHER"}, {"extra": "错误字段"}):
            self.invalid(plan(), signal(**changes))
        missing = signal()
        del missing["reason"]
        self.invalid(plan(), missing)

    def test_prices_and_market_calendar(self):
        for changes in ({"open": True}, {"high": 11}, {"low": 12}, {"close": 0},
                        {"high": 1e13}, {"low": 1e-13}, {"symbol": "DUMMY.US", "known": AT},
                        {"date": "2026-05-29"}, {"date": "2026-06-06", "known": AT},
                        {"known": "2026-06-02T07:29:59Z"}):
            self.invalid(plan(), bar(**changes))
        quality.checked(dataset(plan(), bar(date="2026-06-09", known=AT)))

    def test_no_orphans_or_revisions_of_plan_and_signal(self):
        self.invalid(signal())
        self.invalid(bar())
        self.invalid(plan(), plan(known="2026-05-31T10:00Z"))
        self.invalid(plan(), signal(), signal(known=DAY + "T08:00Z", triggered=True))
        self.invalid(plan(), signal(), signal(known=DAY + "T08:00Z", environment="平稳"))
        self.invalid(plan(), bar(), bar(known="2026-06-02T15:30+08:00", close=11))

    def test_price_revisions_and_strict_collection_cutoffs(self):
        old = bar(collected="2026-06-02T09:00Z")
        new = bar(known="2026-06-03T11:00Z", close=11, collected="2026-06-04T11:00Z")
        data = dataset(new, plan(collected="2026-05-31T09:01Z"), old)

        def chosen(at, strict=False):
            view = quality.inspect_dataset(data, LATER, at, "WATCH", strict)
            return view["records"][-1], len(view["history"])

        self.assertEqual(chosen("2026-06-03T10:59:59Z")[0]["close"], 12)
        self.assertEqual(chosen("2026-06-03T11:00Z", True)[0]["close"], 12)
        after, total = chosen("2026-06-04T11:00Z", True)
        self.assertEqual((after["close"], after["previous_known"], after["version"], total),
                         (11, old["known"], 2, 3))
        self.assertEqual(after["sha256"], quality.digest(new))
        self.assertEqual(chosen("2026-06-03T11:00Z")[0], after)


class MonitorImportTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    def submit(self, data):
        args = dict(demo=False, dataset_text=quality.encoded(data).decode("utf-8"))
        token = quality.handle("quality.preview", args, self.root)["token"]
        result = quality.handle("quality.save", dict(args, token=token, confirmed=True), self.root)
        return result["revision"]

    def test_only_append_and_preserve_history(self):
        old = self.submit(dataset(plan(), signal(), bar()))
        revised = bar(known="2026-06-08T09:00Z", close=10)
        new = self.submit(dataset(revised, bar(), plan(), signal()))
        self.assertNotEqual(old, new)
        args = dict(day=LATER, at=AT, q="WATCH")
        now = quality.view(self.root, args)
        self.assertEqual(now["records"][-1]["close"], 10)
        self.assertEqual(len(now["history"]), 4)
        before = quality.view(self.root, dict(args, revision=old))
        self.assertEqual(before["records"][-1]["close"], 12)
        self.assertEqual(self.submit(dataset(plan(), signal(), bar(), revised)), new)
        self.assertEqual(len(quality.load(self.root)[2]), 2)

    def test_cross_batch_rewrites_blocked_even_with_fresh_token(self):
        head = self.submit(dataset(plan(), signal(), bar()))
        for data in (dataset(plan(cost_bps=30), signal(), bar()),
                     dataset(plan(), signal(triggered=True), bar()),
                     dataset(plan(), signal(), bar(close=11)),
                     dataset(plan(), signal()), dataset(plan(), bar())):
            with self.assertRaisesRegex(ValueError, "只能追加"):
                quality.preview(self.root, data)
            with self.assertRaisesRegex(ValueError, "只能追加"):
                quality.save(self.root, data, quality.digest([head, data]))
            self.assertEqual(quality.current(self.root), head)

    def test_omitting_plan_in_middle_batch_does_not_erase_guard(self):
        original = dataset(plan(), signal(), bar())
        original_head = self.submit(original)
        other = dataset(plan(id="OTHER", cost_bps=10))
        preview = quality.preview(self.root, other)
        self.assertEqual(preview["removed"], 3)
        other_head = self.submit(other)
        self.assertNotEqual(original_head, other_head)
        for changed in (dataset(plan(), signal()), dataset(plan(cost_bps=0), signal(), bar()),
                        dataset(plan(), signal(environment="平稳"), bar())):
            with self.assertRaisesRegex(ValueError, "只能追加"):
                quality.preview(self.root, changed)
        restored_head = self.submit(original)
        self.assertNotEqual(restored_head, original_head)
        self.assertEqual(quality.load(self.root, other_head)[1], other)

    def test_first_save_receipt_and_historical_cutoff(self):
        with patch.object(quality, "datetime") as clock:
            clock.now.return_value = datetime(2026, 5, 31, 10, tzinfo=timezone.utc)
            first = self.submit(dataset(plan()))
            clock.now.return_value = datetime(2026, 6, 1, 8, tzinfo=timezone.utc)
            second = self.submit(dataset(plan(), signal()))
            clock.now.return_value = datetime(2026, 6, 2, 9, tzinfo=timezone.utc)
            third = self.submit(dataset(plan(), signal(), bar()))
        receipts = md.receipts(self.root, third, {"WATCH"})["WATCH"]
        self.assertEqual(receipts[quality.digest(plan())], "2026-05-31T10:00:00+00:00")
        self.assertEqual(receipts[quality.digest(signal())], "2026-06-01T08:00:00+00:00")
        self.assertEqual(receipts[quality.digest(bar())], "2026-06-02T09:00:00+00:00")
        self.assertEqual(len(md.receipts(self.root, first, {"WATCH"})["WATCH"]), 1)
        self.assertEqual(len(md.receipts(self.root, second, {"WATCH"})["WATCH"]), 2)
        self.assertNotIn("WATCH", md.receipts(self.root, third, {"OTHER"}))

    def test_stale_preview_and_broken_history_fail_closed(self):
        data = dataset(plan(), signal())
        token = quality.preview(self.root, data)["token"]
        first = self.submit(dataset(plan()))
        with self.assertRaisesRegex(ValueError, "重新预览"):
            quality.save(self.root, data, token)
        head = self.submit(data)
        path = self.root / "local" / "quality" / (first + ".json")
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "指纹"):
            quality.preview(self.root, dataset(plan(), signal(), bar()))
        self.assertEqual(quality.current(self.root), head)

    def test_synthetic_cycle_stops_before_writing(self):
        item = dict(parent="current", dataset=dataset(plan()), imported=AT)
        with patch.object(quality, "_revision", return_value=item):
            with self.assertRaisesRegex(ValueError, "成环"):
                md.receipts(self.root, "current", {"WATCH"})
        self.assertFalse(list(self.root.iterdir()))


if __name__ == "__main__":
    unittest.main()
