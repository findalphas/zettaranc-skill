"""公开研究接口的离线合约、财年桥接与授权回归。测试不访问互联网。"""
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

import company_research as app
import company_feeds as feed
import company_filings as filings
import company_model as model
import company_report as reports
import company_store as store
import company_tasks as tasks

US=feed.identify("SIM.US")
STAMP="2026-12-01T01:00:00+00:00"


def chart():
    meta=dict(symbol="SIM",currency="USD",dataGranularity="1d",exchangeTimezoneName=US["zone"],instrumentType="EQUITY")
    t=int(datetime(2026,11,30,15,tzinfo=timezone.utc).timestamp())
    quote=dict(open=[10,10],close=[11,None],high=[12,13],low=[8,9],volume=[20,23])
    item=dict(meta=meta,timestamp=[t,t+86400],indicators=dict(quote=[quote]),
              events=dict(splits={"1":dict(date=t,numerator=2,denominator=1)}))
    return dict(chart=dict(result=[item]))


def filing():
    recent=dict(filingDate=["2026-04-30"],form=["10-Q"],primaryDocument=["quarter.htm"],
                accessionNumber=["0000123456-26-000012"],primaryDocDescription=["Q1"])
    return dict(cik=123456,tickers=["SIM"],filings=dict(recent=recent))


