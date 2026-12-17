"""V2 最终复核。阻止日历污染、缺失收益、空仓与风险控制口径漂移。"""
from datetime import date, timedelta
from pathlib import Path
import json
import unittest

import selection_timing as model
import selection_report as view
import selection_calendar as timeline
import selection_controls as controls

ROOT=Path(__file__).resolve().parents[2]


class Calendar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo=model.panels.demo()
        cls.base=cls.run_demo(cls.demo["prices"])

    @classmethod
    def run_demo(cls,rows):
        args=model.csv_data(rows,cls.demo["pool"],cls.demo["end"])
        return model.experiment(*args,cls.demo["start"],cls.demo["end"],pressure=False)

    def test_late_weekend_cannot_change_warmup_or_orders(self):
        extra=dict(self.demo["prices"][0],symbol="CCC.US",date="2024-05-11",known_on="2027-01-01")
        r=self.run_demo(self.demo["prices"]+[extra])
        self.assertEqual(r["calendar"]["late"],1)
        self.assertEqual((r["sessions"],r["groups"]["A"]["priced"],r["groups"]["D"]["priced"]),(310,578,5))
        for k in ("groups","selection","diagnostic"):
            self.assertEqual(r[k],self.base[k])

    def test_unexpected_date_and_duplicate_archived_dates(self):
        extra=dict(self.demo["prices"][0],symbol="AAA.US",date="2024-05-11")
        r=self.run_demo(self.demo["prices"]+[extra])
        self.assertEqual(r["calendar"]["off_calendar"],1)
        self.assertEqual(r["selection"],self.base["selection"])
        with self.assertRaisesRegex(ValueError,"原基准日期"):
            timeline.archive("US",["2013-06-03","2013-06-03","2017-11-10"])

    def test_missing_entire_ordinary_session_blocks(self):
        with self.assertRaisesRegex(ValueError,"2024-06-05"):
            self.run_demo([x for x in self.demo["prices"] if x["date"]!="2024-06-05"])

    def test_all_series_late_and_late_individual(self):
        rows=[dict(x,known_on="2024-06-06") if x["date"]=="2024-06-05" else x for x in self.demo["prices"]]
        with self.assertRaisesRegex(ValueError,"2024-06-05"):
            self.run_demo(rows)
        rows=[dict(x,known_on="2024-06-06") if x["date"]=="2024-06-05" and x["symbol"]=="AAA.US"
              else x for x in self.demo["prices"]]
        result=self.run_demo(rows)
        self.assertEqual(result["sessions"],310)
        self.assertGreater(result["groups"]["D"]["reasons"]["gap"],0)
        self.assertIsNone(result["groups"]["D"]["net"])

    def test_market_calendar_and_legitimate_holiday(self):
        series={"MKT.US":{"2025-07-03":{},"2025-07-07":{}}}
        args=("US","MKT.US",series,"2025-07-04","2025-07-07",None,None,"")
        days,_=timeline.timeline(*args)
        self.assertEqual(days,["2025-07-03","2025-07-07"])
        series["MKT.US"]["2025-07-01"]={}
        with self.assertRaisesRegex(ValueError,"2025-07-02"):
            timeline.timeline(*args)

    def test_personal_csv_runs_on_exchange_sessions_and_rejects_silent_gap(self):
        # 同样的教学价格搬到真实市场日序，走个人 CSV 导入路径。
        import io
        import csv
        def encode(rows):
            f=io.StringIO()
            fields=sorted({k for x in rows for k in x})
            w=csv.DictWriter(f,fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
            return f.getvalue()
        sample=self.demo
        days=timeline.dates("US","2025-01-01","2026-12-01",{})
        original=sorted({x["date"] for x in sample["prices"]})
        mapping=dict(zip(original,days))
        pool=[dict(row,source="教学日期映射",since=mapping[row["since"]],known_on=mapping[row["known_on"]])
              for row in sample["pool"]]
        prices=[dict(row,date=mapping[row["date"]]) for row in sample["prices"]]
        payload=dict(demo=False,prices=encode(prices),pool=encode(pool),source="年度日序演练",
                     basis="raw",start=mapping[sample["start"]],end=mapping[sample["end"]])
        result=view.custom(payload)
        self.assertEqual(result["calendar"]["source"],"交易日历")
        self.assertEqual(result["groups"]["D"]["priced"],5)
        weekend=dict(prices[0],date="2025-07-05",symbol="CCC.US",known_on="2028-01-01")
        changed=view.custom(dict(payload,prices=encode(prices+[weekend])))
        self.assertEqual(changed["selection"],result["selection"])
        self.assertEqual(changed["groups"],result["groups"])
        with self.assertRaisesRegex(ValueError,days[117]):
            view.custom(dict(payload,prices=encode([x for x in prices if x["date"]!=days[117]])))

    def test_missing_year_requires_full_calendar(self):
        series={"MKT.US":{"2024-05-03":{},"2024-05-07":{}}}
        args=("US","MKT.US",series,"2024-05-06","2024-05-07",None,None)
        with self.assertRaisesRegex(ValueError,"缺 2024"):
            timeline.timeline(*args,"")
        header="date,open,available,source\n"
        with self.assertRaisesRegex(ValueError,"全年"):
            timeline.timeline(*args,header+"2024-01-01,,,https://example.org/schedule")
        csv=header
        for i in range(366):
            d=str(date(2024,1,1)+timedelta(days=i))
            times=f"{d}T09:30:00-04:00,{d}T17:00:00-04:00" if d in series["MKT.US"] else ","
            csv+=f"{d},{times},https://example.org/schedule\n"
        days,proof=timeline.timeline(*args,csv)
        self.assertEqual(days,list(series["MKT.US"]))
        self.assertEqual(len(proof["custom_sha256"]),64)


class Matching(unittest.TestCase):
    def test_equal_budget_tie_break_and_no_reuse(self):
        row=dict(sector="X",selected=True,vol=1.4,last=100,b1=True)
        group={"A":row,"B":row,"C":row}
        for name in ("D","E"):
            group[name]=dict(row,last=50,b1=False,selected=False)
        group["F"]=dict(row,b1=False,sector="Y")
        group["G"]=dict(row,b1=False,vol=2.1)
        group["H"]=dict(row,b1=False,selected=None)
        result=controls.peers(group,{"H":[(k,.2,95) for k in "ABC"]})
        self.assertEqual(result,[(("A",.2,95),("D",.2,47.5)),(("B",.2,95),("E",.2,47.5))])

    def test_no_substitution_if_match_later_fails(self):
        days=list(range(22))
        legs={d:[] for d in days}
        legs[0]=[(("A",.25,9.8),("P",.25,19.6))]
        d=controls.Diagnostic(dict(days=days,controls=legs))
        def price(symbol,line):
            if symbol=="P":
                return "gap",None,None
            return "done",([1.1]*21,20,-.01),[1.]*21
        for i in days:
            d.add(i,i,{k:True for k in "ABCD"},price,[1.]*21,None)
        self.assertEqual(d.policy.finish()["priced"],1)
        self.assertEqual(d.simple.finish()["pending"],1)
        self.assertIsNone(d.simple.finish()["net"])
        self.assertEqual(d.simple.deltas,[None])


class Published(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=view.current(ROOT,True)

    def test_supplement_preserves_old_numbers(self):
        baseline=view.published(ROOT)
        self.assertEqual(self.data["original"],baseline["sha256"])
        self.assertEqual(self.data["sha256"],model.stamp({k:v for k,v in self.data.items() if k!="sha256"}))
        for key,m in baseline["experiments"].items():
            for a,b in zip(m["parts"],self.data["experiments"][key]["parts"]):
                self.assertEqual(a,{k:v for k,v in b.items() if k not in ("diagnostic","calendar")})

    def test_counts_and_risk_control_coverage(self):
        c=self.data["coverage"]
        self.assertEqual((c["parts"],c["complete"],c["comparable"],c["matched_days"]),(8,0,264685,10))
        self.assertEqual([c["groups"][k]["priced"] for k in "DFIJ"],[123,34,4,2])
        probes=[p["diagnostic"]["risk"] for m in self.data["experiments"].values() for p in m["parts"]]
        self.assertEqual(sum(row["comparison"]["days"] for row in probes),25)
        self.assertEqual(sum(row["policy"]["orders"] for row in probes),31)
        self.assertEqual(sum(row["unmatched"] for row in probes),3)

    def test_no_opportunity_and_flat_days(self):
        p=self.data["experiments"]["US"]["parts"][1]
        old=p["differences"]["interaction"]
        result=p["diagnostic"]
        on=result["opportunities"]["interaction"]
        self.assertEqual((old["days"],result["reasons"]["no_comparable"],on["days"]),(439,197,242))
        self.assertAlmostEqual(old["mean"],-.4058,places=4)
        self.assertAlmostEqual(on["mean"],-.7362,places=4)
        self.assertEqual(result["opportunities"]["D-B"]["days"],252)

    def test_insufficient_trades_dont_create_evidence(self):
        empty=self.data["experiments"]["CN"]["parts"][0]
        self.assertIsNone(empty["diagnostic"]["opportunities"]["interaction"]["mean"])
        self.assertIsNone(empty["diagnostic"]["risk"]["policy"]["net"])
        corrupt=json.loads(json.dumps(empty))
        corrupt["diagnostic"]["reasons"]["waiting"]+=1
        with self.assertRaisesRegex(ValueError,"归类"):
            controls.validate(corrupt)


if __name__=="__main__":
    unittest.main()
