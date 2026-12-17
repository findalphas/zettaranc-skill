"""发行人披露、时点、交易单位、计划确认与研究页面边界。"""
import csv
from datetime import date, datetime, timezone
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

import dossier
import hk_reference
import paper
import paper_lots
import public_facts as facts
import quotes
import research_inputs
import study_evidence

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tools.desk import lab

CSV = "date,open,high,low,close,volume\n2026-06-11,100,102,95,100,100\n"
ETF = ("Date,Account,StockTicker,SecurityName,Weightings\n"
       "06/10/2026,DRAM,000660 KS,SK Hynix,22%\n"
       "06/10/2026,DRAM,SKHY,SK Hynix,1%\n"
       "06/10/2026,DRAM,6450267 TRS X,SK Hynix SWAP,6%\n"
       "06/10/2026,DRAM,MU,Micron,-1%\n"
       "06/10/2026,DRAM,595112103 TRS A,Micron SWAP,41%\n"
       "06/10/2026,DRAM,Other,residual,31%\n"
       "06/12/2026,OTHER,MU,Micron,99%\n")
BASE = dict(q="SIM.US",demo=False,day="2026-06-11",stock_csv=CSV)


def hk_file(header="Board Lot", day="11/06/2026"):
    xml = f"""<worksheet xmlns="urn:example"><sheetData>
    <row><c r="A2"><v>Updated as at {day}</v></c></row>
    <row><c r="A3"><v>Stock Code</v></c><c r="C3"><v>Category</v></c><c r="E3"><v>{header}</v></c></row>
    <row><c r="A4"><v>00700</v></c><c r="C4"><v>Equity</v></c><c r="E4"><v>100</v></c></row>
    <row><c r="A5"><v>02800</v></c><c r="D5"><v>Exchange Traded Funds</v></c><c r="E5"><v>500</v></c></row>
    <row><c r="A6"><v>02347</v></c><c r="C6"><v>Other</v></c><c r="E6"><v>100</v></c></row>
    </sheetData></worksheet>"""
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", xml)
    return blob.getvalue()


class IssuerTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.net=patch.object(quotes,"fetch",side_effect=AssertionError("未授权联网"))
        self.net.start()
        self.addCleanup(self.net.stop)

    def test_objects_and_no_signal(self):
        sk,apple,etf = [dossier.run(self.root,dict(BASE,q=q,stock_csv=""))
                        for q in ("SK 海力士","AAPL.US","DRAM.US")]
        self.assertTrue(all(not r["gates"]["passed"] and r["price"] is None for r in (sk,apple,etf)))
        self.assertEqual(sk["mentions"]["term"],"海力士")
        self.assertEqual(apple["mentions"]["term"],"苹果")
        self.assertFalse(etf["mentions"]["items"])
        self.assertEqual(len({r["evidence_id"] for r in (sk,apple,etf)}),3)
        self.assertNotEqual(sk["references"],etf["references"])
        self.assertIn("52,576.30",sk["markdown"])
        self.assertNotIn("104,615.50",sk["markdown"])
        self.assertIn("27.17%",etf["markdown"])
        self.assertIn("公司 PE 与单一每股盈利不适用基金",etf["markdown"])
        self.assertFalse(list(self.root.iterdir()))

    def test_wrong_issuer_type(self):
        for q in ("MU.US","000660.KS","AAPL.US"):
            with self.assertRaisesRegex(ValueError,"发行人资料冲突"):
                dossier.run(self.root,dict(BASE,q=q,asset="etf",stock_csv=""))

    def test_cutoffs(self):
        cards=json.loads(facts.DATA.read_text("utf8"))
        self.assertEqual(len({(i["symbol"],i["period"]) for i in cards}),len(cards))
        for i in cards:
            facts.safe(i["symbol"],i["url"])
            d=dict(symbol=i["symbol"],strict=False,day="2020-07-09")
            self.assertFalse(facts.visible(i,d))
            if i["published"]:
                self.assertFalse(facts.visible(i,dict(d,day=i["published"])))
            self.assertFalse(facts.visible(i,dict(d,day="2026-12-20",strict=True,at="2026-12-10T00:00:00Z")))
            self.assertEqual(facts.visible(i,dict(d,day="2026-12-20",strict=True,at="2026-12-20T00:00:00Z")),
                             bool(i["published"]))

    def test_demo_and_strict_offline(self):
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(demo=True,check_public=True))
        with self.assertRaises(ValueError):
            facts.evidence(dict(symbol="MU.US",strict=True,demo=False,day="2026-10-30",
                                at="2026-10-30T12:00:00Z"),True)
        self.assertFalse(dossier.run(self.root,dict(demo=True))["disclosures"]["items"])

    def test_fund_weight_and_issuer_identity(self):
        x=facts.holdings(ETF.encode())
        self.assertEqual(x["period"],"2026-06-10")
        self.assertEqual(x["components"]["000660.KS"],dict(direct=23,swap=6,combined=29))
        self.assertEqual(x["components"]["MU.US"]["combined"],40)
        self.assertEqual(x["selected"],69)
        for wrong in ("Micron,BAD%", "Micron,500%", "Other,-1%", "Micron,NaN%"):
            with self.assertRaises(ValueError):
                facts.holdings(ETF.replace("Micron,-1%",wrong).encode())

    def test_fund_label_conflicts(self):
        for raw in (ETF.replace("06/10/2026","06/09/2026",1),ETF.replace("Other,residual","MU,Micron")):
            with self.assertRaises(ValueError):
                facts.holdings(raw.encode())
        with patch.object(facts,"fetch",return_value=ETF.encode()):
            with self.assertRaises(ValueError):
                facts.latest_fund(date(2026,6,9))

    def test_issuer_restatement(self):
        with patch.object(facts,"fetch",return_value=b"<html>unrelated document</html>"):
            x=dossier.run(self.root,dict(BASE,q="MU.US",day="2026-10-15",stock_csv="",check_public=True))
        self.assertIn("联网复核失败",x["markdown"])
        self.assertIn("实际差额 +2.14",x["markdown"])
        self.assertIn("investors.micron.com",x["markdown"])

    def test_release_table_and_date(self):
        b=b"SK hynix Seoul, July 1, 2025 Billion KRW Revenues 1,000 999 0% Operating Profit 201 100 Net Income 100 50"
        self.assertEqual(facts.parse_release("000660.KS",b,"2025-07-01")["operating"],201)
        for bad in (b.replace(b"July",b"May"),b.replace(b"KRW",b"USD"),b.replace(b"Net Income",b"Cash Flow")):
            with self.assertRaises(ValueError):
                facts.parse_release("000660.KS",bad,"2025-07-01")
        with self.assertRaises(ValueError):
            facts.safe("MU.US","https://investors.micron.com.example.org/news")

    def test_joint_sensitivity(self):
        params=dict(base_sales=100,base_cost=50,period_expense=10,tax_rate=25,share_count=10,pe=12,
                    price_change=-20,bits_change=25,unit_cost_change=-20,share_change=20,pe_change=-25)
        before,after=dossier.run(self.root,dict(BASE,**params))["stress"]["rows"]
        self.assertEqual((before["eps"],before["value"]),(3,36))
        self.assertEqual((after["sales"],after["cost"],after["eps"],after["value"]),(100,50,2.5,22.5))
        zero=study_evidence.stress({"asset":"stock"},dict(params,price_change=-100),100)["rows"][-1]
        self.assertIsNone(zero["value"])
        self.assertIsNone(zero["break_even_asp_pct"])
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(BASE,q="DRAM.US",**params))
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(BASE,share_change=-100))
        self.assertIn("unit_cost_change",dossier.run(self.root,dict(BASE,bits_change=2))["stress"]["missing"])

    def test_hk_issuer_import(self):
        x=hk_reference.convert(hk_file())
        self.assertEqual(x["count"],2)
        lab.handle("lab.lots",dict(demo=False,csv=x["csv"],confirmed=True),self.root)
        table=paper_lots.load(self.root/"local"/"paper")
        self.assertEqual(paper_lots.resolve(table,"2800.HK","2026-06-11")["lot"],500)
        for d in ["2026-06-10","2026-06-12"]:
            self.assertIsNone(paper_lots.resolve(table,"0700.HK",d))

    def test_reject_hk_invalid(self):
        for v in (b"missing",hk_file("Price")):
            with self.assertRaises(ValueError):
                hk_reference.convert(v)
        for action in ("lab.lots","lab.hkex"):
            for opts in (dict(demo=True,confirmed=True),dict(demo=False,confirmed=False)):
                with self.assertRaises(ValueError):
                    lab.handle(action,opts,self.root)

    def test_korea_authorization(self):
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(BASE,q="000660.KS",mode="kr_public"))
        with self.assertRaises(ValueError):
            dossier.run(self.root,dict(BASE,mode="kr_public",online=True))
        response=dict(meta=dict(symbol="000660.KS",exchangeTimezoneName="Asia/Seoul",currency="KRW",
                                instrumentType="EQUITY"),timestamp=[int(datetime(2026,6,11,1,tzinfo=timezone.utc).timestamp())],
                      indicators=dict(quote=[dict(open=[10],high=[12],low=[10],close=[11],volume=[12])]))
        with patch.object(quotes,"fetch",return_value=json.dumps(dict(chart=dict(result=[response]))).encode()):
            x=dossier.run(self.root,dict(BASE,q="000660.KS",mode="kr_public",online=True))
        self.assertEqual(x["price"],11)
        self.assertEqual(quotes.AUTOMATIC_LIVE.get(),"")

    def test_product_cutoff(self):
        sample=dict(BASE,q="MU.US",product="DRAM",stock_csv="")
        self.assertFalse(dossier.run(self.root,dict(sample,day="2026-10-09"))["product_record"])
        seen=dossier.run(self.root,dict(sample,day="2026-10-12"))
        self.assertIn("252%",seen["markdown"])
        self.assertNotIn("274%",seen["markdown"])
        self.assertIsNone(dossier.run(self.root,dict(sample,q="DRAM.US",day="2026-10-12"))["product_record"])

    def test_confirm_original_budget(self):
        original=dossier.run(self.root,BASE)
        with self.assertRaisesRegex(ValueError,"重新预览"):
            lab.handle("lab.study",dict(BASE,record=True,confirmed=True,plan_id=original["plan_id"],nav=3500),self.root)
        self.assertEqual(paper.summary(self.root/"local"/"paper")["count"],0)
        registered=lab.handle("lab.study",dict(BASE,record=True,confirmed=True,plan_id=original["plan_id"]),self.root)
        self.assertEqual(registered["plan_id"],original["plan_id"])
        self.assertIn("独立标准资金",registered["registration"])

    def test_method_evidence(self):
        response=lab.handle("lab.method",dict(demo=True,term="阿里",day="2026-06-11"),self.root)
        self.assertTrue(response["pool"]["rows"])
        self.assertIn("淘汰",response["markdown"])


if __name__=="__main__":
    unittest.main()
