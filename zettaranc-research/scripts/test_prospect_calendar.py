"""V2.16.1 连续前瞻登记与历史结算。仅使用隔离目录、随版教学批次与虚构年表。"""
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import company_research
import company_store as store
import prospective_study as api
import prospect_ledger as ledger
import simulation_calendar as clock
import test_prospective_study as old


def annual():
    rows=["date,open,available,source"]
    for i in range(365):
        d=date(2027,1,1)+timedelta(days=i)
        hours=f"{d}T01:30:00+00:00,{d}T07:30:00+00:00" if d.weekday()<5 and i else ","
        rows.append(f"{d},{hours},https://example.org/annual")
    return "\n".join(rows)


def batch(utc,code="SIM.US",dates=None,missing=None):
    b=company_research.sample()
    identity=api.identify(code)
    b.update(identity=identity,benchmark=store.BENCH[identity["region"]],collected=utc.isoformat())
    for k,values in b["data"].items():
        if k in ("quotes","market"):
            if dates:
                values["bars"]=[dict(x,date=day) for x,day in zip(values["bars"],dates)]
                assert values["bars"][-1]["date"]==dates[-1]
            if k==missing:
                values["bars"].pop()
        b["sources"][k].update(received=b["collected"],sha256=store.digest(values))
    return b


def following_year():
    rows = ["date,open,available,source"]
    for i in range(366):
        day = date(2028, 1, 1) + timedelta(days=i)
        hours = f"{day}T01:30:00+00:00,{day}T07:30:00+00:00" if day.weekday() < 5 else ","
        rows.append(f"{day},{hours},https://example.org/synthetic-calendar")
    return "\n".join(rows)


