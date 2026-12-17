"""存储专题。只用归档摘要与临时目录，禁止外网。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import memory_research as m
import memory_feeds as feed

DAY="2026-12-16"
RETRIEVED="2026-12-16T10:00:00+00:00"


def run(q="DRAM",day=DAY,**kw):
    return m.report(m.ROOT,q,day,demo=True,**kw)


class Research(unittest.TestCase):
    def test_sector_not_fund(self):
        self.assertEqual(run()["symbol"],"DRAM")
        self.assertEqual(run("DRAM.US")["symbol"],"DRAM.US")
        self.assertEqual(m.summary(m.ROOT,"UNLISTED",DAY)["status"],"未覆盖")
        with self.assertRaises(ValueError):
            run("HBM",product="DRAM")

    def test_fund_issuer_reconciliation(self):
        r=run("DRAM.US",stress={"MU.US":-20})
        self.assertEqual(len(r["fund"]),13)
        self.assertIsNone(r["scenario"])
        with self.assertRaises(ValueError):
            run("DRAM.US",inputs={"price":-20})
        self.assertEqual([s["period"] for s in r["fund"]],sorted(x["period"] for x in r["fund"]))
        x=r["fund"][-1]
        self.assertEqual(x["selected"],77.01)
        self.assertEqual(x["components"]["MU.US"]["combined"],28.86)
        self.assertAlmostEqual(x["contribution"],-5.772)
        self.assertEqual(x["mapped"],99.87)
        self.assertEqual(x["period"],DAY)
        self.assertIn("12152026",r["sources"][x["cite"]-1]["url"])
        self.assertTrue(all(abs(v["direct"]+v["swap"]-v["combined"])<1e-8 for v in x["components"].values()))

    def test_strict_absence(self):
        r=run("DRAM.US",strict=True)
        self.assertFalse(r["sources"])
        self.assertFalse(r["fund"])
        self.assertEqual(r["status"],"对象证据不足")
        self.assertFalse(run("DRAM","2014-12-01")["history"])

    def test_press_date_visibility(self):
        a=run("MU.US","2026-10-09")
        b=run("MU.US","2026-10-10")
        self.assertEqual(a["company"]["MU.US"]["detail"][-1]["period"],"2026-05-28")
        self.assertEqual(b["company"]["MU.US"]["detail"][-1]["period"],"2026-09-03")
        self.assertTrue(all(x["period"]<=a["day"] and (not x["published"] or x["published"]<a["day"]) for x in a["sources"]))
        self.assertFalse(m.visible({"published":None,"collected":RETRIEVED},"2027-01-01",True))

    def test_matched_product(self):
        r=run()
        self.assertEqual(r["cycle"]["comparison"],"2026-11 现货与合约分化")
        self.assertEqual(r["cycle"]["lead"][0]["pairs"],22)
        self.assertLess(r["cycle"]["spot"]["change"],0)
        self.assertGreater(r["cycle"]["contract"]["change"],0)
        self.assertFalse(run("NAND")["cycle"]["lead"])
        self.assertFalse(run("HBM")["prices"])
        self.assertEqual(len(run("HBM")["hbm"]),3)
        self.assertFalse(run("HBM","2026-03-05")["hbm"])

    def test_annual_minus_nine_months(self):
        mu=run("MU.US")["company"]["MU.US"]
        self.assertEqual(len(mu["rows"]),24)
        self.assertEqual(mu["rows"][-1]["capex"],11110)
        self.assertEqual(mu["rows"][-1]["sales"],54229)
        self.assertEqual(mu["rows"][-1]["inventory"],10372)
        for r in mu["detail"]:
            item=next(v for v in mu["rows"] if v["period"]==r["period"])
            self.assertEqual(r["DRAM"]+r["NAND"]+r["other"],item["sales"])
        self.assertEqual(run("005930.KS")["company"]["005930.KS"]["detail"][-1]["memory"],140700)

    def test_company_evidence_and_fund_separate(self):
        a=run("海力士","2026-06-11")
        b=run("美光","2026-06-11")
        self.assertNotEqual(a["facts"][0],b["facts"][0])
        self.assertEqual(a["company"]["000660.KS"]["detail"][-1]["period"],"2026-03-31")
        self.assertEqual(a["fund"][-1]["period"],"2026-06-10")

    def test_history_seller_estimate_excluded(self):
        r=run()
        self.assertEqual(sum(x["measured"] for x in r["history"]),24)
        self.assertEqual(len(r["history"]),27)
        e=r["elasticity"]
        self.assertEqual((e["count"],e["both_down"],e["offset"]),(13,5,4))
        self.assertTrue(all(x["period"]<"2021-01-01" for x in e["rows"]))
        self.assertIsNone(m.elasticity([("x",0,0)])["median"])

    def test_custom_censoring(self):
        raw=m.TEMPLATE+"2025-11-30,2025-12-01,x,USD,12,10,200,80,220,94\n2025-12-31,2026-01-02,x,USD,10,8,250,70,280,93\n"
        self.assertEqual(len(m.custom_rows(raw,"2026-01-02",False)),1)
        r=m.report(m.ROOT,"HBM","2026-01-03",custom=raw)
        self.assertEqual(r["user_elasticity"]["offset"],1)
        self.assertEqual(r["cycle"]["phase"],"降价去库")
        self.assertEqual(r["cycle"]["lead"][0]["declines"],1)
        with self.assertRaises(ValueError):
            m.custom_rows(raw,"2026-01-03",True)
        with self.assertRaises(ValueError):
            run(custom=raw)

    def test_custom_rejects_mixed_and_nonfinite(self):
        row="2025-11-30,2025-12-01,x,USD,12,10,200,80,220,94\n"
        for raw in (row+row,row.replace("94","101"),row.replace("220","nan"),row.replace(",12,",",0,"),
                    row+row.replace("11-30","12-01").replace("USD","CNY"),row.replace("2025-12-01","2025-10-01")):
            with self.assertRaises(ValueError):
                m.custom_rows(m.TEMPLATE+raw,DAY,False)
        v=m.custom_rows(m.TEMPLATE+row+row.replace("2025-11","2025-09").replace("2025-09","2026-01").replace("2025-12","2026-02"),DAY,False)
        self.assertIsNone(v[-1]["changes"]["bits"])

    def test_lead_matches_calendar_without_fill(self):
        v=m.lead_test({"2026-01":-4,"2026-02":2},{"2026-03":-8})
        self.assertEqual([x["pairs"] for x in v],[0,1,1,0])
        self.assertEqual(v[2]["follow"],1)
        self.assertIsNone(v[1]["decline_mean"])

    def test_revenue_break_even_scenarios(self):
        for down,needed in [(-20,25),(-50,100),(-80,400)]:
            r=m.scenario(dict(price=down,density=needed))
            self.assertAlmostEqual(r["required_bits"],needed)
            self.assertAlmostEqual(r["sales_change"],0)
        self.assertIsNone(m.scenario(dict(price=-80))["required_profit_bits"])
        self.assertIsNone(m.scenario(dict(price=-80))["implied"])
        self.assertEqual(m.scenario(dict(exposure=0))["sales"],100)
        self.assertEqual(m.scenario(dict(price=-50,density=0,exposure=20))["sales"],90)

    def test_scenario_invalid_assumptions(self):
        for data in (dict(shares=0),dict(price=-100),dict(tax=True),dict(anchor="nan"),dict(unknown=1)):
            with self.assertRaises(ValueError):
                m.scenario(data)

    def test_offline_dispatch_markdown(self):
        with patch.object(feed,"fetch",side_effect=AssertionError):
            r=m.dispatch(m.ROOT,"memory215.report",{"q":"MU.US","demo":True,"day":DAY})
        self.assertIn(r["fingerprint"],r["markdown"])
        self.assertIn("https://www.sec.gov",r["markdown"])
        without={k:v for k,v in r.items() if k not in ("markdown","fingerprint")}
        self.assertEqual(r["fingerprint"],feed.digest(feed.serial(without)))
        self.assertTrue(all(s["url"].startswith("https://") for s in r["sources"]))

    def test_capacity_pressure(self):
        r=m.balance("HBM",dict(memory_after=288,after=30,assembly=10))
        self.assertAlmostEqual(r["demand"],60)
        self.assertAlmostEqual(r["output"],50)
        self.assertAlmostEqual(r["supply"],10)
        self.assertAlmostEqual(r["gap"],50)
        self.assertTrue(r["constrained"])
        actual=m.balance("DRAM",dict(after=30,phone_units=-10,phone_bits=10))
        self.assertAlmostEqual(actual["demand"],-.25)
        self.assertAlmostEqual(actual["output"],-12.5)

    def test_capacity_safety(self):
        for product,params in [("NAND",{"before":20}),("HBM",{"server_share":20}),
                               ("HBM",{"gpu_after":3.2}),("HBM",{"pass_before":0}),
                               ("DRAM",{"server_share":80,"phone_share":30})]:
            with self.assertRaises(ValueError):
                m.balance(product,params)
        self.assertEqual(m.balance("NAND")["demand"],0)

    def test_news_boundaries_and_market(self):
        a=run("HBM","2026-08-10")
        b=run("HBM","2026-08-11")
        self.assertFalse(any(x["segment"]=="三星 HBM4" for x in a["terminal"]))
        self.assertTrue(any(x["label"]=="传闻" and x["segment"]=="三星 HBM4" for x in b["terminal"]))
        self.assertEqual(a["market"],b["market"])
        self.assertFalse(any(x["label"]=="厂商规格" for x in a["terminal"]))
        self.assertEqual(len(run("HBM")["terminal"]),21)

    def test_compact_reference_integrity(self):
        s=m.summary(m.ROOT,"000660.KS",DAY,demo=True)
        self.assertEqual(len(s["sources"]),4)
        self.assertTrue("〔1〕" in s["facts"][0] and "海力士" in s["sources"][0]["title"])
        self.assertEqual(run("MU")["company"]["MU.US"]["detail"][-1]["drivers"]["basis"],"全年同比")

    def test_explicit_confirmation(self):
        for obj in ({"demo":True,"confirmed":True},{"demo":False,"confirmed":"yes"},{"demo":False}):
            with self.assertRaises(ValueError):
                m.dispatch(m.ROOT,"memory215.refresh",obj)


class Storage(unittest.TestCase):
    def test_time_series_identity(self):
        x="000660.KS"
        url=feed.korean_url(x,DAY)
        values=[]
        for name,value in (("quarterlyInventory",4e12),("quarterlyCapitalExpenditure",-8e12)):
            values.append({"meta":{"symbol":[x],"type":[name]},name:[
                {"asOfDate":"2026-06-30","reportedValue":{"raw":value},"periodType":"3M","currencyCode":"KRW"}]})
        def parse():
            return feed.korean(feed.serial({"timeseries":{"result":values}}),x,url,RETRIEVED)
        self.assertEqual(parse()["rows"][0]["capex"],8000)
        values[0]["meta"]["symbol"]=["MU"]
        with self.assertRaises(ValueError):
            parse()

    def test_price_splice_and_validation(self):
        w="date,ddr4_8gb,tlc512_wafer,note,url\n2025-01-02,10,20,,https://www.trendforce.com/news/2025/01/02/test\n"
        mth="month,ddr4_8gb,nand_128gb_mlc,url\n2025-01,20,10,https://www.thelec.kr/test\n"
        live="captured,table,title,updated,item,high,low,avg,chg\n"
        for t,item in feed.ITEM:
            live+="2025-03-01,"+t+",x,2025-02-26T11:00+08:00,"+item+",40,5,12,0\n"
        def build(raw):
            return feed.price_rows({name:(v.encode(),RETRIEVED) for name,v in zip(feed.TRACK_FILES,[w,mth,raw])})
        out=build(live)
        self.assertAlmostEqual(next(x["change"] for x in out["rows"] if x["kind"]=="d4" and "previous" in x),20)
        with self.assertRaises(ValueError):
            build(live.replace("40,5,12","40,5,51"))
        with self.assertRaises(ValueError):
            build(live+live.splitlines()[1])

    def test_bad_fingerprint(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/"a"
            file.write_bytes(feed.serial(dict(content={"schema":1},sha256="bad")))
            with self.assertRaises(ValueError):
                feed.unpack(file)

    def test_parse_official_phone_and_period(self):
        raw=b"BOSTON, November 26, 2026 - The global smartphone market shrank 21.2% year-on-year to 258.1 million units in the third quarter of 2026 (3Q26), according to the final historical data IDC"
        result=feed.mobile(raw,RETRIEVED)
        self.assertEqual(result["change"],-21.2)
        self.assertEqual(result["period"],"2026-09-30")
        self.assertEqual(result["amount"],258.1)
        self.assertEqual(len(feed.merge_mobile([result],result)),1)
        with self.assertRaises(ValueError):
            feed.mobile(raw.replace(b"3Q26",b"4Q26"),RETRIEVED)

    def test_source_and_redirect_guard(self):
        for url in ("http://www.sec.gov/data","https://www.sec.gov.example.org/abc","https://www.sec.gov@elsewhere.net"):
            with self.assertRaises(ValueError):
                feed.validlink(url)
        with self.assertRaises(ValueError):
            feed.fetch("prices.csv","https://www.sec.gov/")
        with self.assertRaises(ValueError):
            feed._NoRedirect().redirect_request(None,None,None,None,None,None)

    def test_no_disk_in_demo(self):
        with patch.object(feed,"merge",side_effect=AssertionError):
            run()

    def test_incremental_batch_dates_and_bad_source(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            fixed=feed.archived(m.ROOT)
            batch=root/"local"/"memory215"/"20260315T120000000000Z"
            batch.mkdir(parents=True)
            payload=feed.packet(dict(schema=1,batch=batch.name,values={"MU.US":fixed["MU.US"]}))
            target=batch/"completed.json"
            target.write_bytes(feed.serial(payload))
            self.assertFalse(feed.merge(root,fixed,"2026-03-14")[1])
            self.assertIn("MU.US",feed.merge(root,fixed,"2026-03-15")[1])
            self.assertFalse(feed.merge(root,fixed,"2026-03-15",strict=True)[1])
            target.write_bytes(b"{}")
            self.assertTrue(feed.merge(root,fixed,"2026-03-15")[2])

    def test_refresh_failure_and_rate_limit(self):
        with tempfile.TemporaryDirectory() as d, patch.object(feed,"fetch",side_effect=OSError):
            first=feed.refresh(Path(d).resolve())
            self.assertEqual(len(first["warnings"]),6)
            self.assertTrue(any("mobile" in warning for warning in first["warnings"]))
            self.assertFalse(first["updated"])
            second=feed.refresh(Path(d).resolve())
            self.assertIn("跳过",second["warnings"][0])


if __name__=="__main__":
    unittest.main()
