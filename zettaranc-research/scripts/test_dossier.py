"""一键研究的离线回归，覆盖网页、批次、原始价格锚和账本。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import compare
import dossier
import quality
import quotes
import research_inputs as data
import research_lens
from tools.desk import lab

CSV = "date,open,high,low,close,volume\n2026-06-10,20,22,19,21,7000\n"
CASE = dict(q="SIM.US",demo=False,mode="csv",stock_csv=CSV,day="2026-06-10")


class DossierTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_demo_sections_and_knots(self):
        r = lab.handle("lab.study",dict(demo=True),self.root)
        self.assertEqual(len(r["sections"]),15)
        self.assertTrue(all(i["fact"] and i["counter"] and i["source"] for i in r["sections"]))
        self.assertEqual(len(r["variants"]),6)
        self.assertEqual(len(r["valuation"]["scenarios"]),3)
        self.assertEqual(len(r["cycle"]["history"]),2)
        self.assertEqual(r["cycle"]["stage"],"收缩")
        self.assertFalse(r["gates"]["passed"])
        self.assertEqual(list(self.root.iterdir()),[])

    def test_quality_raw_close_for_cost(self):
        batch = quality.parse(compare.DEMO.read_bytes())
        for x in batch["records"]:
            if x["kind"]=="bar" and x["id"]=="CORE":
                x["adjusted"] /= 2
        with patch.object(data,"select_version",return_value=("test",batch,[], "")), \
             patch.object(compare,"run",side_effect=ValueError("隔离测试")):
            r = dossier.run(self.root,dict(demo=True,cost=48.3697))
        self.assertAlmostEqual(r["price"],48.3697)
        self.assertAlmostEqual(r["position"]["pnl_pct"],0)

    def test_missing_financial_not_zero(self):
        s=data.prepare(self.root,dict(demo=True))
        for row in s["evidence"]:
            if row["kind"] in ("statement","estimate"):
                row.update(net_income=None,revenue=None,reason="未公布")
        v=research_lens.valuation(s,{},50)
        self.assertIsNone(v["value"])
        self.assertIsNone(v["eps"])
        self.assertEqual(v["quality"],"待核")

    def test_supply_incomparable_and_absent(self):
        s=data.prepare(self.root,dict(demo=True))
        for x in s["evidence"]:
            if x.get("product")=="DRAM" and x["date"]=="2026-05-31":
                x["spec"]="其他产品"
        self.assertEqual(research_lens.industry(s,{})["history"],[])

    def test_manual_losses_and_prices(self):
        r=dossier.run(self.root,dict(CASE,eps=-1,pe=20,forecast=2,cost=20,nav=10000,shares=300,
                                     cap_pct=20,risk_pct=2,overlap=0,used_risk=0,stop=20))
        self.assertEqual(r["valuation"]["value"],40)
        self.assertEqual(r["position"]["state"],"超预算")
        self.assertAlmostEqual(r["position"]["pnl_pct"],5)

    def test_missing_data_not_neutral(self):
        r=dossier.run(self.root,dict(CASE,stock_csv="",q="SK 海力士"))
        self.assertEqual((r["symbol"],r["currency"],r["gates"]["environment"]),("000660.KS","KRW","未知"))
        self.assertIsNone(r["price"])
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(CASE,stock_csv="",record=True))

    def test_csv_benchmark_requires_its_own_code_before_registration(self):
        files = ROOT/"examples"/"research"
        request = dict(CASE, q="AAA.US", day="2026-11-13", basis="raw",
                       stock_csv=(files/"AAA.US.csv").read_text("utf8"),
                       market_csv=(files/"MKT.US.csv").read_text("utf8"))
        for missing in ({}, {"benchmark":""}, {"benchmark":"   "}, {"benchmark":None}):
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "基准"):
                lab.handle("lab.study", dict(request, **missing, record=True, confirmed=True), self.root)
        self.assertFalse((self.root/"local"/"paper").exists())
        report = lab.handle("lab.study", dict(request, benchmark="MKT.US"), self.root)
        self.assertEqual(report["benchmark"], "MKT.US")
        self.assertEqual(report["checks"]["MKT.US"]["count"], 219)
        self.assertNotIn("SPY.US", report["checks"])
        tagged = "\n".join(line + (",symbol" if i == 0 else ",MKT.US")
                           for i,line in enumerate(request["market_csv"].splitlines()))
        for claimed in ("SPY.US", "MKT.US"):
            with self.subTest(claimed=claimed):
                candidate = dict(request, benchmark=claimed, market_csv=tagged)
                if claimed == "MKT.US":
                    self.assertTrue(data.prepare(self.root,candidate)["series"][1])
                else:
                    with self.assertRaisesRegex(ValueError, "文件内"):
                        data.prepare(self.root,candidate)
        single = data.prepare(self.root, dict(request, market_csv=""))
        self.assertFalse(single["series"][1])
        self.assertTrue(any("基准可用 0" in note for note in single["notes"]))

    def test_ambiguous_product_and_etf(self):
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(CASE,q="DRAM"))
        x=dossier.run(self.root,dict(CASE,q="DRAM.US",eps=1,asp=5,inventory=-20,volume=30))
        self.assertEqual(x["asset"],"etf")
        self.assertIsNone(x["cycle"]["revenue_change"])
        self.assertIsNone(x["valuation"]["eps"])

    def test_spoofing_and_unavailable_series(self):
        for prop in [dict(benchmark="SIM.US"),dict(benchmark="000660.KS"),dict(mode="live"),
                     dict(online=True,mode="live",q="000660.KS"),dict(strict=True),dict(asp="NaN"),
                     dict(day="2026-06-10",at="2026-06-10T15:59:00-04:00")]:
            with self.subTest(prop=prop),self.assertRaises(ValueError):
                dossier.run(self.root,dict(CASE,**prop))

    def test_dropped_old_close_outside_calendar(self):
        obj=dict(CASE,day="2017-01-03",stock_csv=CSV.replace("2026-06-10","2016-11-01"))
        r=dossier.run(self.root,obj)
        self.assertIsNone(r["price"])
        self.assertIn("2017-01-04",r["at"])

    def test_csv_auto_day_and_truncation(self):
        self.assertEqual(dossier.run(self.root,dict(CASE,day=""))["day"],"2026-06-10")
        x=dossier.run(self.root,dict(CASE,stock_csv=CSV+"2026-06-11,30,31,29,30,70000\n"))
        self.assertEqual(x["price"],21)
        self.assertEqual(x["revision"],dossier.run(self.root,CASE)["revision"])

    def test_bad_csv(self):
        for raw in (CSV+CSV.splitlines()[-1],CSV.replace(",22,",",1,"),CSV.replace(",21,",",nan,")):
            with self.assertRaises(ValueError):
                dossier.run(self.root,dict(CASE,stock_csv=raw))

    def test_does_not_replace_external_failure(self):
        with patch.object(data,"download",side_effect=OSError("未联网")) as fetch:
            r=dossier.run(self.root,dict(CASE,mode="live",online=True))
        self.assertEqual(fetch.call_count,2)
        self.assertIsNone(r["price"])
        self.assertTrue(any("采集失败" in note for note in r["notes"]))

    def test_private_registration_and_replay(self):
        with self.assertRaises(ValueError):
            lab.handle("lab.study",dict(CASE,record=True),self.root)
        a=dict(CASE,record=True,confirmed=True)
        r=lab.handle("lab.study",a,self.root)
        x=dict(demo=False,fingerprint=r["fingerprint"])
        frozen=lab.handle("lab.saved",x,self.root)
        self.assertEqual(frozen["sections"],r["sections"])
        self.assertEqual(quotes.digest({k:v for k,v in frozen.items() if k not in
                           ("fingerprint","recorded","markdown")}),r["fingerprint"])
        lab.handle("lab.study",a,self.root)
        book=lab.handle("lab.paper",dict(demo=False),self.root)
        self.assertEqual(book["count"],1)
        self.assertTrue(book["rows"][0]["has_research"])
        with self.assertRaises(ValueError):
            lab.handle("lab.saved",dict(x,demo=True),self.root)
        with self.assertRaises(ValueError):
            lab.handle("lab.study",dict(a,stop=9),self.root)

    def test_no_demo_approval(self):
        with self.assertRaises(ValueError):
            lab.handle("lab.automatic",dict(demo=True,confirmed=True,enabled=True),self.root)
        self.assertFalse(lab.handle("lab.paper",dict(demo=False),self.root)["automatic"]["enabled"])

    def test_history_and_method(self):
        res=lab.handle("lab.history",dict(demo=True),self.root)
        self.assertEqual(set(res["markets"]["US"]["test"]["groups"]),set("ABCDEFGHI"))
        self.assertNotIn("pool",res["markets"]["US"])
        lesson=lab.handle("lab.method",dict(demo=True,term="曼城",day="2025-06-30"),self.root)
        self.assertTrue(lesson["mentions"])
        self.assertTrue(all(x["cut"]<="20250630" for x in lesson["mentions"]))

    def test_public_page_order(self):
        page=(ROOT/"README.md").read_text("utf8")
        self.assertEqual([x for x in page.splitlines() if x.startswith("## ")],
             ["## 三种使用方式","## 可以研究哪些问题","## 复盘示例 · 跟踪一条买点信号",
              "## 怎样看待这些结论","## 使用与维护"])


if __name__=="__main__":
    unittest.main()
