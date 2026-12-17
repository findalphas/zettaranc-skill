"""独立前瞻观察演练。仅本地临时目录，禁止请求外部服务。"""
from datetime import datetime, timezone
from pathlib import Path
from shutil import copyfile
import tempfile
import unittest
from unittest.mock import patch

import company_research
import company_store as store
import prospective_study as api
import prospect_ledger as ledger
import prospect_review as review


class Prospect(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.at=datetime(2026,11,30,10,tzinfo=timezone.utc)
        for handle in (patch.object(store,"now",side_effect=lambda:self.at),
                       patch.object(company_research.feeds,"get",side_effect=AssertionError("不应联网"))):
            handle.start()
            self.addCleanup(handle.stop)

    def call(self,action,**kwargs):
        return api.dispatch(self.root,"prospect216."+action,dict(demo=False,**kwargs))

    def plan(self,**opts):
        arg=dict(symbols="SIM.US",days=30,rule="J13",confirmed=True)
        arg.update(opts)
        return self.call("create",**arg)["id"]

    def edit(self,key,action,**opts):
        head=ledger.load(self.root,key)[-1]["hash"]
        return self.call(action,id=key,head=head,confirmed=True,**opts)

    def batch(self):
        b=company_research.sample()
        b["benchmark"]="SPY.US"
        return store.save(self.root,b)

    def test_matching_method_can_continue_but_prior_permission_expires(self):
        with patch.object(ledger, "VERSION", "2.16.1"):
            key = self.plan()
            api.configure(self.root, key, True)
            self.assertTrue(api.authorized(self.root, key))
        plan = ledger.unpack(ledger.load(self.root, key))["plan"]
        self.assertTrue(ledger.current(plan))
        with self.assertRaisesRegex(ValueError, "授权发生变化"):
            api.authorized(self.root, key)
        api.configure(self.root, key, False)
        self.assertFalse(api.authorized(self.root, key))
        api.configure(self.root, key, True)
        self.assertTrue(api.authorized(self.root, key))

    def test_defaults(self):
        api.tick(self.root)
        self.assertEqual(self.call("state"),dict(items=[]))
        self.assertEqual(list(self.root.iterdir()),[])

    def test_demo(self):
        r=api.dispatch(self.root,"prospect216.export",dict(demo=True,month="2025-05"))
        self.assertEqual(len(r["observations"]),180*3)
        self.assertEqual(len(r["windows"]),180*3*5)
        self.assertEqual(set(r["monthly"]["coverage"]),{"入选","拒绝","漏登","补录","缺项"})
        self.assertTrue(all(w["triggered"] is None for w in r["windows"] if w["status"] in ("missed","late")))
        self.assertTrue(all(g["state"]=="insufficient" for g in r["stats"]))
        self.assertFalse(list(self.root.iterdir()))

    def test_reject_demo_write(self):
        self.assertRaises(ValueError,api.dispatch,self.root,"prospect216.create",dict(demo=True,confirmed=True))

    def test_approval_and_regions(self):
        for opts in (dict(symbols="MU.US 2330.TW"),dict(symbols="SPY.US"),dict(guard="true"),
                     dict(confirmed=False),dict(cost_bps=-1),dict(rule="SECRET"),dict(days=0),
                     dict(start="2026-11-10")):
            self.assertRaises(ValueError,self.plan,**opts)

    def test_six_regions(self):
        self.at=datetime(2026,1,10,10,tzinfo=timezone.utc)
        for symbol in ("SIM.US","2330.TW","8035.T","600519.SH","000660.KS","0700.HK"):
            k=self.plan(symbols=symbol)
            self.assertIn("2026",self.call("report",id=k)["first"])
        self.assertEqual(len(self.call("state")["items"]),6)

    def test_start_after_open(self):
        self.at=self.at.replace(hour=15)
        self.assertEqual(self.call("report",id=self.plan())["first"],"2026-12-01")

    def test_prevent_overwrite_and_early_capture(self):
        key=self.plan(symbols="SIM.US SAMPLE.US")
        self.assertRaises(ValueError,self.edit,key,"capture")
        self.at=datetime(2026,12,1,1,tzinfo=timezone.utc)
        batch=self.batch()
        self.edit(key,"capture")
        result=self.call("report",id=key)
        a,b=result["current"]
        self.assertEqual(a["timing"],"on_time")
        self.assertEqual(a["evidence"]["batch"],batch)
        self.assertTrue(a["evidence"]["financial"])
        self.assertTrue(a["evidence"]["expectations"])
        self.assertEqual(b["decision"],"缺项")
        self.assertTrue(all(w["status"]=="pending" for w in a["windows"][:2]))
        self.assertRaises(ValueError,self.edit,key,"capture")
        self.assertRaises(ValueError,self.call,"stop",id=key,head=key,confirmed=True)

    def test_missed_and_backfill(self):
        key=self.plan()
        self.at=datetime(2026,12,1,15,tzinfo=timezone.utc)
        self.batch()
        self.assertEqual(self.call("report",id=key)["current"][0]["timing"],"missed")
        self.edit(key,"capture")
        row=self.call("report",id=key)["current"][0]
        self.assertEqual(row["timing"],"late")
        self.assertTrue(all(w["triggered"] is None and w["status"]=="late" for w in row["windows"]))

    def test_comment_preserves_plan(self):
        key=self.plan()
        self.at=datetime(2026,12,1,1,tzinfo=timezone.utc)
        self.edit(key,"capture")
        before=ledger.load(self.root,key)
        self.edit(key,"comment",symbol="SIM.US",day="2026-11-30",cause="数据质量")
        self.edit(key,"stop")
        self.assertEqual(ledger.load(self.root,key)[:2],before)
        self.assertTrue(self.call("report",id=key)["stopped"])

    def test_automatic_optin(self):
        key=self.plan()
        self.at=datetime(2026,12,1,1,tzinfo=timezone.utc)
        self.batch()
        api.tick(self.root)
        self.assertEqual(len(ledger.load(self.root,key)),1)
        self.edit(key,"configure",enabled=True)
        api.tick(self.root)
        api.tick(self.root)
        events=ledger.load(self.root,key)
        self.assertEqual(len(events),2)
        self.assertTrue(events[1]["data"]["auto"])
        self.edit(key,"configure",enabled=False)
        self.assertFalse(api.authorized(self.root,key))

    def test_no_autofill_missing_day(self):
        key=self.plan()
        self.edit(key,"configure",enabled=True)
        self.at=datetime(2026,12,1,1,tzinfo=timezone.utc)
        api.tick(self.root)
        self.assertEqual(len(ledger.load(self.root,key)),1)
        self.at=self.at.replace(hour=16)
        self.batch()
        api.tick(self.root)
        self.assertEqual(len(ledger.load(self.root,key)),1)

    def sector_fixture(self):
        name=Path("zettaranc-research/data/sectors.json")
        (self.root/name.parent).mkdir(parents=True)
        copyfile(Path(__file__).resolve().parents[2]/name,self.root/name)

    def test_six_sector_records_reopen_under_strict_cut(self):
        self.sector_fixture()
        codes={"NVDA.US":"compute","LITE.US":"optics","ASML.US":"tools","AMKR.US":"package",
               "TSM.US":"foundry","VRT.US":"power"}
        self.at=datetime(2026,12,18,10,tzinfo=timezone.utc)
        plan=self.plan(symbols=" ".join(codes))
        self.at=self.at.replace(hour=23)
        for symbol in codes:
            b=company_research.sample()
            b.update(identity=company_research.identify(symbol),benchmark="SPY.US",
                     collected="2026-12-18T22:00:00+00:00")
            for k in ("quotes","market"):
                b["data"][k]["bars"][-1]["date"]="2026-12-18"
                b["sources"][k].update(sha256=store.digest(b["data"][k]),received=b["collected"])
            store.save(self.root,b)
        self.edit(plan,"capture")
        rows=self.call("export",id=plan)["current"]
        self.assertEqual(len(rows),6)
        for row in rows:
            p=row["evidence"]
            item=p["sector_record"]
            self.assertEqual(item["sector"],codes[row["symbol"]])
            self.assertTrue(item["strict"] and item["sources"])
            self.assertEqual(p["industry"],item["fingerprint"])
            for source in item["sources"]:
                self.assertLess(source["published"],"2026-12-18")
                self.assertLess(source["collected"][:10],"2026-12-18")
                self.assertTrue(any(x["sha256"]==source["sha256"] for x in p["sources"].values()))
        (self.root/"zettaranc-research/data/sectors.json").unlink()
        self.assertEqual(rows,self.call("report",id=plan)["current"])

    def test_no_late_industry_or_same_day_evidence(self):
        self.sector_fixture()
        day="2026-12-18"
        instant=datetime(2026,12,18,23,tzinfo=timezone.utc)
        record=api.sector_research.record(self.root,"NVDA.US",day,True)
        for change in (dict(published=day),dict(collected=day+"T01:00:00+00:00"),
                       dict(collected="2026-12-19T00:00:00+00:00")):
            altered=dict(record,sources=[*record["sources"][:-1],dict(record["sources"][-1],**change)])
            evidence=dict(replay=False,sources={},risks=[])
            with patch.object(api.sector_research,"record",return_value=altered):
                api.attach_sector(self.root,"NVDA.US",day,instant,evidence)
            self.assertFalse(evidence.get("industry") or evidence["sources"])
            self.assertTrue(evidence["risks"])
        evidence=dict(replay=True,sources={},risks=[])
        with patch.object(api.sector_research,"record",side_effect=AssertionError("晚到回放禁用产业证据")):
            api.attach_sector(self.root,"NVDA.US",day,instant,evidence)
        self.assertFalse(evidence.get("industry"))

    def test_scope(self):
        key=self.plan()
        self.edit(key,"configure",enabled=True)
        with patch.object(ledger,"method",return_value="updated"):
            self.assertRaises(ValueError,api.authorized,self.root,key)
            self.assertRaises(ValueError,self.edit,key,"capture")
            self.assertFalse(self.call("report",id=key)["compatible"])

    def test_integrity(self):
        key=self.plan()
        path=ledger.path(self.root,key)
        log=ledger.load(self.root,key)
        log[0]["data"]["plan"]["cost_bps"]=0
        path.write_bytes(store.enc(log))
        self.assertRaises(ValueError,self.call,"report",id=key)
        self.assertRaises(ValueError,self.call,"report",id="../")
        self.assertIn("error",self.call("state")["items"][0])

    def test_only_new_triggers(self):
        p=dict(rule="B1",guard=True)
        t=dict(last="2026-01-05",conditions={"B1":{"ready":True}},environment="偏强待核",events=[])
        check=lambda:api.judge(t,p,t["last"])[0]
        self.assertIs(check(),False)
        t["events"].append(dict(day=t["last"],label="B1 缩量回撤"))
        self.assertIs(check(),True)
        t["environment"]="防守"
        self.assertIs(check(),False)
        t["environment"]="待核"
        self.assertIsNone(check())

    def test_window_one_price_basis(self):
        key=self.plan()
        self.at=datetime(2026,12,1,1,tzinfo=timezone.utc)
        self.batch()
        self.edit(key,"capture")
        book=ledger.unpack(ledger.load(self.root,key))
        self.at=store.decode_time(book["schedule"][5]["ready"])
        rows={}
        for row in book["schedule"][1:6]:
            for code in ("SIM.US","SPY.US"):
                rows[code,row["day"]]=dict(open=100,high=110,low=95,close=110 if code=="SIM.US" else 100)
        def data(code):
            return rows,"sample",self.at.isoformat()
        res=review.settle(book,self.at,data)
        self.assertEqual(len(res),1)
        item=next(iter(res.values()))
        self.assertAlmostEqual(item["excess"],.098)
        rows.pop(("SPY.US",book["schedule"][3]["day"]))
        self.assertFalse(review.settle(book,self.at,data))
        book["outcomes"]=res
        self.assertFalse(review.settle(book,self.at,data))
        self.assertEqual(next(review.windows(book,self.at))["excess"],.098)


if __name__=="__main__":
    unittest.main()