class Feeds(unittest.TestCase):
    def test_regions(self):
        self.assertEqual([feed.identify(s)["ticker"] for s in
            ["600519.SH","000001.SZ","700.HK","MU","2330.TW","8035.T","000660.KS","DRAM.US"]],
            ["600519.SS","000001.SZ","0700.HK","MU","2330.TW","8035.T","000660.KS","DRAM"])

    def test_bad_code(self):
        for code in ["DRAM","../ID","600.SH","123","123.T",None,"0000.HK","a?x.US"]:
            with self.assertRaises(ValueError):
                feed.identify(code)

    def test_addresses(self):
        for url in ("https://irbank.net.invalid/","http://irbank.net","https://x@irbank.net","https://irbank.net/#x"):
            self.assertRaises(ValueError,feed.address,url)

    def test_us_dates(self):
        for month,day in [(7,"2026-07-01"),(12,"2026-11-30")]:
            t=datetime(2026,month,1,4,20,tzinfo=timezone.utc)
            self.assertEqual(feed.local_day(t.timestamp(),US),day)

    def test_number(self):
        self.assertEqual(feed.number("−1,260.1M"),-1260100000.)
        for value in [True,False,None,"1e999","无"]:
            self.assertIsNone(feed.number(value))

    def test_split_skipped(self):
        r=feed.parse_chart(store.enc(chart()),US)
        self.assertEqual((len(r["bars"]),r["skipped"],r["actions"][0]["value"]),(1,["2026-12-01"],2))

    def test_mismatched_quote(self):
        for field in ("currency","exchangeTimezoneName","instrumentType","dataGranularity","symbol"):
            doc=chart()
            doc["chart"]["result"][0]["meta"][field]="other"
            self.assertRaises(ValueError,feed.parse_chart,store.enc(doc),US)

    def test_duplicate_dates(self):
        doc=chart()
        stamps=doc["chart"]["result"][0]["timestamp"]
        stamps[-1]=stamps[0]
        self.assertRaises(ValueError,feed.parse_chart,store.enc(doc),US)

    def test_exclude_ytd(self):
        name="quarterlyTotalRevenue"
        row=dict(asOfDate="2026-09-30",currencyCode="TWD",reportedValue=dict(raw=24),periodType="3M")
        data=dict(meta=dict(type=[name],symbol=["SIM"]),quarterlyTotalRevenue=[row,dict(row,periodType="9M",reportedValue=dict(raw=60))])
        doc=dict(timeseries=dict(result=[data]))
        self.assertEqual(feed.parse_accounts(store.enc(doc),US,"quarterly")[0]["revenue"],24)
        data[name].append(dict(row,currencyCode="USD"))
        self.assertRaises(ValueError,feed.parse_accounts,store.enc(doc),US,"quarterly")

    def test_forecast_and_identity(self):
        html=b"<title>Name (SIM)</title><h2>Earnings Estimate</h2><table><tr><th>in USD</th><th>Current Year (2026)</th></tr><tr><td>Avg. Estimate</td><td>2.55</td></tr></table>"
        self.assertEqual(feed.parse_forecast(html,US)[0]["eps"],2.55)
        self.assertRaises(ValueError,feed.parse_forecast,html,feed.identify("DIFF"))

    def test_earnings_units(self):
        html=b"<title>Name (SIM)</title><table><tr><th>USD</th><th>9/30/2026</th></tr><tr><td>Diluted EPS</td><td>2.55</td></tr><tr><td>Total Revenue</td><td>20</td></tr></table>"
        self.assertEqual(feed.parse_eps(html,US)[0]["period"],"2026-09-30")

    def test_tw(self):
        company=feed.identify("2330.TW")
        row={"公司代號":"2330","資料年月":"11511","營業收入-當月營收":"124","出表日期":"1151210","營業收入-去年同月增減(%)":"4"}
        report=filings.tw_source(store.enc([row]),company,"monthly","")[0]
        self.assertEqual((report["sales"],report["period"],report["published"]),(124000,"2026-11","2026-12-10"))

    def test_hk(self):
        data=dict(data=dict(list=[dict(codes=[dict(stock_code="00700")],notice_date="2026-04-02",title="公告",art_code="AN56")]))
        self.assertEqual(filings.east(store.enc(data),feed.identify("0700.HK"),"notice","")[0]["title"],"公告")
        self.assertRaises(ValueError,filings.east,store.enc(data),feed.identify("0981.HK"),"notice","")

    def test_hk_currency(self):
        row=dict(SECUCODE="00700.HK",FISCAL_YEAR="12-31",START_DATE="2026-01-01",REPORT_DATE="2026-09-30",
                 CURRENCY_CODE="CNY",STD_ITEM_CODE="004001999",AMOUNT=800)
        net=dict(row,STD_ITEM_CODE="004025002",AMOUNT=3)
        def run(*rows):
            return filings.hk_income(store.enc(dict(result=dict(data=rows))),feed.identify("0700.HK"),"2026-12-16")
        data=run(row,net)[0]
        self.assertEqual((data["published"],data["currency"],data["income"]),("2026-12-16","CNY",3))
        self.assertRaises(ValueError,run,row,dict(net,CURRENCY_CODE="HKD"))
        self.assertRaises(ValueError,run,row,dict(net,START_DATE="2026-07-01"))

    def test_cn_missing_annual(self):
        local=dict(kind="本年累计",period="2025-12-31",currency="CNY",sales=20000,income=2000,published="2026-03-10")
        eps=dict(period=local["period"],eps=1,unit_shares=2,unit_sales=20)
        b=dict(identity=feed.identify("600519.SH"),data=dict(income=[local],earnings=[eps]))
        self.assertEqual(model.financial(b,"2026-03-09",[])[0],[])
        row=model.financial(b,"2026-03-10",[])[0][0]
        self.assertTrue(row["partial"])
        self.assertEqual(row["diluted"],2000)
        self.assertNotIn("fcf",row)
        eps["eps"]=.9
        self.assertFalse(model.financial(b,"2026-03-10",[])[0])

    def test_cn(self):
        row=dict(SECUCODE="600519.SH",UPDATE_DATE="2026-06-01",NOTICE_DATE="2026-03-10",REPORTDATE="2025-12-31")
        d=filings.east(store.enc(dict(result=dict(data=[row]))),feed.identify("600519.SH"),"income","")
        self.assertEqual(d[0]["published"],"2026-06-01")

    def test_korea(self):
        table=dict(itemCode="000660",trTitleList=[dict(key="202612",isConsensus="Y")],
                   rowList=[dict(title="EPS",columns={"202612":dict(value="100")})])
        data=dict(itemCode="000660",financeInfo=table,financePeriodType="annual")
        res=filings.korean(store.enc(data),feed.identify("000660.KS"),"estimates","")
        self.assertEqual(res[0]["target"],"FY 202612")

    def test_japan(self):
        html="<title>8035</title><table><tr><td>年度</td><td>EPS</td></tr><tr><td>2027/03 予</td><td>9.3</td></tr></table>"
        res=filings.japan(html.encode(),feed.identify("8035.T"),"estimates","")
        self.assertEqual(res[0]["provider"],"IRBANK 业绩预告")

    def test_sec(self):
        doc=filing()
        self.assertIn("quarter.htm",filings.sec(store.enc(doc),US)[0]["url"])
        self.assertRaises(ValueError,filings.sec,store.enc(doc),feed.identify("DIFF"))
        doc["filings"]["recent"]["primaryDocument"][0]="../other"
        self.assertRaises(ValueError,filings.sec,store.enc(doc),US)

    def test_sec_versions(self):
        row=dict(form="10-Q",start="2026-01-01",end="2026-03-31",filed="2026-04-30",val=3,accn="Q1")
        rows=[row,dict(row,form="10-Q/A",val=2,filed="2026-05-07",accn="amended")]
        facts=store.enc(dict(cik=123456,facts={"us-gaap":dict(NetIncomeLoss=dict(units=dict(USD=rows)))}))
        self.assertEqual([x["value"] for x in filings.sec_facts(facts,US,"123456",filing())],[3,2])
        self.assertRaises(ValueError,filings.sec_facts,facts,US,"123457",filing())

    def test_partial_collect(self):
        def fetch(url):
            if "/SIM?" in url:
                return store.enc(chart())
            raise OSError()
        b=store.collect(US,fetch=fetch)
        self.assertIn("market",b["issues"])
        self.assertIn("quotes",b["sources"])
        self.assertRaises(ValueError,store.collect,US,fetch=lambda url:b"{}")


