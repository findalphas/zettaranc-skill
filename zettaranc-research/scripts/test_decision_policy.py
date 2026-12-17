"""综合研究回归。教学行情与合成财报，离线执行。"""
from datetime import datetime
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import dossier
import company_research as app
import company_store as store
import decision_policy as policy
import prospective_study as prospect
import prospect_ledger as ledger
import research_records as records
from test_research_report import synthetic

DAY="2026-11-13"
CODE="AAA.US"
BASE=Path(__file__).resolve().parents[2]/"examples"/"research"


def csv_text(code):
    return (BASE/(code+".US.csv")).read_text("utf-8-sig")


def batch(cash=110,day=DAY):
    b=synthetic(CODE)
    for code,key in (("AAA","quotes"),("MKT","market")):
        b["data"][key]["bars"]=[{k:float(v) if k!="date" else v for k,v in row.items()}
            for row in csv.DictReader(csv_text(code).splitlines()) if row["date"]<=day]
    a=b["data"]["annual"][-1]
    a["ocf"]=a["income"]*cash/100 if cash is not None else None
    b.update(collected=day+"T22:00:00+00:00")
    for k,v in b["data"].items():
        b["sources"][k].update(received=b["collected"],sha256=store.digest(v))
    return b


class Calibration(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.now=datetime.fromisoformat(DAY+"T22:10:00+00:00")
        mocked=patch.object(store,"now",side_effect=lambda:self.now)
        mocked.start()
        self.addCleanup(mocked.stop)
        offline=patch.object(app.feeds,"get",side_effect=AssertionError("不应联网"))
        offline.start()
        self.addCleanup(offline.stop)
        self.a=dict(q=CODE,day=DAY,demo=False,sector="IND.US",sector_csv=csv_text("IND"),
                    nav=10000,shares=0,cap_pct=20,risk_pct=2,used_risk=0,overlap=0,
                    evidence_day="2026-11-12",leader="yes",advantage="教学假设领先",
                    evidence_source="虚构公告",volume=15,asp=2,inventory=-1,mandate="integrated")

    def company(self,b=None,dilution=0,**kw):
        key=store.save(self.root,b or batch())
        package=app.dispatch(self.root,"global215.package",dict(q=CODE,day=DAY,demo=False,batch=key,strict=True,
                               parameters=dict(growth=0,dilution=dilution)))
        self.assertTrue(package["audit"]["ok"],package["audit"]["errors"])
        a=dict(self.a,mode="global215",batch=key,origin_review=package["handoff"],confirm_review=True)
        a.update(kw)
        return dossier.run(self.root,a)

    def test_valuation_equal_close_is_not_rejected(self):
        for eps,pe,expected in (("1.126","10",True),("1","11.26",True),
                                ("1.12599","10",False),("1.12601","10",True)):
            with self.subTest(eps=eps,pe=pe):
                report=self.manual(forecast=eps,pe=pe,benchmark="MKT.US",basis="raw")
                self.assertEqual(report["policy"]["decision"],"入选" if expected else "拒绝")
                self.assertEqual(report["permission"]["personal"],177 if expected else 0)

    def manual(self,cash=110,**kw):
        a=dict(self.a,mode="csv",basis="split",stock_csv=csv_text("AAA"),market_csv=csv_text("MKT"),
               benchmark="SPY.US",cash=cash,eps=2.3,forecast=2.3,pe=15)
        a.update(kw)
        return dossier.run(self.root,a)

    def save(self,r):
        records.remember(self.root,r)
        return records.dispatch(self.root,"records216.save",dict(demo=False,confirmed=True,fingerprint=r["fingerprint"]))["id"]

    def plan(self):
        self.now=datetime.fromisoformat(DAY+"T12:00:00+00:00")
        p=prospect.dispatch(self.root,"prospect216.create",
            dict(symbols=CODE,rule="POLICY",days=30,demo=False,confirmed=True))
        prospect.configure(self.root,p["id"],True)
        self.now=datetime.fromisoformat(DAY+"T22:10:00+00:00")
        return p["id"]


    def test_touch_is_counted_as_pattern_only(self):
        import company_report
        import prospect_review
        day = "2026-11-11"
        rows = []
        for low in (10.63, 10.64):
            b = batch(day=day)
            quotes = b["data"]["quotes"]
            quotes["bars"][-1].update(open=10.65, high=10.71, low=low, close=10.64, volume=50)
            b["sources"]["quotes"]["sha256"] = store.digest(quotes)
            signal = company_report.report(self.root, b, day)["signal"]
            row = prospect.candidate(dict(rule="B1", guard=True), CODE, day, signal, {})
            self.assertTrue(row["triggered"])
            self.assertIs(row["line_touch"], low == 10.64)
            self.assertAlmostEqual(row["line_distance"], 10.64-low)
            r = self.manual(day=day, evidence_day="2026-11-10", stock_csv=company_report.market_csv(quotes["bars"]))
            self.assertEqual(r["policy"]["decision"], "入选" if low < 10.64 else "拒绝")
            if low == 10.64:
                self.assertIn("不允许新增", row["reason"])
                self.assertFalse(r["permission"]["personal"])
            rows.append(dict(row, timing="on_time"))
        rows.append(dict(rows[-1], timing="late"))
        self.assertEqual(prospect_review.monthly(rows, [], [])["touches"], 1)

    def test_partial_profit_cannot_fall_back_to_prior_year(self):
        for fields in (dict(common=-200e6),dict(income=-200e6),dict(common=0,income=0)):
            with self.subTest(fields=fields):
                b=batch()
                b["data"]["quarterly"]=[dict(period="2026-03-31",currency="USD",shares=4e7,**fields)]
                b["sources"]["quarterly"]=dict(name="教学",url="",received=b["collected"],
                                                sha256=store.digest(b["data"]["quarterly"]))
                r=self.company(b)
                model=r["global_review"]["report"]["model"]
                self.assertFalse(model["scenarios"])
                self.assertIn("收入",model["blocked"][0])
                self.assertIsNone(r["valuation"]["value"])
                self.assertFalse(r["gates"]["passed"])
                self.assertEqual(r["permission"]["personal"],0)

    def test_loss_with_visible_cumulative_revenue(self):
        for published,available in (("2026-04-20",True),("2026-11-14",False)):
            b=batch()
            b["data"]["quarterly"]=[dict(period="2026-03-31",currency="USD",shares=4e7,common=-200e6)]
            b["data"]["income"]=[dict(period="2026Q1",kind="本年累计",currency="USD",sales=100e6,published=published)]
            for key in ("quarterly","income"):
                b["sources"][key]=dict(name="教学",url="",received=b["collected"],sha256=store.digest(b["data"][key]))
            r=self.company(b)
            m=r["global_review"]["report"]["model"]
            if available:
                self.assertEqual(m["bridge"]["months"],3)
                self.assertEqual(m["bridge"]["earned"],-200e6)
                self.assertEqual(m["bridge"]["reported"],100e6)
            else:
                self.assertFalse(m.get("bridge"))
                self.assertFalse(m["scenarios"])
            self.assertIsNone(r["valuation"]["value"])
            self.assertEqual(r["permission"]["personal"],0)

    def test_supply_directions_and_revenue_conflict(self):
        for asp,inventory,reason in ((0,0,"均价持平"),(-5,0,"库存持平"),(0,-1,"均价持平"),(-100,-1,"均价降至零")):
            with self.subTest(asp=asp,inventory=inventory):
                r=self.manual(asp=asp,volume=15,inventory=inventory)
                self.assertIn(reason,r["cycle"]["counter"])
                self.assertNotEqual(r["cycle"]["stage"],"降价去库")
                self.assertNotEqual(r["policy"]["decision"],"入选")
                self.assertEqual(r["permission"]["personal"],0)
        r=self.manual(asp=-50,volume=15,inventory=-1)
        self.assertAlmostEqual(r["cycle"]["revenue_change"],-42.5)
        self.assertIn("未抵消",r["cycle"]["counter"])
        r=self.manual(asp=-10,volume=15,inventory=-1)
        self.assertEqual(r["cycle"]["stage"],"降价去库")
        self.assertNotIn("未抵消",r["cycle"]["counter"])
        self.assertEqual(r["policy"]["decision"],"入选")

    def test_cash_matrix_both_paths(self):
        for x in (79,80,90,99,100,101,None):
            with self.subTest(cash=x):
                manual,company=self.manual(x),self.company(batch(x))
                self.assertEqual(manual["checks"],company["checks"])
                self.assertEqual(manual["policy"],company["policy"])
                for r in (manual,company):
                    self.assertEqual(r["price"],11.26)
                    self.assertEqual(r["valuation"]["value"],34.5)
                    self.assertEqual(r["permission"]["personal"],177 if x and x>=100 else 0)
                    self.assertIs(r["policy"]["selection"],None if x is None else x>=100)

    def test_original_dynamic_disagreement(self):
        for r in (self.manual(90,mandate="dynamic"),self.company(batch(90),mandate="dynamic")):
            self.assertEqual(r["permission"]["personal"],0)
            self.assertEqual(r["gates"]["reasons"],["存在经营反证"])

    def test_share_sensitivity(self):
        b=batch()
        b["data"]["annual"][-1]["shares"]=80e6
        b["data"]["earnings"]=[dict(period="2025-12-31",eps=2.3,unit_shares=40e6,unit_sales=1080e6)]
        b["data"]["quarterly"]=[dict(period="2026-"+md,currency="USD",shares=80e6,sales=270e6,
            income=23e6,common=23e6) for md in ["03-31","06-30","09-30"]]
        for k,v in b["data"].items():
            b["sources"][k]=dict(name="synthetic",url="",sha256=store.digest(v),received=b["collected"])
        for dilution in (0,100):
            r=self.company(b,dilution=dilution)
            m=r["global_review"]["report"]["model"]
            x=m["share_sensitivity"]
            self.assertEqual((x["weighted"],x["closing"]),(40e6,80e6))
            self.assertEqual(x["closing_value"],17.25)
            self.assertEqual(x["projected_value"],17.25 if dilution else 34.5)
            self.assertIn("股本敏感性",r["markdown"])
            self.assertIsNone(r["policy"]["selection"])
            self.assertEqual(r["permission"]["personal"],0)

    def test_hand_entered_cash_needs_current_profits(self):
        for value in (None,-1,0):
            r=self.manual(eps=value)
            self.assertIsNone(r["policy"]["selection"])
            self.assertEqual(r["permission"]["personal"],0)

    def test_explain_conflicting_sales_and_earnings(self):
        case = dict(asp=-20, volume=5, inventory=-5, forecast=2.4)
        r = self.manual(**case)
        self.assertEqual(r["cycle"]["stage"], "降价去库")
        self.assertIsNone(r["policy"]["selection"])
        self.assertEqual(r["permission"]["personal"], 0)
        self.assertIn("量价与盈利", r["policy"]["reason"])
        explanation = "教学假设，行业收入下行，公司产品组合改善，参见虚构季度报告"
        r = self.manual(**case, earnings_basis=explanation)
        self.assertTrue(r["policy"]["selection"])
        self.assertIn(explanation, r["markdown"])
        self.assertFalse(self.manual(**case, earnings_basis=explanation, leader="no")["policy"]["selection"])
        self.assertTrue(self.manual(asp=-20, volume=25, inventory=-1)["policy"]["selection"])

    def test_each_assumption_rechecks(self):
        for kw in (dict(leader="no"),dict(asp=-4,volume=-2),dict(contrary="份额流失"),dict(pe=4)):
            with self.subTest(kw=kw):
                r=self.manual(**kw)
                self.assertFalse(r["policy"]["selection"])
                self.assertEqual(r["permission"]["personal"],0)
        for name in ("leader","advantage","evidence_day","evidence_source","volume"):
            self.assertIsNone(self.manual(**{name:""})["policy"]["selection"])

    def test_dynamic_and_personal_are_separate(self):
        r=self.manual(leader="",mandate="dynamic")
        self.assertEqual(r["permission"]["personal"],177)
        self.assertIsNone(r["policy"]["selection"])
        r=self.manual(used_risk=200)
        self.assertTrue(r["policy"]["triggered"])
        self.assertEqual(r["permission"]["personal"],0)

    def test_future_input_and_invalid_source(self):
        for kw in (dict(evidence_day="2026-11-14"),dict(leader="unknown"),dict(prospect_id="fake"),dict(mandate="bad")):
            with self.assertRaises(ValueError):
                self.manual(**kw)

    def test_first_snapshot_and_late_guard(self):
        k=self.plan()
        r=self.company()
        first=self.save(r)
        self.now=datetime.fromisoformat(DAY+"T22:20:00+00:00")
        self.save(self.company(leader="no"))
        prospect.tick(self.root)
        book=ledger.unpack(ledger.load(self.root,k))
        entry=book["dates"][DAY]["rows"][0]
        self.assertEqual(entry["decision"],"入选")
        self.assertEqual(entry["evidence"]["snapshot"],first)
        self.assertEqual(entry["evidence"]["study"],r["fingerprint"])
        self.assertNotIn("nav",entry["evidence"])
        late=prospect.freeze_candidate(self.root,book["plan"],CODE,DAY,self.now,True,{})
        self.assertEqual(late["decision"],"缺项")

    def test_missing_snapshot_waits_then_rejection(self):
        k=self.plan()
        self.save(self.company(mandate="dynamic"))
        prospect.tick(self.root)
        self.assertFalse(ledger.unpack(ledger.load(self.root,k))["dates"])
        self.save(self.company(leader="no"))
        prospect.tick(self.root)
        row=ledger.unpack(ledger.load(self.root,k))["dates"][DAY]["rows"][0]
        self.assertIs(row["triggered"],False)
        self.assertIn("龙头",row["reason"])

    def test_bad_receipt_or_other_batch_not_usable(self):
        k=self.plan()
        r=self.company()
        key=self.save(r)
        policy.receipt_path(self.root,key).write_text("{}","utf8")
        prospect.tick(self.root)
        self.assertFalse(ledger.unpack(ledger.load(self.root,k))["dates"])
        store.save(self.root,batch(80))
        self.assertFalse(policy.ready(self.root,ledger.unpack(ledger.load(self.root,k))["plan"],CODE,DAY,self.now,batch(80)))

    def history(self,key,**opts):
        return records.dispatch(self.root,"records216.history",dict(demo=False,id=key,horizon=5,**opts))

    def test_first_company_kept_across_refresh_and_other_sources(self):
        import datetime as dt
        k=self.plan()
        self.save(self.manual(leader="no"))
        self.now+=dt.timedelta(minutes=1)
        first=self.save(self.company())
        (self.root/"local"/"records216"/"other.json").write_text("{}","utf8")
        self.now+=dt.timedelta(minutes=15)
        other=batch(80)
        other["collected"]=DAY+"T22:20:00+00:00"
        for src in other["sources"].values():
            src["received"]=other["collected"]
        self.save(self.company(other))
        prospect.tick(self.root)
        book=ledger.unpack(ledger.load(self.root,k))
        row=book["dates"][DAY]["rows"][0]
        self.assertEqual(row["evidence"]["snapshot"],first)
        self.assertIs(row["triggered"],True)
        self.assertEqual(self.history(first)["rows"][0]["snapshot"],first)

    def test_wait_for_first_complete_report(self):
        import datetime as dt
        k=self.plan()
        self.save(self.company(leader=""))
        prospect.tick(self.root)
        self.assertFalse(ledger.unpack(ledger.load(self.root,k))["dates"])
        self.now+=dt.timedelta(minutes=2)
        first=self.save(self.company(leader="no"))
        prospect.tick(self.root)
        row=ledger.unpack(ledger.load(self.root,k))["dates"][DAY]["rows"][0]
        self.assertEqual(row["evidence"]["snapshot"],first)
        self.assertIs(row["triggered"],False)
        self.assertEqual(self.history(first)["rows"][0]["snapshot"],first)

    def test_sealed_policy_only_manual_follow_after_rule_change(self):
        # 旧计划的签发版本和两项方法指纹需要同时对应休市日修正前的发行版。
        with (
            patch.object(ledger, "VERSION", "2.16.1"),
            patch.object(ledger, "method", return_value=ledger.PRIOR_METHOD),
            patch.object(policy, "identity", return_value=ledger.PRIOR_POLICY),
        ):
            key = self.plan()
            snapshot = self.save(self.company())
            prospect.tick(self.root)
        old = ledger.load(self.root, key)
        book = ledger.unpack(old)
        self.assertEqual(book["dates"][DAY]["rows"][0]["evidence"]["snapshot"], snapshot)
        self.assertEqual(book["plan"]["version"], "2.16.1")
        self.assertTrue(ledger.legacy(book["plan"]))
        self.assertFalse(ledger.legacy(dict(book["plan"], version="2.16.2")))
        self.assertFalse(ledger.current(book["plan"]))
        self.assertEqual(records.read(self.root, snapshot)["policy"]["method"], ledger.PRIOR_POLICY)
        self.assertRaises(ValueError, prospect.configure, self.root, key, True)
        self.assertRaises(ValueError, prospect.follow, self.root, key, True)
        self.now = datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        store.save(self.root, batch(day="2026-11-20"))
        prospect.tick(self.root)
        self.assertEqual(ledger.load(self.root, key), old)
        self.assertEqual(prospect.follow(self.root, key), 1)
        after = ledger.load(self.root, key)
        self.assertEqual(after[:-1], old)
        result = ledger.unpack(after)["outcomes"][DAY+"/"+CODE+"/5"]
        self.assertEqual(result["original_method"], ledger.PRIOR_METHOD)
        self.assertAlmostEqual(result["excess"], -0.043595931742)
        self.assertEqual(prospect.follow(self.root, key), 0)

    def test_same_rule_in_three_paths(self):
        k=self.plan()
        r=self.company()
        key=self.save(r)
        prospect.tick(self.root)
        self.now=datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        original=store.save(self.root,batch(day="2026-11-20"))
        modified=batch(day="2026-12-11")
        for bar in modified["data"]["quotes"]["bars"]:
            if bar["date"]=="2026-11-20":
                for name in ("open","close","high","low"):
                    bar[name]*=.95
        modified["sources"]["quotes"]["sha256"]=store.digest(modified["data"]["quotes"])
        store.save(self.root,modified)
        prospect.follow(self.root,k)
        book=ledger.unpack(ledger.load(self.root,k))
        out=book["outcomes"][DAY+"/"+CODE+"/5"]
        result=self.history(key)
        self.assertEqual(result["method"],book["plan"]["policy"])
        row=result["rows"][0]
        self.assertEqual(row["decision"],r["policy"]["decision"])
        self.assertEqual((row["batch"],out["batch"]),(original,original))
        self.assertEqual(row["status"],"已计价")
        for k in ("net","excess","mae","mfe","benchmark","entry_price","exit_price"):
            self.assertEqual(row[k],out[k],k)

    def test_linked_snapshot_prefers_settlement_and_never_overwrites(self):
        k=self.plan()
        r=self.company(prospect_id=k)
        self.assertTrue(r["read_only"])
        key=self.save(r)
        prospect.tick(self.root)
        self.now=datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        store.save(self.root,batch(day="2026-11-20"))
        prospect.follow(self.root,k)
        before=ledger.load(self.root,k)[-1]["hash"]
        check=self.history(key)["rows"][0]
        self.assertTrue(check["frozen"])
        self.assertEqual(check["snapshot"],key)
        trial=self.history(key,cost_bps=120)["rows"][0]
        self.assertNotIn("frozen",trial)
        self.assertAlmostEqual(check["net"]-trial["net"],.01)
        self.assertEqual(before,ledger.load(self.root,k)[-1]["hash"])

    def test_history_manual_csv_and_fees(self):
        key=self.save(self.manual())
        source=dict(stock_csv=csv_text("AAA"),market_csv=csv_text("MKT"),symbol=CODE,benchmark="SPY.US",basis="split")
        self.assertEqual(self.history(key,**source)["rows"][0]["status"],"未到期")
        self.now=datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        self.save(self.manual(leader="no"))
        self.save(self.manual(mandate="dynamic"))
        result=self.history(key,**source)
        row=result["rows"][0]
        self.assertEqual(row["duplicates"],1)
        self.assertEqual(row["decision"],"入选")
        self.assertEqual((row["entry_day"],row["exit_day"]),("2026-11-16","2026-11-20"))
        self.assertEqual(row["status"],"已计价")
        other=self.history(key,cost_bps=120,**source)
        self.assertAlmostEqual(row["excess"]-other["rows"][0]["excess"],.01)
        self.assertEqual(result["summary"][0]["priced"],1)
        self.assertEqual(result["excluded"],{"动态观察或旧报告":1})
        for bad in (dict(basis="raw"),dict(benchmark="FAKE.US"),dict(stock_csv="")):
            with self.assertRaises(ValueError):
                self.history(key,**dict(source,**bad))

    def test_excluded_and_incomplete_path(self):
        key=self.save(self.manual())
        self.now=datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        for day in (DAY,"2026-11-18"):
            shortened="\n".join(x for x in csv_text("AAA").splitlines() if not x.startswith(day))
            row=self.history(key,stock_csv=shortened,market_csv=csv_text("MKT"),symbol=CODE,benchmark="SPY.US",basis="split")["rows"][0]
            self.assertEqual(row["status"],"缺完整同口径行情")
        policy.receipt_path(self.root,key).write_text("{}","utf8")
        self.assertFalse(self.history(key)["rows"])

    def test_missing_excluded_from_return_and_reused_report(self):
        r=self.manual(leader="")
        key=self.save(r)
        stamp=policy.receipt(self.root,key,r)
        self.now=datetime.fromisoformat("2026-12-11T22:30:00+00:00")
        self.assertEqual(self.save(r),key)
        self.assertEqual(policy.receipt(self.root,key,r),stamp)
        res=self.history(key)
        self.assertEqual(res["summary"][2]["total"],1)
        self.assertIsNone(res["summary"][2]["mean_excess"])
        self.assertEqual(res["rows"][0]["status"],"缺项")
        r["policy"]["decision"]="入选"
        with self.assertRaises(ValueError):
            policy.checked(r)


if __name__=="__main__":
    unittest.main()
