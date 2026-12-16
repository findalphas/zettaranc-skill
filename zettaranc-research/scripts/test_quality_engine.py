"""离线检查数据的版本边界、证券身份与基金穿透。全部记录为模拟数据。"""
from copy import deepcopy
from datetime import date, datetime, timezone
import unittest
from unittest.mock import patch

import quality_engine as engine


def row(kind, uid="A", day="2025-12-31", known="2025-12-31T21:30:00Z", **values):
    return dict(kind=kind, id=uid, date=day, known=known, source="离线仿真", **values)


def equity(uid="A", symbol="TEST.US", **kw):
    fields = dict(symbol=symbol, name="模拟证券" + uid, aliases=[], asset="stock", state="listed",
                  market="US", currency="USD", day="2025-01-01", known="2025-01-01T10:00:00Z")
    fields.update(kw)
    return row("identity", uid, **fields)


def holding(uid, weights, **kw):
    return row("holding", uid, members=[dict(id=k, weight=v) for k,v in weights.items()], **kw)


def data(*rows):
    return dict(schema=1, records=list(rows))


def snapshot(*rows, day="2026-06-12", at="2026-06-13T00:00:00Z", strict=False):
    return engine.snapshot(data(*rows), day, at, strict=strict)


class QualityTests(unittest.TestCase):
    def setUp(self):
        network = patch("urllib.request.urlopen", side_effect=AssertionError("禁止联网"))
        network.start()
        self.addCleanup(network.stop)
        self.fund = equity("F", "FUND.US", asset="etf")
        self.stock = equity(aliases=["模拟简称"])
        self.bar = row("bar", close=100, adjusted=100, status="trading", open=99, high=101, low=97)
        self.cal = row("calendar","US",market="US",timezone="America/New_York",open=True,
                       close="16:00",known="2025-01-01T00:00:00Z")

    def test_known_and_effective_boundaries_both_apply(self):
        rename = equity(symbol="NEW.US",day="2026-01-02",known="2026-01-01T16:00:00Z")
        for day, at in [("2026-01-01","2026-01-02T00:00:00Z"),
                        ("2026-01-02","2026-01-01T23:59:59.999999+08:00")]:
            view = snapshot(self.stock, rename, day=day, at=at)
            self.assertEqual(engine.resolve(view,"模拟简称")["symbol"],"TEST.US")
            self.assertEqual(view, snapshot(self.stock,day=day,at=at))
            with self.assertRaises(ValueError):
                engine.resolve(view,"NEW.US")
        new = snapshot(self.stock,rename,day=date(2026,1,2),at=datetime(2026,1,1,16,tzinfo=timezone.utc))
        self.assertEqual(engine.resolve(new,"new")["id"],"A")
        self.assertEqual(engine.resolve(new,"A")["symbol"],"NEW.US")
        with self.assertRaises(ValueError):
            engine.resolve(new,"TEST")

    def test_delisted_and_recycled_code_need_identity(self):
        exit_row = dict(self.stock, date="2026-01-04",known="2026-01-03T20:00:00Z", state="delisted")
        next_listing = equity("B", day="2026-01-05",known="2026-01-03T21:00:00Z")
        view = snapshot(self.stock,exit_row,next_listing)
        self.assertEqual(engine.resolve(view,"A")["state"],"delisted")
        self.assertIn("退市", str(view["issues"]))
        with self.assertRaisesRegex(ValueError,"多个"):
            engine.resolve(view,"TEST.US")

    def test_alias_collision_and_market_normalization(self):
        cn = equity("C","600123.SH",market="CN",currency="CNY",aliases=["模拟简称"])
        hk = equity("H","0001.HK",market="HK",currency="HKD")
        kr = equity("K","009999.KS",market="KR",currency="KRW")
        view = snapshot(cn,hk,kr,self.stock)
        with self.assertRaisesRegex(ValueError, "多个"):
            engine.resolve(view,"模拟简称")
        for code, uid in [("600123.SS","C"),("1.hk","H"),("009999.KS","K"),("模拟证券A","A")]:
            self.assertEqual(engine.resolve(view,code)["id"],uid)

    def test_revision_without_future_adjustment(self):
        revised = dict(self.bar, adjusted=50, known="2026-01-02T12:00:00Z")
        split = row("action",day="2026-01-02",action="split",value=2)
        before = snapshot(self.stock,self.bar,revised,split,day="2025-12-31",at="2026-01-01T00:00:00Z")
        self.assertEqual([x["kind"] for x in before["records"]],["identity","bar"])
        self.assertEqual(before["records"][-1]["adjusted"],100)
        after = snapshot(split,revised,self.stock,self.bar)
        new = next(x for x in after["records"] if x["kind"]=="bar")
        self.assertEqual((new["close"],new["adjusted"],new["version"]),(100,50,2))
        self.assertEqual(new["first_known"], self.bar["known"])
        self.assertEqual(new["previous_known"], self.bar["known"])
        self.assertNotEqual(new["sha256"],before["records"][-1]["sha256"])
        self.assertEqual(after,snapshot(self.stock,self.bar,revised,split))

    def test_revision_with_collection_cutoff(self):
        initial = dict(self.bar,collected="2026-01-01T00:00:00Z")
        revision = dict(self.bar,known="2026-01-03T00:00:00Z",adjusted=90,collected="2026-03-01T00:00:00Z")
        as_of = "2026-01-31T00:00:00Z"
        self.assertEqual(snapshot(initial,revision,at=as_of)["records"][0]["adjusted"],90)
        self.assertEqual(snapshot(initial,revision,at=as_of,strict=True)["records"][0]["adjusted"],100)
        self.assertFalse(snapshot(self.bar,strict=True)["records"])

    def test_calendar_cross_year_and_closure_correction(self):
        closed = dict(self.cal,date="2026-01-01",open=False,close=None)
        reopen = dict(closed, open=True,close="13:00",known="2026-01-01T14:00:00Z")
        rows = [self.cal,closed,reopen]
        self.assertEqual(len(snapshot(*rows,day="2025-12-31")["records"]),1)
        self.assertFalse(snapshot(*rows,at="2026-01-01T13:59:59Z")["records"][-1]["open"])
        self.assertEqual(snapshot(*rows,at="2026-01-01T14:00:00Z")["records"][-1]["close"],"13:00")

    def test_calendar_conflicts_and_missing_dates(self):
        self.assertFalse(snapshot(self.stock,self.cal,self.bar)["issues"])
        for calendar, message in [(None,"缺"),(dict(self.cal,open=False,close=None),"休市"),
                                  (dict(self.cal,close="17:00"),"收市")]:
            rows = [self.stock,self.bar] + ([calendar] if calendar else [])
            self.assertIn(message,str(snapshot(*rows)["issues"]))

    def test_financial_metrics_have_independent_revisions(self):
        revenue = row("financial",metric="营收",value=200,currency="USD")
        loss = dict(revenue,metric="净利润",value=-4)
        update = dict(revenue,known="2026-01-05T00:00:00Z",value=175)
        view = snapshot(revenue,update,loss,self.stock)
        self.assertEqual({r["metric"]:r["value"] for r in view["records"] if r["kind"]=="financial"},
                         {"营收":175,"净利润":-4})
        earlier = snapshot(revenue,loss,update,at="2026-01-04T23:59:59Z")
        self.assertEqual(len(earlier["history"]),2)
        self.assertEqual(len(snapshot(row("action",action="split",value=3),
                                      row("action",action="dividend",value=1))["records"]),2)

    def test_missing_and_suspended_do_not_fill(self):
        for status in ("suspended","missing"):
            stub = row("bar",day="2026-01-03",known="2026-01-04T00:00:00Z",
                       status=status,close=None,adjusted=None,reason="当天无成交")
            view = snapshot(self.stock,self.bar,stub)
            self.assertIsNone(view["records"][-1]["close"])
            self.assertIn("当天无成交",str(view["issues"]))
            with self.assertRaises(ValueError):
                snapshot(dict(stub,close=100))
            with self.assertRaises(ValueError):
                snapshot(dict(stub,reason=" "))

    def test_rebalance_replaces_full_table_no_backfill(self):
        old = holding("F",{"A":.8})
        new = holding("F",{"B":1},day="2026-01-10",known="2026-01-11T00:00:00Z")
        rows = [self.fund,self.stock,equity("B","B.US"),old,new]
        for day, at, weights in [("2025-12-30","2026-01-15T00:00:00Z",{}),
                                 ("2026-01-09","2026-01-15T00:00:00Z",{"A":.8}),
                                 ("2026-01-10","2026-01-10T22:00:00Z",{"A":.8}),
                                 ("2026-01-10","2026-01-11T00:00:00Z",{"B":1})]:
            view = snapshot(*rows, day=day,at=at)
            result = engine.lookthrough(view,"F")
            self.assertEqual(result["weights"],weights)
            self.assertAlmostEqual(result["uncovered"],1-sum(weights.values()))

    def test_nested_funds_aggregate_overlap_and_unknown(self):
        child = equity("B","B.US",asset="etf")
        view = snapshot(self.stock,self.fund,child,holding("F",{"A":.2,"B":.5}),
                        holding("B",{"A":.6,"MISSING":.4}))
        result = engine.lookthrough(view,"F")
        self.assertEqual(result["weights"],{"A":.5})
        self.assertEqual(result["uncovered"],.5)
        self.assertIn("MISSING",str(result["issues"]))

    def test_cycles_and_delisted_never_renormalize(self):
        view = snapshot(self.fund,equity("B","SUB.US",asset="etf"),self.stock,
                        equity("D","OLD.US",state="delisted"),holding("F",{"B":.5,"D":.5}),
                        holding("B",{"F":.6,"A":.4}))
        result = engine.lookthrough(view,"F")
        self.assertEqual(result["weights"],{"A":.2})
        self.assertEqual(result["uncovered"],.8)
        self.assertIn("循环",str(result["issues"]))
        self.assertIn("退市",str(result["issues"]))

    def test_weights_nonfinite_duplicate_and_overflow(self):
        for weight in (-.1,1.01,False,float("nan"),float("inf"),10**800):
            with self.assertRaises(ValueError):
                snapshot(holding("F",{"A":weight}))
        with self.assertRaises(ValueError):
            snapshot(holding("F",{"A":.51,"B":.5}))
        member = dict(id="A",weight=.1)
        with self.assertRaises(ValueError):
            snapshot(row("holding",members=[member,member]))

    def test_bad_fields_and_conflicting_revisions(self):
        for bad in [dict(self.stock,symbol="600123.SH"),dict(self.stock, currency="CNY"),
                    dict(self.bar,close=True),dict(self.bar,open=102),dict(self.bar,low=101),
                    dict(self.bar,adjusted=None),dict(self.bar,known="2026-01-01T10:00"),
                    dict(self.cal,timezone="Asia/Seoul"),dict(self.cal,open=1),dict(self.cal,close="26:99"),
                    dict(self.bar,source=""),dict(self.bar,known="2025-12-01T12:00:00Z"),
                    dict(self.bar,collected="2025-01-01T00:00:00Z"),
                    row("financial",metric="收入",currency="USD",value=None),
                    dict(self.bar,extra=1),dict(self.bar,date="2026-02-30")]:
            with self.assertRaises(ValueError):
                snapshot(self.stock,bad)
        with self.assertRaisesRegex(ValueError,"重复"):
            snapshot(self.bar,dict(self.bar,known="2026-01-01T05:30+08:00",adjusted=10))

    def test_flow_identity_and_currency_checks(self):
        flow = row("flow","F",currency="USD",subscription=100,redemption=120)
        self.assertEqual(snapshot(self.fund,flow)["records"][-1]["redemption"],120)
        for bad in (dict(flow,subscription=-1),dict(flow,redemption=True),dict(flow,currency="CNY")):
            with self.assertRaises(ValueError):
                snapshot(self.fund,bad)
        with self.assertRaises(ValueError):
            snapshot(self.stock,dict(flow,id="A"))

    def test_view_never_mutates_import(self):
        dataset = data(self.stock,self.fund,holding("F",{"A":1}))
        untouched = deepcopy(dataset)
        view = engine.snapshot(dataset,"2026-01-01","2026-01-01T00:00Z")
        view["records"][-1]["members"][0]["weight"]=.4
        self.assertEqual(dataset,untouched)


if __name__ == "__main__":
    unittest.main()
