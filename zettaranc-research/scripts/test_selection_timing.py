"""四组起点、信息截断、资金占用、窗口及事后证据。"""
from datetime import date, timedelta
from pathlib import Path
import unittest

import selection_timing as f
import selection_book as book
import selection_sources as source
import selection_report as page

ROOT=Path(__file__).resolve().parents[2]


def fixture(n=22):
    days=[str(date(2025,1,1)+timedelta(days=i)) for i in range(n)]
    quotes={d:dict(o=100,h=105,l=94,c=100,status="open") for d in days}
    return days,quotes


class Cohort(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=f.panels.demo()
        cls.sample=page.custom(dict(demo=True))

    def calc(self,panel,detail=None):
        w=f.csv_data(panel["prices"],panel["pool"],panel["end"])
        return f.experiment(*w,panel["start"],panel["end"],detail=detail,pressure=False)

    def test_all_arms_and_counts(self):
        r=self.sample
        self.assertEqual(set(r["groups"]),set("ABCDEFGHIJKLMU"))
        self.assertEqual(r["candidates"],sum(r["reasons"].values()))
        self.assertEqual(r["groups"]["A"]["priced"],578)
        self.assertEqual(r["groups"]["D"]["priced"],5)
        self.assertEqual(set(r["differences"]),set(book.PAIRS)|{"interaction"})

    def test_export_includes_exclusions_and_immature_orders(self):
        events=[]
        r=self.calc(self.d,events.append)
        self.assertEqual(sum(x["kind"]=="candidate" for x in events),r["candidates"])
        self.assertTrue(any(x.get("outcome")=="young" for x in events))
        self.assertTrue(any(not x["orders"] for x in events if x["kind"]=="candidate"))

    def test_late_delisting_restricts_fill_not_selection(self):
        d=self.d
        late=dict(d["pool"][0],since=d["start"],known_on="2028-01-01",decision="delist")
        report=self.calc(dict(d,pool=d["pool"]+[late]))
        self.assertEqual(report["selection"],self.sample["selection"])
        self.assertEqual(report["groups"]["D"]["reasons"]["delist"],5)
        self.assertIsNone(report["groups"]["D"]["net"])

    def test_delisting_known_and_effective(self):
        d=self.d
        known=dict(d["pool"][0],since=d["start"],known_on=d["start"],decision="delist")
        report=self.calc(dict(d,pool=d["pool"]+[known]))
        self.assertEqual(report["groups"]["D"]["orders"],0)
        self.assertEqual(report["reasons"]["已退出"]-self.sample["reasons"].get("已退出",0),report["sessions"])

    def test_unrelated_calendar_has_no_effect(self):
        d=self.d
        foreign=dict(d["prices"][0],symbol="ZZZ.US",date="2024-05-11")
        x=self.calc(dict(d,prices=d["prices"]+[foreign]))
        self.assertEqual(x["groups"],self.sample["groups"])
        self.assertEqual(x["selection"],self.sample["selection"])

    def test_finance_restatement_and_flash(self):
        early=dict(symbol="x",period="2025-03-31",known="2025-04-01",profit=2,sales_growth=2,
                   income_growth=2,roe=4,sector="s",flash=True)
        later=dict(early,known="2025-05-02",profit=-1,flash=False)
        at=f.financials([later,early],"CN")
        self.assertIsNone(at("x","2025-04-01",1)[0])
        self.assertTrue(at("x","2025-05-02",1)[0])
        self.assertFalse(at("x","2025-05-03",1)[0])
        self.assertIsNone(at("x","2025-12-01",1)[0])

    def test_tw_ratio_and_expiry(self):
        at=f.financials([dict(symbol="x",period="2025-04-03",known="2025-04-03",pe=25,pb=2)],"TW")
        self.assertTrue(at("x","2025-04-04",10)[0])
        self.assertIsNone(at("x","2025-06-01",10)[0])
        with self.assertRaises(ValueError):
            list(source.observations("TW","2025-04-03",["x"],b"{}"))
        with self.assertRaises(ValueError):
            source.value("NaN")

    def test_thresholds_precomputed_with_same_cost(self):
        r=self.sample
        other=page.custom(dict(demo=True,cost=30))
        self.assertEqual(r["selection"],other["selection"])
        for k,p in r["pressure"].items():
            self.assertEqual(p["net"],other["groups"][k]["net"])

    def test_strict_mode_and_unknown_fills(self):
        d,q=fixture()
        q[d[0]]["status"]=""
        self.assertEqual(book.legs(q,d[:21],None,0,0,True,None)[0],"unknown")
        q[d[0]]["status"]="limit_up"
        self.assertEqual(book.legs(q,d[:21],None,0,0,False,None)[0],"blocked")
        self.assertEqual(book.legs(q,d[:18],None,0,0,True,None)[0],"young")

    def test_open_after_stop_and_suspended_exit(self):
        d,q=fixture()
        q[d[4]]["c"]=94
        q[d[5]]["o"]=91
        code,(levels,n,worst)=book.legs(q,d[:21],95,0,0,True,None)
        self.assertEqual((code,n),("done",5))
        self.assertAlmostEqual(levels[-1],.91)
        self.assertAlmostEqual(worst,-.09)
        q[d[5]]["status"]="limit_down"
        self.assertEqual(book.legs(q,d[:21],95,0,0,True,None)[0],"blocked")

    def test_intrawindow_loss_not_hidden_by_flat_exit(self):
        d,q=fixture()
        q[d[6]]["c"]=q[d[6]]["l"]=70
        account=book.Account(d)
        def price(*args):
            return (*book.legs(q,d[1:],None,0,0,True,None),[1.]*21)
        account.add(0,[("s",1,None)],price,[1.]*21)
        result=account.finish()
        self.assertAlmostEqual(result["net"],0)
        self.assertAlmostEqual(result["drawdown"],-30/21)
        self.assertAlmostEqual(result["worst"],-30)
        self.assertAlmostEqual(result["turnover"],2/21)

    def test_unknown_never_earns_cash(self):
        d,q=fixture()
        a=book.Account(d)
        a.add(0,[("x",1,None)],lambda *_:("gap",None,None),None)
        self.assertIsNone(a.finish()["net"])
        self.assertIsNone(book.Account(d).finish()["net"])
        self.assertEqual(a.finish()["pending"],1)

    def test_guide_experiment(self):
        src=ROOT/"examples"/"backtest"
        result=page.custom(dict(demo=False,pool=(src/"pool.csv").read_text("utf8"),
            prices=(src/"prices.csv").read_text("utf8"),source="教学",start="2024-05-06",end="2025-07-11",basis="raw"))
        self.assertEqual(result["groups"],self.sample["groups"])

    def test_prevent_invalid_import(self):
        for args in (dict(demo=False),dict(demo=True,cost=float("inf")),dict(demo=True,tax=-3)):
            with self.assertRaises(ValueError):
                page.custom(args)

    def test_old_windows_and_new_ledger(self):
        a=page.published(ROOT,True)
        x=a["review"]
        self.assertEqual((x["n"],x["outcomes"]["priced"],x["losses"],x["wins"]),(1326,995,528,414))
        t=x["total"]
        self.assertEqual((t["days"],t["wins"],t["signals"],t["others"]),(242,110,367,3098))
        self.assertAlmostEqual(t["mean"],-.71954548635)
        self.assertEqual(a["experiments"]["CN"]["parts"][0]["groups"]["D"]["priced"],0)
        self.assertIsNone(a["experiments"]["CN"]["parts"][0]["differences"]["interaction"]["mean"])
        a["experiments"]["US"]["parts"][1]["candidates"]+=1
        with self.assertRaises(ValueError):
            page.validate(a)


if __name__=="__main__":
    unittest.main()
