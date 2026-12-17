"""六地研究按同一份收盘资料和冻结参数重放，不改登记范围。"""
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dossier
import company_research as app
import company_store as store
import research_report
import simulation_calendar as clock


DAY="2026-11-30"
CSV="date,open,high,low,close,volume\n2026-06-10,20,22,19,21,7000\n"
EXTENDED=("1234.T","1234.TW","1234.TWO","111111.KQ")


def synthetic(symbol):
    b=app.sample()
    loc=b["identity"]=app.identify(symbol)
    region=loc["region"]
    b["benchmark"]=store.BENCH[region]
    b["collected"]=DAY+("T22:00:00+00:00" if region=="US" else "T12:00:00+00:00")
    for k in ("annual","forecast"):
        for x in b["data"][k]:
            x["currency"]=loc["currency"]
    sessions=[]
    cursor=date(2026,1,1)
    while str(cursor)<=DAY:
        if clock.session(region,cursor,{}):
            sessions.append(str(cursor))
        cursor+=timedelta(days=1)
    for k in ("quotes","market"):
        rows=b["data"][k]["bars"]
        b["data"][k]["bars"]=[dict(x,date=d) for x,d in zip(rows,sessions)]
    for k,source in b["sources"].items():
        source.update(received=b["collected"],sha256=store.digest(b["data"][k]))
    return b


