"""离线模拟两个接口、修订、数据隔离与报告。"""
from datetime import date, datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import market as m
import quotes as q

NOW = q.instant("2026-12-12T10:00:00Z")
END = date(2026,12,11)


def sample(symbol,start,end):
    ticker,region,raw = q.identity(symbol)
    tz,cur,_ = q.MARKETS[region]
    days = [end-n*q.DAY for n in range(240,-1,-1) if q.available(region,end-n*q.DAY)]
    bars = [[str(d),20,22,18,19+i%3,200+i,18+i%3] for i,d in enumerate(days)]
    return dict(symbol=ticker,name="Sample ETF",currency=cur,timezone=tz,kind="ETF",
                bars=bars,skipped={},url="https://example.org/"+raw,response_sha256="0"*64,
                provider="Yahoo Finance",volume_unit="股或份",fetched_at="2026-12-11T22:00:00+00:00")


class MarketTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        network = patch("urllib.request.urlopen",side_effect=AssertionError("禁止联网"))
        network.start()
        self.addCleanup(network.stop)

    def args(self,*extra):
        return m.parser().parse_args(["DRAM.US","--cache",str(self.folder),"--as-of",str(END),*extra])

    def run_case(self,*extra,provider=sample):
        with patch.object(m,"download",side_effect=provider):
            return json.loads(m.execute(self.args("--format","json",*extra),NOW))

    def test_codes(self):
        self.assertEqual(q.identity("00700.HK")[0],"0700.HK")
        self.assertEqual(q.identity("601138.SH")[2],"601138.SS")
        self.assertEqual(q.identity("300750.sz")[1],"CN")
        self.assertEqual(q.identity("DRAM"),("DRAM.US","US","DRAM"))
        with self.assertRaises(ValueError): m.universe(self.args("--sector","0700.HK"))
        with self.assertRaises(ValueError): q.identity("../sample")

    def test_holidays(self):
        for r,d,expect in [("CN","2026-10-05","2026-09-30"),("HK","2026-02-19","2026-02-16"),
                           ("US","2026-07-05","2026-07-02")]:
            self.assertEqual(str(q.cutoff(r,date.fromisoformat(d),NOW)),expect)
        self.assertEqual(q.available("HK",date(2026,12,24)),q.instant("2026-12-24T04:40:00Z"))

    def test_dst_and_early_close(self):
        for d,hour in [("03-06",21),("03-09",20),("10-30",20),("11-02",21),("11-27",18)]:
            day = date.fromisoformat("2026-"+d)
            self.assertEqual(q.available("US",day),datetime(2026,day.month,day.day,hour,30,tzinfo=q.UTC))
        with self.assertRaises(ValueError): q.instant("2026-01-01T00:00:00")

    def test_visibility(self):
        self.assertEqual(q.cutoff("US",END,q.instant("2026-12-12T05:29:59+08:00")),END-q.DAY)
        self.assertEqual(q.cutoff("US",END,q.instant("2026-12-12T05:30:00+08:00")),END)

    def test_price_anchor(self):
        item = dict(bars=[["2026-12-09",10,12,9,10,100,5],["2026-12-10",10,12,8,10,200,8],
                          ["2026-12-11",20,25,18,20,300,20]])
        out = q.prices(item,END-q.DAY,"total")
        self.assertEqual(out[0],[out[0][0],6.25,7.5,5.625,6.25,100])
        self.assertEqual(out[-1][4],10)
        item["bars"][0][-1] = None
        self.assertEqual(q.prices(item,END,"split")[0][4],10)
        with self.assertRaises(ValueError): q.prices(item,END,"total")

    def test_week(self):
        rows = sample("DRAM",None,END)["bars"][-5:]
        week = q.weekly(rows,END,"US",set())
        self.assertEqual(week,[[str(END),20,22,18,rows[-1][4],sum(r[5] for r in rows)]])
        self.assertFalse(q.weekly(rows[:-1],END-q.DAY,"US",set()))
        self.assertFalse(q.weekly(rows,END,"US",{rows[2][0]}))

    def test_provider(self):
        meta = dict(symbol="DRAM",currency="USD",instrumentType="ETF",exchangeTimezoneName="America/New_York")
        quote = dict(open=[10,7,10],high=[11]*3,low=[9]*3,close=[10]*3,volume=[20,21,0])
        raw = dict(meta=meta,timestamp=[(NOW-n*q.DAY).timestamp() for n in (3,2,1)],
                   indicators=dict(quote=[quote]))
        with patch.object(q,"fetch",return_value=json.dumps({"chart":{"result":[raw]}}).encode()):
            item = q.download("DRAM.US",END-3*q.DAY,END)
            self.assertEqual((len(item["bars"]),len(item["skipped"])),(1,2))
        meta["currency"]="HKD"
        with self.assertRaises(ValueError): q.parse("DRAM",raw,END-5*q.DAY,END)

    def test_tencent(self):
        node = {"qt":{"sh510300":[1,"示例ETF","510300"]},"qfqday":[[str(END),"10","11","12","9","20"]]}
        with patch.object(q,"fetch",return_value=json.dumps({"data":{"sh510300":node}}).encode()):
            self.assertEqual(q.tencent("510300.SH",END,END)["bars"][0],[str(END),10,12,9,11,20,None])
        with self.assertRaises(ValueError): q.tencent("SPY",END,END)

    def test_offline(self):
        base = self.run_case("--out",str(self.folder/"report"))
        self.assertEqual(base,self.run_case("--offline",provider=AssertionError()))
        self.assertEqual(base["research"]["date"],str(END))
        for f in ["report.md","audit.json","weekly.csv","stock.csv","market.csv"]:
            self.assertTrue((self.folder/"report"/f).is_file())
        replay = self.run_case("--offline","--profile","volume","--replay","3",
                               "--out",str(self.folder/"replay"))
        saved = json.loads((self.folder/"replay/replay.json").read_text("utf8"))
        self.assertEqual(saved,replay["research"]["review"])
        self.assertEqual((saved["profile"],len(saved["replay"])),("volume",3))
        with self.assertRaises(ValueError): self.run_case("--out",str(self.folder/"report"))
        with self.assertRaises(ValueError): self.run_case("--offline","--sector","SOXX.US")

    def test_strict(self):
        self.run_case()
        self.assertTrue(self.run_case("--strict")["audit"]["strict"])
        at = ("--at","2026-12-11T21:45:00Z")
        with self.assertRaises(ValueError): self.run_case("--strict",*at)
        self.assertIn("截点后采集",str(self.run_case("--offline",*at)["audit"]["warnings"]))

    def test_revisions_and_integrity(self):
        a = self.run_case()
        def revised(*args):
            x = sample(*args)
            x["bars"][-2][4] += .2
            return x
        b = self.run_case(provider=revised)
        self.assertTrue(b["audit"]["series"]["stock"]["changes"]["changed"])
        path = next(self.folder.rglob(a["audit"]["snapshot"]))
        self.assertEqual(self.run_case("--snapshot",str(path)),a)
        path.write_bytes(b"{}")
        with self.assertRaises(ValueError): self.run_case("--snapshot",str(path))

    def test_halt_and_stale(self):
        def halt(*args):
            x = sample(*args)
            if args[0]=="DRAM.US": x["bars"].pop()
            return x
        x = self.run_case("--suspended",str(END),provider=halt)
        self.assertIsNone(x["research"])
        self.assertTrue(x["audit"]["blocked"])
        self.assertEqual(x["audit"]["suspended_by_user"],[str(END)])
        with self.assertRaises(ValueError): self.run_case("--suspended",str(END))
        args = self.args("--offline","--as-of","2026-12-15","--format","json")
        stale = json.loads(m.execute(args,q.instant("2026-12-15T23:00:00Z")))
        self.assertIsNone(stale["research"])
        self.assertEqual(stale["audit"]["expected"],"2026-12-15")

    def test_too_short(self):
        def short(*args):
            x = sample(*args)
            x["bars"] = x["bars"][-90:]
            return x
        self.assertIsNone(self.run_case(provider=short)["research"])
        self.assertIsNone(self.run_case("--fetch-only")["research"])

    def test_cost_and_turnover(self):
        with self.assertRaises(ValueError): self.run_case("--cost","23")
        p = self.folder/"input.csv"
        p.write_bytes(b"date,turnover,observed_at\n2026-12-11,2.5,2026-12-12T22:00:00Z\n")
        result = self.run_case("--cost","23","--matched-basis","--turnover",str(p))
        self.assertIn("缺换手率",str(result["audit"]["warnings"]))
        p.write_bytes(p.read_bytes().replace(b"12-12",b"12-11"))
        result = self.run_case("--offline","--turnover",str(p))
        self.assertNotIn("缺换手率",str(result["audit"]["warnings"]))


if __name__ == "__main__":
    unittest.main()
