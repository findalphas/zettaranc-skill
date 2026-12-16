"""只用临时目录和模拟数据复核工作台持仓及样本外检验。"""
from datetime import date
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE),str(BASE/"zettaranc-research"/"scripts")]

import portfolio
import study
from test_market import sample
from tools.desk import archive, pools, research


DAY="2026-12-11"
LEDGER="""日期,类型,编号,币种,金额,代码,仓别,价格口径,股数,价格,费用,买入编号,防线,观察日,每股退出费,风险预算,产业链
2026-12-01,入金,D,USD,5000,,,,,,,,,,,,
2026-12-02,买入,B,USD,,AAA.US,底仓,原价,100,19,1,,15,,0.1,500,演示
2026-12-03,买入,T,USD,,AAA.US,动态仓,原价,50,20,1,,18,3,0.1,100,演示
2026-12-04,卖出,S,USD,,,,,20,19,1,T,,,,,
"""
STATEMENT=dict(date=DAY,cash={"USD":"2477"},shares={"AAA.US":130})


class ResearchTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.local=self.root/"local"
        stop=patch("urllib.request.urlopen",side_effect=AssertionError("禁止联网"))
        stop.start()
        self.addCleanup(stop.stop)

    def call(self,kind,**params):
        params.setdefault("demo",False)
        return research.handle("research."+kind,params,self.root)

    def preview(self,**params):
        return self.call("account",**dict(dict(day=DAY,ledger=LEDGER,statement=json.dumps(STATEMENT)),**params))

    def save(self,**params):
        receipt=self.preview(**params)["receipt"]
        return self.preview(save=receipt,**params)

    def prices(self):
        pool=pools.handle("pool.save",dict(demo=False,basis="raw",name="离线",text="AAA.US,SPY.US"),self.root)["pool"]
        def series(symbol):
            rows=sample(symbol,None,date.fromisoformat(DAY))["bars"]
            text="date,open,high,low,close,volume\n"
            text+="".join(",".join(map(str,r[:6]))+"\n" for r in rows)
            return dict(symbol=symbol,text=text)
        pools.handle("pool.bars",dict(demo=False,id=pool["id"],revision=pool["revision"],
                     series=[series("AAA.US"),series("SPY.US")]),self.root)
        return pool["id"]

    def test_demo_account_agrees_with_cli(self):
        result=self.call("account",demo=True,day="2026-06-12")["report"]
        demo=portfolio.DEMO
        cli=portfolio.evaluate(portfolio.read(demo/"ledger.json"),"2026-06-12",
                               demo/"manifest.json",portfolio.read(demo/"statement.json"),demo=True)
        self.assertEqual(result,json.loads(portfolio.serialize(cli)))
        self.assertEqual(result["reconciliation"]["status"],"matched")
        self.assertFalse(self.local.exists())

    def test_demo_cutoff(self):
        view=self.call("account",demo=True,day="2026-06-08")["report"]
        self.assertEqual(view["reconciliation"]["status"],"unchecked")
        self.assertTrue(all(j["date"]<="2026-06-08" for j in view["journal"]))
        with self.assertRaises(ValueError):
            self.call("account",demo=True,day=DAY,save=True)
        self.assertFalse(self.local.exists())

    def test_chinese_csv_with_limits(self):
        result=self.preview(limits='{"USD":{"budget":"250"}}')["report"]
        self.assertEqual(result["reconciliation"]["status"],"matched")
        self.assertEqual(result["currencies"]["USD"]["limits"]["budget"],"250")
        self.assertEqual(result["lots"][1]["shares"],30)
        self.assertIsNone(result["currencies"]["USD"]["nav"])
        self.assertEqual(result["lots"][0]["unit_cost"],"19.01")
        self.assertFalse(self.local.exists())

    def test_mismatch_and_unchecked(self):
        result=self.preview(statement=json.dumps(dict(STATEMENT,shares={})))["report"]
        self.assertEqual(result["reconciliation"]["status"],"mismatch")
        self.assertEqual(result["reconciliation"]["differences"][0]["difference"],130)
        self.assertEqual(self.preview(statement="")["report"]["reconciliation"]["status"],"unchecked")
        with self.assertRaises(ValueError):
            self.preview(statement="{}")

    def test_json_tsv_and_input_validation(self):
        json_text=json.dumps(research._ledger(LEDGER))
        self.assertEqual(self.preview(ledger=json_text),self.preview(ledger="\ufeff"+LEDGER.replace(",","\t")))
        for text in ("",LEDGER.replace("19,1","19,-1"),LEDGER.replace("0.1,500","0.1,500,多"),
                     json_text[:-1]+',"account":"私人字段"}',LEDGER.replace("卖出,S","卖出,B"),
                     '{"events":[],"events":[]}',LEDGER.replace("类型","编号")):
            with self.subTest(text=text[:10]),self.assertRaises(ValueError):
                self.preview(ledger=text)
        self.assertFalse(self.local.exists())

    def test_preview_receipt_covers_content_and_statement(self):
        token=self.preview()["receipt"]
        for args in (dict(statement=""),dict(ledger=LEDGER.replace("5000","5001")),dict(limits='{"USD":{"budget":"0"}}')):
            with self.assertRaises(ValueError):
                self.preview(save=token,**args)
        self.assertFalse(self.local.exists())

    def test_non_destructive_reload_and_config(self):
        first,second=self.save(),self.save()
        self.assertNotEqual(first["id"],second["id"])
        self.assertEqual(len(self.call("accounts")["accounts"]),2)
        self.assertEqual(self.call("accounts",demo=True)["accounts"],[])
        self.assertEqual(self.call("load",id=first["id"])["report"],first["report"])
        self.assertIn("statement",research.account_config(self.root,first["id"],DAY))
        with self.assertRaises(ValueError):
            research.account_config(self.root,first["id"],"2026-12-12")
        with self.assertRaises(ValueError):
            self.call("load",demo=True,id=first["id"])

    def test_damaged_ledger_and_path_rejected(self):
        uid=self.save()["id"]
        config=research.account_config(self.root,uid,DAY)
        Path(config["ledger"]).write_bytes(b"{}")
        for ref in (uid, "../"+uid,"",None):
            with self.assertRaises(ValueError):
                self.call("load",id=ref)

    def test_personal_pool_to_report_to_holdings(self):
        key=self.prices()
        account=self.save(source="pool",pool=key)
        self.assertIsNotNone(account["report"]["lots"][0]["close"])
        out=self.local/"workbench"/"reports"/"test"
        pools.generate(self.root,key,DAY,out,"csv",account["id"])
        report=portfolio.read(out/DAY/"report.json")
        self.assertEqual(report["portfolio"]["events_sha256"],account["report"]["events_sha256"])
        aid=next(archive.locations(self.root,False))[0]
        result=self.preview(source="archive",archive=aid)
        self.assertEqual(result["report"]["currencies"],account["report"]["currencies"])

    def test_study_teaching_matches_cli_and_isolated(self):
        result=self.call("study",demo=True,confirmed=True)
        cli=study.demo(self.root/"comparison")
        self.assertEqual(result["stats"],json.loads(json.dumps(cli)))
        self.assertTrue(any((r["net"] or 0)<0 for r in result["examples"]))
        self.assertTrue(any(r["status"]!="filled" for r in result["examples"]))
        self.assertEqual(result,self.call("result",id=result["id"],demo=True))
        self.assertFalse(self.call("options")["studies"])
        with self.assertRaises(ValueError):
            self.call("result",id=result["id"])

    def test_plan_and_confirmation_required(self):
        with self.assertRaises(ValueError):
            self.call("study",demo=True)
        for plan in (dict(start=DAY),dict(horizon=1),dict(min_trades=1),dict(manifest="../文件"),
                     dict(fee_bps=-2),dict(test_start="2027-02-01",end="2027-03-01")):
            with self.subTest(plan=plan),self.assertRaises(ValueError):
                self.call("study",demo=True,confirmed=True,plan=plan)
        self.assertEqual(self.call("options",demo=True)["studies"],[])

    def test_study_personal_pool_and_frozen_report(self):
        key=self.prices()
        params=dict(plan=dict(end=DAY,horizon=10,fee_bps=6),confirmed=True)
        first=self.call("study",source="pool",pool=key,**params)
        self.assertEqual(first["plan"]["fee_bps"],6)
        self.assertEqual(first["stats"]["coverage"][0]["id"],"AAA.US")
        out=self.local/"workbench"/"reports"/"test"
        pools.generate(self.root,key,DAY,out,"csv")
        aid=next(archive.locations(self.root,False))[0]
        second=self.call("study",source="archive",archive=aid,day=DAY,**params)
        self.assertEqual(first["stats"]["primary"],second["stats"]["primary"])
        self.assertEqual(len(self.call("options")["studies"]),2)
        with self.assertRaises(ValueError):
            self.call("study",source="archive",archive="demo",day=DAY,**params)
        with self.assertRaises(ValueError):
            self.call("study",source="archive",archive=aid,day=DAY,plan=dict(end="2026-12-12"),confirmed=True)

    def test_invalid_study_identifiers(self):
        for key in ("../secret", "demo", [], None):
            with self.assertRaises(ValueError):
                self.call("result",id=key)
            with self.assertRaises(ValueError):
                self.call("study",source="pool",pool=key,confirmed=True)


if __name__=="__main__":
    unittest.main()
