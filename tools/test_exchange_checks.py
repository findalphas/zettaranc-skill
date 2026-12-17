"""Offline checks for the three-market evidence supplement."""
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_checks as x


class Costs(unittest.TestCase):
    def test_hk(self):
        for day,total in [("2025-06-27","110.50"),("2025-06-30","112.70")]:
            for sell in (False,True):
                self.assertEqual(x.levies("HK",day,D(100000),sell),D(total))
                self.assertEqual(x.levies("HK",day,D(100000),sell,True),D(total)-100)
                self.assertEqual(x.levies("HK",day,D(100001),sell),D(total)+1)

    def test_kr(self):
        for day,levy in [("2025-12-26",15000),("2025-12-29",20000)]:
            amount=D(10000000)
            self.assertEqual(x.levies("KR",day,amount,True),levy)
            self.assertEqual(x.levies("KR",day,amount,False),0)
            self.assertEqual(x.levies("KR",day,amount,True,True),0)
        with self.assertRaises(ValueError):
            x.levies("XX",day,amount,True)

    def test_dividend_timing_and_split(self):
        a,b,c="2025-01-03","2025-01-06","2025-01-07"
        e=dict(prices={a:dict(o=100),b:dict(o=102)},dividends={a:8,b:3,c:16},splits={b:10})
        self.assertEqual(x.net("JP",e,a,b,bps=0),(2,5))
        self.assertLess(x.net("JP",e,a,b,bps=15)[1],x.net("JP",e,a,b)[1])
        self.assertEqual(x.factor(e,a),10)
        self.assertEqual(x.factor(e,b),1)

    def test_risk(self):
        self.assertEqual(x.jp_band(99),30)
        self.assertEqual(x.jp_band(100),50)
        self.assertEqual(x.jp_band(1000),300)
        e=dict(prices={"a":{"c":1000},"b":{"o":1300,"h":1300,"l":1280}},splits={})
        for m in ("JP","KR"):
            self.assertTrue(x.risk(m,e,"b","a",True))
            self.assertFalse(x.risk(m,e,"b","a",False))
        self.assertFalse(x.risk("HK",e,"b","a",True))
        e["prices"]["b"]["l"]=1300
        self.assertTrue(x.risk("HK",e,"b","a",True))
        self.assertTrue(x.risk("HK",e,"c","a",False))

    def test_split_month(self):
        a,b="2025-01-30","2025-01-31"
        e=dict(prices={a:dict(o=100,c=101),b:dict(o=102,c=103)},splits={b:2})
        parts=[dict(first=a,last=a,open=200,close=202,page=1,days=1),
               dict(first=b,last=b,open=102,close=103,page=1,days=1)]
        data={"202501":({"A":parts,"B":[],"C":parts},None)}
        checked,approved=x.check_months(data,{"A":e})
        self.assertEqual(approved,{("A","202501")})
        self.assertEqual((checked["no_series"],checked["untraded"]),(1,1))
        parts[0]["close"]=101
        checked,approved=x.check_months(data,{"A":e})
        self.assertFalse(approved)
        self.assertEqual(checked["discrepancies"],[("A","202501",1)])

    def test_missing_actions_not_imputed(self):
        event=dict(outcome="priced",symbol="A",start="a",end="b")
        p=x.period("JP",[event],"B",{"A":{},"B":{}},{},{},set())
        self.assertEqual(p["unpaired"],{"A":1})
        self.assertIsNone(p["excess"])
        self.assertIsNone(p["after_screen"])


class Release(unittest.TestCase):
    def test_release(self):
        markets=x.published()["markets"]
        self.assertEqual(set(markets),{"HK","JP","KR"})
        links=dict(x.monthly_links())
        self.assertEqual(len(links),21)
        totals=[0]*4
        for m,block in markets.items():
            self.assertTrue(block["same_baseline"])
            self.assertEqual(block["members"],60)
            self.assertEqual(block["coverage"]["rows"],block["coverage"]["frozen_match"])
            self.assertEqual(sum(name.endswith(".ev") for name in block["receipts"]),block["event_feeds"])
            for name,item in block["receipts"].items():
                self.assertRegex(item["sha256"],r"^[a-f0-9]{64}$")
                self.assertTrue(item["url"].startswith("https://"))
                if name.startswith("jpx"):
                    self.assertEqual(item["url"],links[name[3:]])
            for row in block["exits"].values():
                self.assertEqual(row["after"],0)
            for period,p in block["periods"].items():
                for i,key in enumerate(("signals","priced","paired","screen_count")):
                    totals[i]+=p[key]
                self.assertEqual(p["priced"],p["paired"]+sum(p["unpaired"].values()))
                self.assertLessEqual(p["screen_count"],p["paired"])
                self.assertLess(p["stress_net"],p["dividend_net"])
                self.assertEqual(p["expanded_count"]-p["priced"],4 if (m,period)==("JP","early") else 0)
        self.assertEqual(totals,[410,332,322,308])
        jp=markets["JP"]
        self.assertEqual(jp["monthly"]["matched"],1132)
        self.assertEqual(jp["periods"]["late"]["benchmark_splits"],7)
        self.assertEqual(jp["periods"]["early"]["expanded_count"],88)
        self.assertEqual(jp["periods"]["early"]["expanded_price_excess"],-1.383795)


if __name__=="__main__":
    unittest.main()
