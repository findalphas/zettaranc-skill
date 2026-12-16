"""纯离线回归。按交易所当地日检查跨年、短市、异常休市和补表。"""
from datetime import date
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_data
import market
import quotes
import scan
import schedule_review
import trading_calendar as cal
from test_market import sample


class CalendarTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {cal.ENV: ""})
        env.start()
        self.addCleanup(env.stop)
        network = patch("urllib.request.urlopen", side_effect=AssertionError("禁止联网"))
        network.start()
        self.addCleanup(network.stop)

    def test_coverage_and_legacy(self):
        info = cal.identity()
        self.assertEqual(info["years"], {"CN": [2025, 2026], "HK": [2025, 2026, 2027],
                                         "US": [2025, 2026, 2027, 2028], "KR": [2026]})
        self.assertRegex(info["sha256"], "^[a-f0-9]{64}$")
        info["years"]["US"].clear()
        self.assertTrue(cal.covered("US", 2027))
        self.assertEqual(quotes.SHORT["HK"], "0216 1224 1231")
        self.assertIn("1005", quotes.CLOSED["CN"])
        self.assertEqual(cal.session("CN", date(2027, 1, 4)), "unverified")

    def test_holidays_and_exceptional(self):
        for region, raw, expected in [
            ("CN", "2025-02-04", "2025-01-27"), ("CN", "2026-01-02", "2025-12-31"),
            ("HK", "2027-02-09", "2027-02-05"), ("US", "2025-01-09", "2025-01-08"),
            ("US", "2027-07-05", "2027-07-02"), ("US", "2028-01-01", "2027-12-31"),
        ]:
            day = date.fromisoformat(raw)
            self.assertEqual(str(quotes.cutoff(region, day, quotes.instant(raw+"T23:59:00Z"))), expected)
        self.assertEqual(cal.session("US", date(2025, 1, 9)), "exceptional")

    def test_short_and_dst(self):
        for region, raw, utc in [
            ("HK", "2027-02-05", "04:40"), ("US", "2025-07-03", "17:30"),
            ("US", "2027-11-26", "18:30"), ("US", "2028-07-03", "17:30"),
            ("US", "2027-03-12", "21:30"), ("US", "2027-03-15", "20:30"),
            ("US", "2027-11-05", "20:30"), ("US", "2027-11-08", "21:30"),
        ]:
            self.assertEqual(quotes.available(region, date.fromisoformat(raw)),
                             quotes.instant(f"{raw}T{utc}:00Z"))

    def test_week_at_year_boundary(self):
        end = date(2026, 12, 31)
        rows = sample("SPY", None, end)["bars"][-4:]
        self.assertEqual(quotes.weekly(rows, end, "US", set())[0][0], "2026-12-31")
        del rows[1]
        self.assertFalse(quotes.weekly(rows, end, "US", set()))

    def test_scanner_years(self):
        for year in (2025,2027,2028,2029):
            end=date(year,1,11)
            while not quotes.available("US",end):
                end -= quotes.DAY
            aux=dict.fromkeys("turnover breadth amv needle yellow white chip_low chip_high holders".split())
            rows=[dict(aux,date=d,o=o,h=h,l=l,c=c,v=v) for d,o,h,l,c,v,_ in sample("SPY",None,end)["bars"]]
            bars={k:[dict(r) for r in rows] for k in ("stock","market")}
            meta=dict(symbol="SPY.US",region="US",kind="ETF",basis="raw")
            report=scan.inspect_series(meta,bars,str(end))
            warning="".join(report["counter"])
            self.assertEqual("休市表" in warning,year in (2025,2029))
            if year==2025:
                self.assertIn("2024",warning)

    def test_shared_missing_date(self):
        end = date(2026, 1, 6)
        data = sample("SPY", None, end)["bars"]
        rows = [{"date": r[0]} for r in data]
        bars = dict(stock=rows, market=rows, sector=rows)
        self.assertIn("sector", scan._cut(bars, str(end), "US"))
        rows.remove({"date": "2025-12-31"})
        with self.assertRaisesRegex(ValueError, "共同缺失交易日 2025-12-31"):
            scan._cut(bars, str(end), "US")

    def test_market_audits_common_gap_and_stale_calendar(self):
        args = market.parser().parse_args(["DRAM.US", "--as-of", "2027-01-06", "--cache", str(self.root)])
        now = quotes.instant("2027-01-07T03:00:00Z")
        def download(*params):
            x = sample(*params)
            x["bars"] = [r for r in x["bars"] if r[0] != "2026-12-30"]
            return x
        with patch.object(market, "download", side_effect=download):
            audit, _, _ = market.inspect(args, now)
        self.assertEqual(audit["calendar"], cal.identity())
        self.assertTrue(audit["blocked"])
        self.assertEqual(audit["series"]["stock"]["missing"], ["2026-12-30"])
        args.as_of, args.strict = date(2029, 1, 2), True
        with self.assertRaisesRegex(ValueError, "缺少 2029"):
            market.inspect(args, quotes.instant("2029-01-03T03:00:00Z"))

    def test_scheduler_cross_year_and_unknown(self):
        job = dict(name="cn", market="CN", task="close", time="16:00")
        now = quotes.instant("2027-01-04T16:10:00+08:00")
        item = schedule_review.tick([job], now, execute_jobs=True)[0]
        self.assertEqual(item["status"], "calendar_unknown")
        self.assertIn("2027", item["warning"])
        us = dict(job, name="us", market="US", time="06:00")
        now = quotes.instant("2029-01-01T06:10:00+08:00")
        self.assertEqual(schedule_review.slot(us, now)["status"], "rest")
        now = quotes.instant("2027-01-01T06:10:00+08:00")
        self.assertEqual(schedule_review.slot(us, now)["as_of"], "2026-12-31")

    def test_manual_series_rejects_exceptional_closure(self):
        rows = [dict(date=day, late=False) for day in ("2025-01-08", "2025-01-09", "2025-01-10")]
        tables = dict(stock=rows, market=rows)
        meta = dict(region="US", source="csv", kind="EQUITY", basis="raw", observed_at="2025-01-10T22:00:00Z")
        with patch.object(daily_data, "load_series", return_value=(meta, tables)):
            with self.assertRaisesRegex(ValueError, "非交易日 2025-01-09"):
                daily_data.series(("manifest", self.root, {}), None, None, "2025-01-10", None, False, False)
            del rows[1]
            daily_data.series(("manifest", self.root, {}), None, None, "2025-01-10", None, False, False)

    def test_override_replaces_one_year(self):
        before = cal.identity()
        doc = json.loads(cal.DEFAULT.read_text("utf8"))
        table = doc["markets"]["US"]["2027"]
        table["exceptional"].append("2027-01-04")
        extra = dict(schema=1, version="2027.01.test", markets={"US": {"2027": table}})
        path = self.root / "local.json"
        path.write_text(json.dumps(extra), encoding="utf8")
        os.environ[cal.ENV] = str(path)
        after = cal.identity()
        self.assertNotEqual(before["sha256"], after["sha256"])
        self.assertNotIn(str(path), str(after))
        self.assertEqual(after["years"], before["years"])
        self.assertIsNone(quotes.available("US", date(2027, 1, 4)))
        self.assertIsNone(quotes.available("HK", date(2027, 2, 9)))

    def test_invalid_calendar_is_never_silently_ignored(self):
        data = json.loads(cal.DEFAULT.read_text("utf8"))
        table = data["markets"]["US"]["2027"]
        data["version"] = "2027.01.test"
        for idx, changes in enumerate([dict(short=["2027-01-01"]), dict(closed=[]), dict(sources=[]),
                                       dict(short=["2026-01-02"]), dict(short=["2027-01-02"])]):
            data["markets"]["US"]["2027"] = dict(table, **changes)
            path = self.root / f"bad-{idx}.json"
            path.write_text(json.dumps(data), encoding="utf8")
            os.environ[cal.ENV] = str(path)
            with self.assertRaisesRegex(ValueError, "交易日历"):
                cal.identity()


if __name__ == "__main__":
    unittest.main()