class Bridge(unittest.TestCase):
    def setUp(self):
        self.year=dict(period="2025-12-31",sales=100,currency="USD",shares=2,net_pct=25,fcf=8)
        self.q=[dict(period=p,currency="USD",sales=v,income=z) for p,v,z in
            [("2025-12-31",40,6),("2026-03-31",30,6),("2026-06-30",30,6),("2026-09-30",60,-1)]]
        self.local=dict(period="2026Q3",kind="本年累计",sales=120,income=11,currency="USD")
        self.month=dict(period="2026-11",kind="月营收",sales=60,currency="USD")
        self.risks=[]

    def calc(self,*local,**opts):
        return model.valuation([self.year],model.settings(opts),80,1,[],self.risks,self.q,local)

    def test_last_quarter(self):
        v=self.calc(self.local,growth=0)
        self.assertEqual(v["bridge"]["reference"],40)
        self.assertEqual(v["scenarios"][1]["income"],21)
        self.assertEqual(v["scenarios"][1]["eps"],10.5)

    def test_fixed_month(self):
        v=self.calc(self.month,self.month,dict(self.month,period="2026-09"),dict(self.month,period="2027-01"))
        self.assertEqual(v["bridge"]["fixed_sales"],60)
        self.assertAlmostEqual(v["bridge"]["reference"],40*2/3)
        self.assertGreater(v["scenarios"][0]["sales"],180)

    def test_month_conflict(self):
        self.assertFalse(self.calc(self.month,dict(self.month,sales=12))["scenarios"])

    def test_cumulative_only(self):
        self.q=[]
        v=self.calc(self.local,self.month)
        self.assertEqual(v["bridge"]["earned"],11)
        self.assertEqual(v["bridge"]["months"],9)
        self.assertTrue(self.risks)

    def test_missing_period(self):
        self.q.pop(1)
        self.assertFalse(self.calc()["scenarios"])

    def test_conflict(self):
        for key in ("sales","income"):
            self.assertFalse(self.calc(dict(self.local,**{key:-50}))["scenarios"])

    def test_partial_ytd_then_single_quarters(self):
        del self.q[1]["sales"]
        self.q[1]["income"]=-10
        ytd=dict(self.local,period="2026Q1",sales=30,income=-10)
        self.assertFalse(self.calc()["scenarios"])
        bridge=self.calc(ytd)["bridge"]
        self.assertEqual((bridge["months"],bridge["reported"],bridge["earned"]),(9,120,-5))
        # 最后一期累计一致也不能抹掉较早的利润冲突。
        self.assertFalse(self.calc(dict(ytd,income=10),dict(self.local,income=-5))["scenarios"])

    def test_balance_only_does_not_extend_income_period(self):
        self.q=[dict(period="2026-06-30",currency="USD",shares=2)]
        self.assertEqual(self.calc()["bridge"]["months"],0)

    def test_sensitivity(self):
        self.assertEqual(len(self.calc()["cash_sensitivity"]),3)
        self.year["fcf"]=-3
        self.assertNotIn("cash_sensitivity",self.calc())

    def test_nonpositive(self):
        v=self.calc(margin=-80)
        self.assertIsNone(v["scenarios"][1]["quote_value"])
        self.year["net_pct"]=-170
        self.assertEqual(self.calc()["scenarios"],[])

    def test_limits(self):
        for kwargs in [dict(unknown=True),dict(discount=4,terminal=4),dict(stress=45,growth=-55),dict(pe=True)]:
            self.assertRaises(ValueError,model.settings,kwargs)