class SingleStudy(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def request(self,symbol):
        key=store.save(self.root,synthetic(symbol))
        args=dict(q=symbol,day=DAY,batch=key,demo=False)
        doc=app.dispatch(self.root,"global215.package",dict(args,strict=True,parameters={"margin":4}))
        self.assertTrue(doc["audit"]["ok"],doc["audit"]["errors"])
        return dict(args,mode="global215",confirm_review=True,origin_review=doc["handoff"])

    def test_six_markets_keep_parameters_and_permissions(self):
        for code in ("SIM.US","900091.SH","9999.HK","111111.KS")+EXTENDED:
            with self.subTest(code=code):
                a=self.request(code)
                r=dossier.run(self.root,dict(a,pe=90,forecast=50))
                d=r["decision"]
                self.assertAlmostEqual(r["valuation"]["value"],17.01)
                self.assertEqual(d["parameters"]["margin"],4)
                self.assertEqual(d["origin"],a["origin_review"]["fingerprint"])
                self.assertEqual(d["financial"],d["origin"])
                self.assertEqual((len(d["fields"]),len(d["brief"])),(15,5))
                self.assertTrue(all(v["source"] and v["counter"] for v in d["fields"]))
                self.assertGreater(r["checks"][code]["count"],90)
                self.assertEqual(r["read_only"],code in EXTENDED)
                self.assertEqual(d["can_record"],code not in EXTENDED)
                self.assertIn("17.01",r["markdown"])
                self.assertNotIn("上下浮动 20%",r["markdown"])
                self.assertIn("重大事件",r["markdown"])
                if code in EXTENDED:
                    self.assertFalse(r["gates"]["passed"] or d["executable"])
                    self.assertRaises(ValueError,dossier.run,self.root,dict(a,record=True))
        self.assertFalse((self.root/"local"/"paper").exists())

    def test_refuse_changed_or_silent_handoff(self):
        a=self.request("1234.TW")
        self.assertRaises(ValueError,dossier.run,self.root,dict(a,confirm_review=False))
        a["origin_review"]["parameters"]["margin"]=6
        self.assertRaises(ValueError,dossier.run,self.root,a)

    def test_extended_csv_clocks_and_holidays(self):
        for symbol in EXTENDED:
            with self.subTest(symbol=symbol):
                a=dict(q=symbol,mode="csv",stock_csv=CSV,demo=False)
                r=dossier.run(self.root,a)
                self.assertEqual((r["day"],r["price"]),("2026-06-10",21))
                self.assertFalse(r["permission"]["can_record"])
                for opt in (dict(strict=True),dict(day="2026-06-11"),dict(record=True),
                            dict(benchmark=symbol),dict(sector="SIM.US",sector_csv=CSV),
                            dict(stock_csv=CSV.replace("2026-06-10","2026-06-13"))):
                    self.assertRaises(ValueError,dossier.run,self.root,dict(a,**opt))
        self.assertEqual(list(self.root.iterdir()),[])

    def test_extended_gap_resets_indicators(self):
        a=dict(q="1234.TW",mode="csv",demo=False,stock_csv=CSV+"2026-06-12,30,31,29,30,1000\n")
        r=dossier.run(self.root,a)
        self.assertEqual(r["checks"]["1234.TW"]["count"],1)
        self.assertTrue(any("日历断档" in x for x in r["notes"]))

    def test_failed_model_does_not_substitute_manual_forecast(self):
        b=synthetic("SIM.US")
        b["data"].pop("annual")
        b["sources"].pop("annual")
        r=dossier.run(self.root,dict(q="SIM.US",mode="global215",demo=False,batch=store.save(self.root,b),
                                     forecast=10,pe=100,day=DAY))
        self.assertIsNone(r["valuation"]["value"])
        self.assertTrue(r["valuation"]["blocked"])
        self.assertFalse(r["decision"]["executable"])
        self.assertTrue(r["decision"]["can_record"])

    def test_freeze_and_replay_global_rejection(self):
        a=self.request("SIM.US")
        r=dossier.run(self.root,a)
        saved=dossier.run(self.root,dict(a,record=True,plan_id=r["plan_id"]))
        frozen=dossier.paper.research_at(self.root/"local"/"paper",saved["fingerprint"])
        self.assertEqual(saved["decision"],frozen["decision"])
        self.assertAlmostEqual(frozen["valuation"]["value"],17.01)
        self.assertIn("17.01",dossier.render(dict(frozen,fingerprint=saved["fingerprint"])))

    def test_cash_and_lot_are_not_shapes(self):
        r=dict(read_only=False,gates=dict(signal="B1",environment="进攻",passed=True,reasons=[]),
               position=dict(nav=10000,risk_pct=2,shares=0,cap=200,stop=18),
               demo=False,price=20,day=DAY,symbol="SIM.US",benchmark="SPY.US",
               assumptions=dict(lot=100,overlap=0,used_risk=0,cap_pct=20))
        budget=research_report.permission(self.root,r)
        self.assertFalse(budget["executable"])
        self.assertTrue(budget["can_record"])
        self.assertIn("不足一手",budget["block"])
        r["assumptions"]["lot"]=1
        self.assertTrue(research_report.permission(self.root,r)["executable"])
        self.assertFalse(research_report.permission(self.root,dict(r,demo=True))["can_record"])

    def test_later_batch_keeps_strict_original_but_suspends_historical_model(self):
        b=synthetic("SIM.US")
        b["collected"]=b["sources"]["forecast"]["received"]="2026-12-01T23:00:00+00:00"
        key=store.save(self.root,b)
        report=app.research(self.root,dict(demo=False,q="SIM.US",batch=key,strict=True))
        a=dict(q="SIM.US",mode="global215",demo=False,batch=key,day=DAY,
               origin_review=app.handoff(report,{}),confirm_review=True)
        r=dossier.run(self.root,a)
        self.assertEqual(r["global_review"]["original"],report)
        self.assertIsNone(r["valuation"]["value"])
        self.assertEqual(r["valuation"]["quality"],"待核")
        self.assertIn("采集晚于收盘日",r["valuation"]["blocked"][0])
        self.assertIn("停用跨期估值",r["decision"]["brief"][2]["answer"])

    def test_repeated_registration_checks_original_source_and_channel(self):
        a=dict(q="SIM.US",mode="csv",stock_csv=CSV,demo=False,record=True)
        r=dossier.run(self.root,a)
        again=dossier.run(self.root,a)
        self.assertEqual(r["fingerprint"],again["fingerprint"])
        self.assertIn("沿用既有登记",again["receipt"])
        with self.assertRaisesRegex(ValueError,r["fingerprint"]):
            dossier.run(self.root,dict(a,cost=19))
        book=dossier.paper.summary(self.root/"local"/"paper")
        self.assertEqual(book["count"],1)
        other=dict(book["rows"][0],channel="其他入口",status="不应绑定的回执")
        with patch.object(dossier.paper,"update",return_value=dict(book,rows=[other]+book["rows"])):
            check=dossier.run(self.root,a)
            self.assertNotIn("不应绑定",check["receipt"])
        with patch.object(dossier.paper,"update",return_value=dict(book,rows=[other])):
            self.assertRaises(ValueError,dossier.run,self.root,a)

    def test_brief_and_provenance(self):
        r=dossier.run(self.root,dict(demo=True))
        fields=r["decision"]["fields"]
        self.assertEqual(len(fields),15)
        for field in fields:
            self.assertTrue(all(field[k] for k in ("first_visible","collected","assumption","invalidation")))
            self.assertIn(field["invalidation"],r["markdown"])
        self.assertIn("百分点",r["decision"]["brief"][0]["answer"])
        self.assertTrue(all(len(x["answer"])<=86 for x in r["decision"]["brief"]))
        self.assertIn("建仓",r["sections"][7]["counter"])
        self.assertIn("可用下界",fields[0]["first_visible"])

    def test_cli_study_reads_only_public_batches(self):
        import importlib.util
        tool=Path(__file__).resolve().parents[2]/"tools"/"check_company.py"
        spec=importlib.util.spec_from_file_location("study_check",tool)
        checker=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checker)
        self.assertFalse(checker.study(self.root)["ok"])
        self.request("1234.TW")
        before=set(self.root.rglob("*"))
        output=checker.study(self.root)
        self.assertTrue(output["ok"],output["errors"])
        self.assertEqual(output["counts"]["重开"],1)
        self.assertEqual(output["studies"][0]["symbol"],"1234.TW")
        self.assertEqual(set(self.root.rglob("*")),before)

    def test_real_builtin_evidence_covers_fund_and_industry(self):
        import shutil
        folder=Path("zettaranc-research/data")
        (self.root/folder).mkdir(parents=True)
        for name in ("memory-industry.json","memory-cycles.json","sectors.json","public-facts.json"):
            shutil.copyfile(Path(__file__).resolve().parents[2]/folder/name,self.root/folder/name)
        for symbol,topic in (("NVDA.US","产业链"),("DRAM.US","存储产业")):
            a=dict(q=symbol,mode="csv",demo=False,stock_csv=CSV.replace("2026-06-10",DAY))
            r=dossier.run(self.root,a)
            theme=next(t for t in r["themes"] if t["topic"]==topic)
            self.assertTrue(theme["sources"])
            self.assertIn(theme["fingerprint"],r["markdown"])
            if symbol=="DRAM.US":
                self.assertFalse(theme["fund"]["eligible"])
                self.assertIsNone(r["valuation"]["value"])

    def test_thematic_change_invalidates_preview(self):
        a=dict(q="SIM.US",mode="csv",stock_csv=CSV,demo=False)
        theme=dict(topic="产业链",facts=["示例"],risks=["待查"],sources=[])
        with patch.object(research_report,"thematic",return_value=[theme]):
            r=dossier.run(self.root,a)
            self.assertIn("示例",r["sections"][2]["facts"])
        self.assertRaises(ValueError,dossier.run,self.root,dict(a,record=True,plan_id=r["plan_id"]))


if __name__=="__main__":
    unittest.main()