class ProspectFixes(unittest.TestCase):
    setUp=old.Prospect.setUp
    call=old.Prospect.call
    edit=old.Prospect.edit
    plan=old.Prospect.plan

    def log(self,key):
        return ledger.load(self.root,key)

    def current(self,key):
        return self.call("report",id=key,day="2026-11-30")["current"][0]

    def test_benchmark_waits_then_captures_before_deadline(self):
        key=self.plan()
        self.edit(key,"configure",enabled=True)
        self.at=self.at.replace(hour=23)
        store.save(self.root,batch(self.at,missing="market"))
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),1)
        self.assertEqual(self.current(key)["timing"],"waiting")
        self.assertEqual(self.call("report",id=key)["deadline"],self.log(key)[0]["data"]["schedule"][1]["open"])
        self.at+=timedelta(hours=2)
        complete=store.save(self.root,batch(self.at))
        api.tick(self.root)
        row=self.current(key)
        self.assertEqual((row["timing"],row["decision"]),("on_time","拒绝"))
        self.assertEqual(row["evidence"]["batch"],complete)
        self.assertRaisesRegex(ValueError,"封存",self.edit,key,"capture")
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),2)

    def test_manual_missing_is_deliberate_and_final(self):
        key=self.plan()
        self.edit(key,"configure",enabled=True)
        self.at=self.at.replace(hour=23)
        store.save(self.root,batch(self.at,missing="market"))
        self.edit(key,"capture")
        first=self.current(key)
        self.assertEqual(first["decision"],"缺项")
        self.at+=timedelta(minutes=2)
        store.save(self.root,batch(self.at))
        api.tick(self.root)
        self.assertEqual(self.current(key),first)

    def test_one_incomplete_member_preserves_entire_pending_list(self):
        key=self.plan(symbols="SIM.US EXAMPLE.US")
        self.edit(key,"configure",enabled=True)
        self.at=self.at.replace(hour=23)
        store.save(self.root,batch(self.at))
        store.save(self.root,batch(self.at,"EXAMPLE.US",missing="market"))
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),1)
        self.at=store.decode_time(self.log(key)[0]["data"]["schedule"][1]["open"])
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),1)
        self.assertEqual(self.call("report",id=key)["monthly"]["coverage"],{"漏登":2})

    def test_missing_preheat_not_an_automatic_rejection(self):
        key=self.plan()
        self.edit(key,"configure",enabled=True)
        self.at=self.at.replace(hour=23)
        store.save(self.root,batch(self.at,dates=["2026-11-30"]))
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),1)
        self.at+=timedelta(minutes=2)
        store.save(self.root,batch(self.at))
        api.tick(self.root)
        self.assertEqual(self.current(key)["decision"],"拒绝")

    def test_closed_date_cannot_finish_warmup(self):
        key=self.plan()
        self.at=self.at.replace(hour=23)
        days=[date(2026,11,30)-timedelta(days=i) for i in range(160)]
        dates=sorted(str(d) for d in days if clock.session("US",d,{}))[-90:]
        dates.insert(-1,"2026-11-29")  # 周日，不能把 90 个交易日凑成 91 根。
        store.save(self.root,batch(self.at,dates=dates))
        self.edit(key,"capture")
        row=self.current(key)
        self.assertEqual(row["decision"],"缺项")
        self.assertIn("连续量价不足",row["reason"])

    def test_latest_complete_batch_per_window_without_stitching(self):
        key=self.plan()
        self.at=self.at.replace(hour=23)
        store.save(self.root,batch(self.at))
        self.edit(key,"capture")
        schedule=self.log(key)[0]["data"]["schedule"]
        days=[s["day"] for s in schedule[1:11]]
        for n in (5,6,10):
            self.at=store.decode_time(schedule[n]["ready"])
            b=batch(self.at,dates=days[:n])
            if n==10:
                b["data"]["market"]["bars"].pop(2)
                b["sources"]["market"]["sha256"]=store.digest(b["data"]["market"])
            ref=store.save(self.root,b)
            if n==6:
                expected=ref
        self.assertEqual(api.follow(self.root,key),1)
        short,long=self.current(key)["windows"][:2]
        self.assertEqual((short["raw"],short["batch"]),("ok",expected))
        self.assertEqual(long["raw"],"missing")
        self.at+=timedelta(minutes=1)
        complete=store.save(self.root,batch(self.at,dates=days))
        self.assertEqual(api.follow(self.root,key),1)
        updated=self.current(key)["windows"]
        self.assertEqual(updated[0],short)
        self.assertEqual(updated[1]["batch"],complete)

    def test_arrival_after_cutoff_and_early_quote_cannot_create_timely_capture(self):
        key=self.plan()
        self.edit(key,"configure",enabled=True)
        self.at=self.at.replace(hour=23)
        b=batch(self.at)
        b["sources"]["market"]["received"]=self.at.replace(hour=14).isoformat()
        store.save(self.root,b)
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),1)
        self.at+=timedelta(hours=9)
        store.save(self.root,batch(self.at))
        api.tick(self.root)
        self.assertEqual(self.current(key)["timing"],"waiting")

    def test_backfill_uses_earliest_complete_later_batch(self):
        key=self.plan()
        self.at=datetime.fromisoformat("2026-12-03T23:00+00:00")
        for stamp,missing in [("2026-11-27",None),("2026-11-30","market"),
                              ("2026-12-01",None),("2026-12-02",None)]:
            b=batch(datetime.fromisoformat(stamp+"T22:00+00:00"),missing=missing)
            if stamp<"2026-11-30":
                for k in ("quotes","market"):
                    b["data"][k]["bars"].pop()
                    b["sources"][k]["sha256"]=store.digest(b["data"][k])
            store.save(self.root,b)
        self.edit(key,"capture",day="2026-11-30")
        row=self.current(key)
        self.assertEqual((row["decision"],row["timing"]),("拒绝","late"))
        self.assertTrue(row["evidence"]["collected"].startswith("2026-12-01"))
        for field in ("expectations","financial","industry","period","sector"):
            self.assertIsNone(row["evidence"][field])
        self.assertTrue(all(w["triggered"] is None and w["status"]=="late" for w in row["windows"]))

    def test_backfill_prefers_latest_complete_original_day_pair(self):
        key=self.plan()
        self.at=datetime.fromisoformat("2026-12-02T23:00+00:00")
        for stamp,missing in [("11-30T22:00",None),("11-30T22:15",None),
                              ("11-30T22:30","quotes"),("12-01T23:00",None)]:
            store.save(self.root,batch(datetime.fromisoformat("2026-"+stamp+"+00:00"),missing=missing))
        self.edit(key,"capture",day="2026-11-30")
        row=self.current(key)
        self.assertEqual(row["timing"],"late")
        self.assertFalse(row["evidence"]["replay"])
        self.assertTrue(row["evidence"]["collected"].startswith("2026-11-30T22:15"))
        self.assertTrue(row["evidence"]["financial"])

    def custom(self,code,append=False):
        self.at=datetime.fromisoformat("2026-12-17T10:00+00:00")
        if append:
            key=self.plan(symbols=code,start="2026-12-29")
            original=ledger.unpack(self.log(key))["schedule"]
            self.edit(key,"extend",calendar=annual())
            self.assertEqual(ledger.unpack(self.log(key))["schedule"][:len(original)],original)
        else:
            key=self.plan(symbols=code,start="2027-01-04",calendar=annual())
        self.edit(key,"configure",enabled=True)
        book=ledger.unpack(self.log(key))
        self.at=datetime.fromisoformat("2027-01-04T08:00+00:00")
        market=book["plan"]["market"]
        start=date(2026,1,1)
        dates=[start+timedelta(days=i) for i in range(369)]
        days=[str(d) for d in dates if clock.session(market,d,book["calendar"])]
        b=batch(self.at,code,days)
        self.assertFalse(api.model.completed(b,"quotes",days[-1]))
        self.assertTrue(api.model.completed(b,"quotes",days[-1],book["calendar"]))
        report=api.company_report.report(self.root,b,days[-1],strict=True,calendar=book["calendar"])
        self.assertEqual(report["signal"]["last"],"2027-01-04")
        self.assertFalse(any("部分日期缺交易所年表" in x for x in report["signal"]["risks"]))
        store.save(self.root,b)
        api.tick(self.root)
        r=self.call("report",id=key,day="2027-01-04")["current"][0]
        self.assertEqual(r["timing"],"on_time")
        self.assertIn(r["decision"],("拒绝","入选"))
        self.assertEqual(r["evidence"]["calendar"],store.digest(book["calendar"]))
        self.assertEqual(r["evidence"]["report"],report["fingerprint"])
        at=next(i for i,x in enumerate(book["schedule"]) if x["day"]=="2027-01-04")
        future=book["schedule"][at+1:at+6]
        self.at=store.decode_time(future[-1]["ready"])
        store.save(self.root,batch(self.at,code,[v["day"] for v in future]))
        self.edit(key,"follow")
        after=self.call("report",id=key,day="2027-01-04")["current"][0]
        self.assertEqual(after["windows"][0]["raw"],"ok")
        self.assertEqual(after["windows"][0]["exit_day"],future[-1]["day"])
        return r["decision"]

    def test_shanghai_plan_year_filters_and_settles(self):
        self.assertEqual(self.custom("600000.SH"),"拒绝")

    def test_korean_appended_year_filters_and_settles(self):
        self.custom("035420.KS",True)

    def test_custom_holiday_and_missing_joint_day(self):
        key=self.plan(symbols="600000.SH",start="2027-01-04",calendar=annual())
        book=ledger.unpack(self.log(key))
        self.at=datetime.fromisoformat("2027-07-01T09:00+00:00")
        dates=[date(2027,1,1)+timedelta(days=i) for i in range(182)]
        days=[str(d) for d in dates if clock.session("CN",d,book["calendar"])]
        days.pop(-8)
        b=batch(self.at,"600000.SH",["2027-01-01"]+days)
        bars=api.model.bars(b,"quotes",days[-1],book["calendar"])
        self.assertNotIn("2027-01-01",[x["date"] for x in bars])
        state=api.model.technical(bars,bars,"CN",book["calendar"])
        self.assertEqual(state["missing"],1)
        self.assertNotIn("conditions",state)

    def test_released_ledger_settle_only_and_immutable(self):
        sample=Path(__file__).resolve().parent/"fixtures"/"legacy-prospect.json"
        log=json.loads(sample.read_bytes())
        self.assertEqual(ledger.verify(log),"87ae977c2b9a0d73a3203b0f35fdba80c3d9dd4441991f23d7d0997e2c00fcf7")
        key=log[0]["hash"]
        store.atomic(ledger.path(self.root,key),log)
        self.at=datetime.fromisoformat("2026-12-01T01:00+00:00")
        self.assertTrue(self.call("report",id=key)["legacy"])
        self.assertFalse(self.call("report",id=key)["compatible"])
        self.assertRaises(ValueError,self.edit,key,"configure",enabled=True)
        self.assertRaises(ValueError,self.edit,key,"capture")
        self.assertRaises(ValueError,api.follow,self.root,key,True)
        self.assertRaises(ValueError,self.edit,key,"extend",calendar=annual())
        dates=log[0]["data"]["schedule"][1:6]
        self.at=store.decode_time(dates[-1]["ready"])
        b=batch(self.at,dates=[s["day"] for s in dates])
        store.save(self.root,b)
        self.edit(key,"follow")
        settled=self.log(key)
        self.assertEqual(log,settled[:2])
        self.assertEqual(len(settled),3)
        w=self.current(key)["windows"][0]
        self.assertEqual(w["raw"],"ok")
        self.assertEqual(w["original_method"],ledger.LEGACY_METHOD)
        def change(name):
            rows=b["data"][name]["bars"]
            return rows[-1]["close"]/rows[0]["open"]-1
        self.assertAlmostEqual(w["excess"],change("quotes")-change("market")-.002)
        self.at+=timedelta(minutes=1)
        b=batch(self.at,dates=[s["day"] for s in dates])
        b["data"]["quotes"]["bars"][-1]["close"]+=1
        b["sources"]["quotes"]["sha256"]=store.digest(b["data"]["quotes"])
        store.save(self.root,b)
        self.edit(key,"follow")
        self.assertEqual(self.log(key),settled)

    def test_unknown_method_not_granted_legacy_settlement(self):
        key=self.plan()
        with patch.object(ledger,"method",return_value="unknown"):
            self.assertRaises(ValueError,self.edit,key,"follow")
            self.assertFalse(self.call("report",id=key)["legacy"])


    def _linked_example(self):
        import csv
        import company_report
        import dossier
        import research_records
        from test_decision_policy import batch as teaching_batch, csv_text

        code, day = "600000.SH", "2027-01-04"
        self.at = datetime.fromisoformat("2026-12-17T10:00+00:00")
        key = self.plan(symbols=code, start=day, rule="POLICY", calendar=annual(), days=220)
        original = ledger.unpack(self.log(key))
        self.at = datetime.fromisoformat("2027-01-04T08:00+00:00")
        # 仅借用教学行情形状与测试代码。自备年表和财务数字均为合成数据。
        dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(369)]
        dates = [str(d) for d in dates if clock.session("CN", d, original["calendar"])]
        b = batch(self.at, code, dates)
        sample = teaching_batch()
        dates = dates[-len(sample["data"]["quotes"]["bars"]):]
        for name in ("quotes", "market"):
            src = sample["data"][name]["bars"]
            b["data"][name]["bars"] = [dict(v, date=d) for d, v in zip(dates, src)]
            b["sources"][name]["sha256"] = store.digest(b["data"][name])
        sector = [dict(v, date=d) for d, v in zip(dates, csv.DictReader(csv_text("IND").splitlines()))]
        b["data"]["annual"][-1]["ocf"] = 101200000
        for i, record in enumerate(b["data"]["annual"]):
            record.update(period=f"{2023+i}-12-31", currency="CNY")
        b["sources"]["annual"]["sha256"] = store.digest(b["data"]["annual"])
        b["data"]["earnings"] = [dict(period="2026-12-31", eps=2.30, unit_shares=40e6, unit_sales=1080e6)]
        b["sources"]["earnings"] = dict(name="教学每股数据", url="", received=b["collected"],
                                        sha256=store.digest(b["data"]["earnings"]))
        ref = store.save(self.root, b)
        common = dict(mode="global215", day=day, q=code, batch=ref, prospect_id=key, demo=False,
                      mandate="integrated", sector="512480.SH", sector_csv=company_report.market_csv(sector),
                      advantage="虚构", evidence_day=day, evidence_source="教学样例", asp=10, volume=10, inventory=-5)

        def save(leader):
            report = dossier.run(self.root, dict(common, leader=leader))
            research_records.remember(self.root, report)
            return research_records.dispatch(self.root, "records216.save", dict(
                fingerprint=report["fingerprint"], demo=False, confirmed=True))["id"]

        return key, code, day, original, save

    def _check_append(self, leader, verdict):
        key, code, day, original, save = self._linked_example()
        first = save(leader)
        self.edit(key, "extend", calendar=following_year())
        book = ledger.unpack(self.log(key))
        self.assertEqual(book["schedule"][:len(original["schedule"])], original["schedule"])
        args = self.root, book["plan"], code, day, self.at
        self.assertTrue(api.ready(*args, book["calendar"]))
        self.assertFalse(api.ready(*args, {"2027": book["calendar"]["2027"]}))
        self.at += timedelta(minutes=5)
        save("no" if leader == "yes" else "yes")
        self.edit(key, "capture", day=day)
        row = self.current_for_day(key, day)
        self.assertEqual(row["decision"], verdict)
        self.assertEqual(row["evidence"]["snapshot"], first)
        self.assertEqual(row["evidence"]["study_calendar"], store.digest(original["calendar"]))
        self.assertEqual(row["evidence"]["calendar"], store.digest(book["calendar"]))

    def current_for_day(self, key, day):
        return self.call("report", id=key, day=day)["current"][0]

    def test_new_year_preserves_first_selection(self):
        self._check_append("yes", "入选")

    def test_new_year_preserves_first_rejection(self):
        self._check_append("no", "拒绝")

    def test_calendar_requires_original_history(self):
        key, code, day, original, save = self._linked_example()
        save("yes")
        self.edit(key, "extend", calendar=following_year())
        log = self.log(key)
        # 同一个末态，日历不能冒充在签发前已存在。
        log[0]["data"]["calendar"].update(log[1]["data"]["calendar"])
        log[0]["data"]["schedule"] = log[1]["data"]["schedule"]
        with patch.object(ledger, "load", return_value=log[:1]):
            self.assertFalse(api.ready(self.root, original["plan"], code, day, self.at, log[0]["data"]["calendar"]))

    def test_custom_plan_snapshot_flows_to_auto_observation(self):
        import dossier
        import research_records
        code="600000.SH"
        day="2027-01-04"
        self.at=datetime.fromisoformat("2026-12-17T10:00+00:00")
        key=self.plan(symbols=code,start=day,rule="POLICY",calendar=annual())
        self.edit(key,"configure",enabled=True)
        book=ledger.unpack(self.log(key))
        self.at=datetime.fromisoformat("2027-01-04T08:00+00:00")
        dates=[date(2026,1,1)+timedelta(days=i) for i in range(369)]
        days=[str(d) for d in dates if clock.session("CN",d,book["calendar"])]
        b=batch(self.at,code,days)
        for index,record in enumerate(b["data"]["annual"]):
            record.update(period=f"{2023+index}-12-31",currency="CNY")
        b["sources"]["annual"].update(sha256=store.digest(b["data"]["annual"]))
        b["data"]["earnings"]=[dict(period="2026-12-31",eps=2.30,unit_shares=40e6,unit_sales=1080e6)]
        b["sources"]["earnings"]=dict(name="教学每股数据",url="",received=b["collected"],
                                         sha256=store.digest(b["data"]["earnings"]))
        ref=store.save(self.root,b)
        sector=api.company_report.market_csv(b["data"]["market"]["bars"])
        request=dict(mode="global215",day=day,q=code,batch=ref,prospect_id=key,demo=False,mandate="integrated",
                     sector="512480.SH",sector_csv=sector,leader="yes",advantage="虚构",evidence_day=day,
                     evidence_source="教学样例",asp=10,volume=10,inventory=-5)
        api.tick(self.root)
        self.assertEqual(len(self.log(key)),1)
        for altered in (dict(day="2026-12-31"),dict(q="600001.SH"),dict(record=True),
                        dict(mandate="dynamic"),dict(batch="0"*64),dict(prospect_id="../"),
                        dict(mode="csv")):
            with self.subTest(altered=altered):
                self.assertRaises(ValueError,dossier.run,self.root,dict(request,**altered))
        report=dossier.run(self.root,request)
        self.assertTrue(report["read_only"])
        self.assertFalse(report["permission"]["can_record"])
        self.assertEqual(report["checks"][code]["end"],day)
        self.assertEqual(report["global_review"]["report"]["session_calendar"],store.digest(book["calendar"]))
        self.assertEqual(report["global_review"]["report"]["signal"]["last"],day)
        self.assertEqual(report["policy"]["decision"],"拒绝",report["policy"])
        original=company_research.research(self.root,dict(q=code,day=day,batch=ref,demo=False,parameters={"margin":4}))
        self.assertNotEqual(original["signal"]["last"],day)
        from_company=dossier.run(self.root,dict(request,origin_review=company_research.handoff(original,{"margin":4})))
        g=from_company["global_review"]
        self.assertEqual(g["original"]["fingerprint"],original["fingerprint"])
        self.assertEqual(g["report"]["signal"]["last"],day)
        self.assertEqual(g["report"]["model"]["assumptions"]["margin"],4)
        research_records.remember(self.root,report)
        receipt=research_records.dispatch(self.root,"records216.save",dict(
            fingerprint=report["fingerprint"],demo=False,confirmed=True))
        api.tick(self.root)
        row=self.call("report",id=key,day=day)["current"][0]
        self.assertEqual(row["decision"],"拒绝",row)
        self.assertEqual(row["evidence"]["snapshot"],receipt["id"])
        self.assertEqual(row["evidence"]["study"],report["fingerprint"])
        self.assertEqual(row["evidence"]["policy"],book["plan"]["policy"])
        self.assertFalse((self.root/"local"/"paper").exists())
        self.assertRaises(ValueError,dossier.run,self.root,request)
        # 原日锚点不符时与历史复判一同待核。完整同口径窗口出现后不能被更晚版本覆盖。
        dates=book["schedule"][:6]
        self.at=store.decode_time(dates[-1]["ready"])
        def followup(anchor=1,revision=1):
            series=batch(self.at,code,days+[x["day"] for x in dates[1:]])
            quotes=series["data"]["quotes"]["bars"]
            for bar,factor in [(quotes[-6],anchor),(quotes[-1],revision)]:
                for field in ("open","high","low","close"):
                    bar[field]*=factor
            series["sources"]["quotes"].update(sha256=store.digest(series["data"]["quotes"]))
            return store.save(self.root,series)
        def replay():
            return research_records.dispatch(self.root,"records216.history",dict(
                demo=False,id=receipt["id"],horizon=5))["rows"][0]
        followup(anchor=.5)
        self.assertEqual(api.follow(self.root,key),0)
        self.assertIn("缺",replay()["status"])
        self.at+=timedelta(minutes=2)
        first=followup()
        self.at+=timedelta(minutes=1)
        followup(revision=.95)
        self.assertEqual(api.follow(self.root,key),1)
        future=self.call("report",id=key,day=day)["current"][0]["windows"][0]
        self.assertEqual((future["batch"],replay()["batch"]),(first,first))
        self.assertEqual(future["excess"],replay()["excess"])

    def test_policy_guard_required(self):
        self.assertRaises(ValueError,self.plan,rule="POLICY",guard=False)


if __name__=="__main__":
    unittest.main()
