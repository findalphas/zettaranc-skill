"""韩国年度表、截点与工作台实测。仅用模拟行情，不读个人配置。"""
from datetime import date
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import casebook
import market
import quotes
import schedule_review
import trading_calendar as calendar

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.desk import pools, preferences


class KoreaTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for ctx in (patch.dict(os.environ, {calendar.ENV: ""}),
                    patch("urllib.request.urlopen", side_effect=AssertionError("不应联网"))):
            ctx.start()
            self.addCleanup(ctx.stop)
        self.day = "2026-11-19"

    def pool(self):
        return pools.handle("pool.save", dict(demo=False, name="模拟韩国", basis="split",
                                               text="000660.KS,123456.KQ"), self.root)["pool"]

    def csv(self, symbol, rows=100):
        end = date.fromisoformat(self.day)
        days = [end-n*quotes.DAY for n in range(220, -1, -1) if quotes.available("KR", end-n*quotes.DAY)]
        lines = ["date,open,high,low,close,volume"]
        lines.extend(f"{d},20,23,17,{19+i%3},{500+i}" for i,d in enumerate(days[-rows:]))
        return dict(symbol=symbol, text="\n".join(lines)+"\n")

    def test_market_identity(self):
        for code in ("000660.KS", "001234.KQ"):
            self.assertEqual(quotes.identity(code.lower()), (code,"KR",code))
        self.assertEqual(quotes.MARKETS["KR"][:2], ("Asia/Seoul","KRW"))
        self.assertEqual(quotes.localday("KR", quotes.instant("2026-06-03T15:00:00Z")), date(2026,6,4))
        for code in ("660.KS", "12345.KQ", "123456", "000660.KR", "KR.KS", "12345A.KQ"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                quotes.identity(code)

    def test_year_and_special_sessions(self):
        self.assertEqual(calendar.identity()["years"]["KR"], [2026])
        days = [date(2026,1,1)+i*quotes.DAY for i in range(365)]
        self.assertEqual(sum(calendar.session("KR",d)=="closed" for d in days), 17)
        for day in ("2026-06-03","2026-07-17","2026-12-31"):
            self.assertIsNone(quotes.available("KR", date.fromisoformat(day)))
        for day,kind,stamp in (("2026-01-02","late_open","15:00"),
                               ("2026-11-18","regular","15:00"),
                               (self.day,"late_close","16:00")):
            self.assertEqual(preferences.calendar("KR", day),
                             dict(day=day,session=kind,ready=day+" "+stamp))
        target = date.fromisoformat(self.day)
        self.assertEqual(quotes.cutoff("KR",target,quotes.instant(self.day+"T07:59:59Z")), target-quotes.DAY)
        self.assertEqual(quotes.cutoff("KR",target,quotes.instant(self.day+"T08:00:00Z")), target)

    def test_missing_year_not_weekday_estimate(self):
        for day in ("2027-01-04","2027-01-02"):
            self.assertEqual(preferences.calendar("KR", day),dict(day=day,session="unverified",ready=None))
            with self.assertRaisesRegex(calendar.MissingCalendar, "2027"):
                quotes.available("KR",date.fromisoformat(day))
        with self.assertRaisesRegex(calendar.MissingCalendar,"2025"):
            quotes.cutoff("KR",date(2026,1,1),quotes.instant("2026-01-02T00:00:00Z"))

    def test_override_rejects_ambiguous_hours(self):
        table = json.loads(calendar.DEFAULT.read_bytes())["markets"]["KR"]["2026"]
        for i, edits in enumerate((dict(short=["2026-01-05"]), dict(late_close=["2026-07-17"]),
                                   dict(late_open=[self.day]))):
            path = self.root/f"{i}.json"
            path.write_text(json.dumps(dict(schema=1, version="1.2", markets={"KR":{"2026":dict(table,**edits)}})), "utf8")
            with self.assertRaises(ValueError):
                calendar._read(path)

    def test_slot_close_and_missing_year(self):
        job = dict(task="close", market="KR", time="15:00", name="study")
        for clock, expected in (("2026-11-19T15:00","early"),("2026-11-19T16:00","due"),
                                ("2026-06-03T15:00","rest"),("2027-01-04T15:00","calendar_unknown")):
            item = schedule_review.slot(job,quotes.instant(clock+":00+08:00"))
            self.assertEqual(item["status"],expected)

    def test_no_network_or_implicit_benchmark(self):
        for row in ("000660.KS", "000660.KS,SPY.US", "000660.KS,000660.KS"):
            with self.assertRaises(ValueError):
                pools.handle("pool.preview", dict(name="示例",text=row), self.root)
        with self.assertRaisesRegex(ValueError,"CSV"):
            quotes.download("000660.KS", None, None)
        args = market.parser().parse_args(["000660.KS","--as-of",self.day,"--benchmark","123456.KQ"])
        with self.assertRaisesRegex(ValueError,"CSV"):
            market.inspect(args,quotes.instant(self.day+"T16:00:00Z"))
        pool = self.pool()
        for mode in ("live", "cache"):
            with self.assertRaisesRegex(ValueError, "CSV"):
                pools.generate(self.root,pool["id"],self.day,self.root/"local"/"reports",mode)
            with self.assertRaisesRegex(ValueError,"CSV"):
                preferences.Preferences(self.root).task(dict(pool=pool["id"],mode=mode),None)

    def test_csv_to_report_and_currency(self):
        pool = self.pool()
        files = [self.csv("000660.KS"), self.csv("123456.KQ")]
        pools.handle("pool.bars",dict(demo=False,id=pool["id"],revision=pool["revision"],series=files),self.root)
        entry = pools.manifest(self.root,"000660.KS")
        self.assertEqual(entry["currency"],"KRW")
        with self.assertRaisesRegex(ValueError, "币种"):
            casebook.load_series(dict(entry,currency="USD"),self.root)
        with self.assertRaisesRegex(ValueError,"采集早于"):
            casebook.load_series(dict(entry,observed_at=self.day+"T07:59:59Z"),self.root)
        report = pools.generate(self.root,pool["id"],self.day,self.root/"local"/"reports","csv")
        self.assertFalse(report["live"])
        self.assertFalse(report["partial"])
        self.assertEqual(report["rows"][0]["region"], "KR")

    def test_nontrading_or_unverified_price_rejected(self):
        symbol = "000660.KS"
        for first in ("2025-12-31","2026-01-01"):
            text = self.csv(symbol)["text"].replace("volume\n",f"volume\n{first},20,23,17,21,1000\n")
            with self.assertRaisesRegex(ValueError, "休市表|非交易日"):
                pools._validate_csv(symbol,text.encode(),self.root/"bars.csv",91,
                                    quotes.instant(self.day+"T08:00:00Z"))


if __name__=="__main__":
    unittest.main()