class Reports(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.b=app.sample()
        self.d=self.b["data"]
        clock=patch.object(store,"now",return_value=datetime(2026,12,18,1,tzinfo=timezone.utc))
        clock.start()
        self.addCleanup(clock.stop)

    def report(self,**kwargs):
        return reports.report(self.root,self.b,demo=True,**kwargs)

    def test_offline_dispatch(self):
        with patch.object(feed,"get",side_effect=AssertionError):
            r=app.dispatch(self.root,"global215.report",dict(demo=True))
        self.assertEqual(len(r["model"]["scenarios"]),3)
        self.assertLess(r["estimates"][0]["revision30"],0)
        self.assertAlmostEqual(r["estimates"][1]["surprise"],-.1)
        self.assertFalse(list(self.root.iterdir()))

    def test_browser_export(self):
        data=app.dispatch(self.root,"global215.package",dict(demo=True))
        self.assertTrue(data["audit"]["ok"],data["audit"]["errors"])
        r=json.loads(data["document"])
        self.assertEqual(r,self.report())
        self.assertTrue(isinstance(r["annual"][-1]["sales"],float))

    def test_demo_protected(self):
        for key in ("catalog","configure","update","sec","stop","status","logs"):
            self.assertRaises(ValueError,app.dispatch,self.root,"global215."+key,dict(demo=True))

    def test_historical(self):
        r=self.report(day="2026-06-10")
        self.assertFalse(r["model"]["scenarios"] or r["estimates"])
        self.assertLessEqual(r["signal"]["last"],"2026-06-10")
        self.assertRaises(ValueError,self.report,day="2026-06-10",strict=True)

    def test_before_close(self):
        self.b["sources"]["quotes"]["received"]="2026-11-30T21:29:59+00:00"
        self.assertLess(self.report()["signal"]["last"],"2026-11-30")
        self.b["sources"]["quotes"]["received"]="2026-11-30T21:30:00+00:00"
        self.assertEqual(self.report()["signal"]["last"],"2026-11-30")

    def test_future_source(self):
        self.b["sources"]["quotes"]["received"]="2026-12-01T01:00:01+00:00"
        self.assertRaises(ValueError,self.report)

    def test_day_gap(self):
        self.d["quotes"]["bars"].pop(-3)
        self.assertEqual(self.report()["signal"]["signal"],"资料不足")

    def test_market_gap(self):
        self.d["market"]["bars"].pop(-3)
        result=self.report()["signal"]
        self.assertIsNone(result["relative"])
        self.assertIn("ma20",result)

    def test_self_reference(self):
        self.b["benchmark"]="SIM.US"
        self.assertIsNone(self.report()["signal"]["relative"])

    def test_etf(self):
        self.d["quotes"]["asset"]="ETF"
        self.assertFalse(self.report()["model"]["scenarios"])

    def test_split(self):
        self.d["quotes"]["actions"]=[dict(kind="splits",day="2026-10-01",value=2)]
        self.assertFalse(self.report()["model"]["scenarios"])

    def test_loss_conflict(self):
        for income in [-20,0]:
            self.d["annual"][-1]["income"]=income
            self.d["income"]=[dict(currency="USD",period="2025-12-31",published="2026-03-31",income=-19,kind="本年累计")]
            r=self.report()
            self.assertFalse(r["model"]["scenarios"])
            self.assertNotIn("model_delta",r["estimates"][0])

    def test_sec_dates(self):
        self.d["facts"]=[dict(interval="FY",filed="2026-03-30",period="2025-12-28",tag="sales",value=1080e6),
                         dict(interval="FY",filed="2026-12-30",period="2025-12-28",tag="sales",value=10)]
        r=self.report()
        self.assertEqual(len(r["facts"]),1)
        self.assertEqual(r["checks"][0]["change"],0)
        self.assertIn("月末口径",r["markdown"])

    def test_fx(self):
        self.d["annual"][-1]["currency"]="CNY"
        for d,v in [("2026-11-22",None),("2026-11-23",.13),("2026-11-30",None)]:
            self.d["fx"]=[dict(pair="CNYUSD",day=d,value=.13)]
            self.assertEqual(self.report()["model"]["fx"],v)

    def test_old_price(self):
        self.d["quotes"]["bars"]=self.d["quotes"]["bars"][:-10]
        r=self.report()
        self.assertIsNone(r["model"]["implied_eps"])
        self.assertIn("尚未补齐",r["markdown"])

    def test_wrong_share_scale(self):
        self.d["earnings"]=[dict(period="2025-12-31",unit_sales=108,unit_shares=5,eps=12)]
        self.assertNotIn("diluted",self.report()["annual"][-1])
        self.d["earnings"][0]["unit_sales"]=1080
        self.assertEqual(self.report()["annual"][-1]["diluted"],5e6)

    def test_eps_vintage(self):
        self.d["forecast"][0]["provider"]="Yahoo"
        prior=deepcopy(self.b)
        prior["collected"]="2026-11-30T23:20:00+00:00"
        prior["data"]["forecast"][0]["eps"]=3
        self.assertNotIn("prior_batch",self.report(older=prior)["estimates"][0])
        prior["sources"]["forecast"]["received"]=prior["collected"]
        self.assertAlmostEqual(self.report(older=prior)["estimates"][0]["change_batch"],-.6)

    def test_immutable(self):
        for _ in range(2):
            store.save(self.root,self.b)
        self.assertEqual(len(app.catalog(self.root)),1)
        self.assertRaises(ValueError,store.find,self.root,US,"2026-11-01",True)
        self.assertEqual(len(app.batches(self.root,US)),1)
        self.b["data"]["forecast"][0]["eps"]=6
        path=next(self.root.glob("local/global215/*/*.json"))
        path.write_bytes(store.enc(self.b))
        self.assertRaises(ValueError,store.find,self.root,US,"2026-12-01")
        self.assertIn("error",app.catalog(self.root)[0])

    def test_skip_identical_snapshot(self):
        self.d["forecast"][0]["provider"]="Yahoo"
        store.save(self.root,self.b)
        b=deepcopy(self.b)
        b["collected"]=b["sources"]["forecast"]["received"]="2026-12-01T01:01:00+00:00"
        b["data"]["forecast"][0]["eps"]=1.4
        store.save(self.root,b)
        b["collected"]="2026-12-01T01:02:00+00:00"
        store.save(self.root,b)
        current,prior=app.choose(self.root,dict(q="SIM.US",demo=False))
        self.assertEqual(prior["collected"],self.b["collected"])
        self.assertAlmostEqual(reports.report(self.root,current,demo=True,older=prior)["estimates"][0]["change_batch"],-1)

    def test_sec_writes_new_revision(self):
        key=store.save(self.root,self.b)
        r=app.dispatch(self.root,"global215.sec",dict(demo=False,q="SIM.US",batch=key,confirmed=True,
                        submission=json.dumps(filing())))
        self.assertNotEqual(r["batch"],key)
        self.assertEqual(len(app.batches(self.root,US)),2)
        self.assertNotIn("sec",store.find(self.root,US,"2026-12-17",False,key)["data"])

    def test_hand_off(self):
        key=store.save(self.root,self.b)
        obj=dict(q="SIM.US",demo=False,batch=key)
        result=app.for_study(self.root,obj)
        self.assertEqual(result["global_batch_id"],key)
        self.assertEqual(result["stock_csv"],app.dispatch(self.root,"global215.csv",obj)["content"])
        self.assertEqual(app.attachment(self.root,result)["batch"],key)
        self.assertRaises(ValueError,app.for_study,self.root,dict(obj,day="2026-11-29"))

    def test_preserve_assumptions_and_confirm_review(self):
        key=store.save(self.root,self.b)
        args=dict(q="SIM.US",batch=key,day="2026-11-30",demo=False)
        pack=app.dispatch(self.root,"global215.package",dict(args,strict=True,parameters={"margin":4}))
        self.assertTrue(pack["audit"]["ok"])
        request=app.for_study(self.root,dict(args,origin_review=pack["handoff"]))
        self.assertRaises(ValueError,app.attachment,self.root,request)
        request["confirm_review"]=True
        review=app.attachment(self.root,request)
        self.assertEqual(review["report"],json.loads(pack["document"]))
        self.assertEqual(review["fingerprint"],pack["handoff"]["fingerprint"])
        self.assertAlmostEqual(review["report"]["model"]["scenarios"][1]["quote_value"],17.01)
        request["origin_review"]["parameters"]["margin"]=8
        self.assertRaises(ValueError,app.attachment,self.root,request)

    def test_cross_date_original_separate(self):
        stamp="2026-12-01T10:00:00+00:00"
        self.b["collected"]=self.b["sources"]["forecast"]["received"]=stamp
        key=store.save(self.root,self.b)
        args=dict(q="SIM.US",batch=key,demo=False)
        pack=app.dispatch(self.root,"global215.package",dict(args,parameters={"margin":"4"}))
        request=app.for_study(self.root,dict(args,origin_review=pack["handoff"]))
        self.assertRaises(ValueError,app.attachment,self.root,request)
        review=app.attachment(self.root,dict(request,confirm_review=True))
        self.assertEqual(review["original"],json.loads(pack["document"]))
        self.assertEqual(review["report"]["day"],"2026-11-30")
        self.assertFalse(review["report"]["estimates"] or review["report"]["model"]["scenarios"])
        self.assertEqual(review["report"]["model"]["assumptions"]["margin"],4)

    def test_expired_annual(self):
        self.d["annual"]=self.d["annual"][:-2]
        m=self.report(strict=True)["model"]
        self.assertEqual(m["target"],"2024-12-31")
        self.assertFalse(m["scenarios"] or m.get("implied_eps") or m.get("cash_sensitivity"))
        self.assertEqual(model.target_end("2024-02-29"),"2025-02-28")
        self.assertEqual(model.target_end("2023-02-28"),"2024-02-29")

    def test_share_jump(self):
        self.d["quarterly"]=[dict(period=p,currency="USD",sales=270e6,income=23e6,common=23e6,shares=80e6)
                             for p in ("2026-03-31","2026-06-30","2026-09-30")]
        m=self.report()["model"]
        self.assertFalse(m["scenarios"] or m.get("implied_eps"))
        self.assertEqual(m["share_history"][-1]["change"],100)
        for x in self.d["quarterly"]:
            x["shares"]=42e6
        self.assertTrue(self.report()["model"]["scenarios"])

    def test_prefer_common(self):
        self.d["annual"][-1]["common"]=46e6
        self.d["earnings"]=[dict(period="2025-12-31",unit_sales=1080e6,eps=1.15,unit_shares=40e6)]
        m=self.report(parameters=dict(growth=0))["model"]
        self.assertAlmostEqual(m["scenarios"][1]["eps"],1.15)
        self.d["earnings"][0]["eps"]=2.3
        self.assertFalse(self.report()["model"]["scenarios"])

    def test_revision_loss(self):
        for old,new in ((.5,-.5),(-.5,.5),(0,.5)):
            self.d["forecast"][0].update(eps_30=old,eps=new)
            row=self.report()["estimates"][0]
            self.assertEqual(row["change30"],new-old)
            self.assertIsNone(row["revision30"])

    def test_sec_history_conflict(self):
        row=dict(interval="FY",period="2025-12-31",tag="sales",value=1080e6,unit="USD",
                 filed="2026-02-10",accession="old")
        self.d["facts"]=[row,dict(row,filed="2026-02-15",value=1000e6,accession="new")]
        early=self.report(day="2026-02-12")
        self.assertFalse(early["disclosure_versions"])
        late=self.report()
        self.assertEqual(late["disclosure_versions"][0]["first_value"],1080e6)
        self.assertEqual(late["checks"][0]["external"],1000e6)
        self.assertFalse(late["model"]["scenarios"])
        self.d["facts"].append(dict(row,filed="2026-02-15",accession="third"))
        self.assertTrue(self.report()["disclosure_versions"][0]["ambiguous"])

    def test_share_disclosure_cutoff(self):
        ref=filings.SHARE_FILINGS[0]
        b=dict(identity=feed.identify(ref["symbol"]),collected=ref["received"])
        a=[dict(period="2025-12-31",shares=1813334712)]
        q=[dict(period="2026-09-30",shares=143935842)]
        def check(day):
            return reports.compare_shares(b,day,a,q,[])
        self.assertFalse(check("2026-12-16"))
        match=check("2026-12-17")[0]
        self.assertEqual(match["value"],1830204078)
        self.assertTrue(match["conflict"])
        self.assertEqual(q[0]["shares"],143935842)
        b["collected"]="2026-12-16T15:00:00+00:00"
        self.assertFalse(check("2026-12-17"))

    def test_opt_in(self):
        self.assertIsNone(tasks.plan(self.root))
        self.assertRaises(ValueError,tasks.configure,self.root,dict(demo=False,enabled=True))
        self.assertRaises(ValueError,app.dispatch,self.root,"global215.update",dict(demo=False,symbols="SIM.US"))

    def test_scope(self):
        config=dict(demo=False,enabled=True,confirmed=True,time="08:00",symbols="MU, MU.US、0700.HK")
        tasks.configure(self.root,config)
        p=tasks.plan(self.root)
        self.assertEqual(p["symbols"],["MU.US","0700.HK"])
        p["full"]=False
        store.atomic(tasks.plan_file(self.root),p)
        self.assertRaises(ValueError,tasks.plan,self.root)
        p["approved"]=False
        p["scope"]=tasks.scope(p)
        store.atomic(tasks.plan_file(self.root),p)
        self.assertRaises(ValueError,tasks.plan,self.root)
        tasks.configure(self.root,dict(config,enabled=False))
        self.assertIsNone(tasks.plan(self.root))

    def test_once_daily(self):
        with patch.object(tasks,"launch") as trigger:
            tasks.tick(self.root)
            self.assertFalse(trigger.called)
            tasks.configure(self.root,dict(demo=False,enabled=True,confirmed=True,time="08:00",symbols="SIM.US"))
            tasks.tick(self.root)
            tasks.tick(self.root)
            self.assertEqual(trigger.call_count,1)

    def test_partial_queue(self):
        with patch.object(store,"collect",side_effect=[self.b,ValueError("无数据")]):
            tasks.launch(self.root,tasks.options(dict(symbols="SIM.US FAIL.US")))
            tasks._tasks[str(self.root)]["thread"].join(4)
            self.assertEqual([r["ok"] for r in tasks.logs(self.root)[0]["results"]],[True,False])
            self.assertFalse(tasks.state(self.root)["task"]["running"])


if __name__=="__main__":
    unittest.main()
