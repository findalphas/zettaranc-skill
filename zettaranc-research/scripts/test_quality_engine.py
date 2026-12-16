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


class StatementTests(unittest.TestCase):
    def setUp(self):
        self.stock = equity()
        basis = dict(unit=1000000, currency="USD", standard="US-GAAP", scope="consolidated",
                     revenue=80, net_income=8, fcff=-2)
        self.actual = row("statement", known="2026-02-04T12:00:00Z", period="FY", **basis,
                          equity=50, cfo=10, capex=13, ebitda=20, cash=7, debt=12,
                          minority=2, preferred=0, shares=2)
        self.estimate = row("estimate", day="2026-12-31", known="2026-03-01T00:00:00Z",
                            collected="2026-03-01T00:35:00Z", **basis)

    def test_distinct_periods_and_restatement(self):
        rows = [dict(self.actual, period=p) for p in ("FY", "Q", "TTM", "YTD")]
        change = dict(self.actual, known="2026-02-05T11:00:00Z", net_income=-4,
                      fcff=None, reason="修订后待重算")
        rows.extend((self.stock, change))
        prior = snapshot(*rows, at="2026-02-05T10:59:59Z")
        self.assertEqual([r["fcff"] for r in prior["records"] if r["kind"]=="statement"], [-2]*4)
        now = snapshot(*rows, at=change["known"])
        by_period = {r["period"]: r for r in now["records"] if r["kind"]=="statement"}
        self.assertEqual(len(by_period), 4)
        self.assertEqual(by_period["FY"]["version"], 2)
        self.assertIsNone(by_period["FY"]["fcff"])
        self.assertEqual(by_period["TTM"]["net_income"], 8)
        self.assertIn("待重算", str(now["issues"]))
        self.assertEqual(now, snapshot(*reversed(rows), at=change["known"]))

    def test_statement_does_not_leak_through_period_end(self):
        for d, t in [("2025-12-30", "2026-05-01T00:00:00Z"), ("2026-05-01", "2026-02-04T11:59:59Z")]:
            self.assertEqual(snapshot(self.stock, self.actual, day=d, at=t),
                             snapshot(self.stock, day=d, at=t))
        # 北京已跨年，但纽约仍未过报告期末。
        with self.assertRaisesRegex(ValueError, "报告期"):
            snapshot(self.stock, dict(self.actual, known="2026-01-01T12:59:59+08:00"))
        with self.assertRaisesRegex(ValueError, "报告期"):
            snapshot(dict(self.actual, known="2025-12-21T00:00:00Z"))
        snapshot(self.stock, dict(self.actual, known="2026-01-01T13:00:00+08:00"))

    def test_forecasts_use_publication_day_in_beijing(self):
        changed = dict(self.estimate, known="2026-06-11T16:00:00Z", net_income=13,
                       collected="2026-06-12T03:00:00Z")
        rows = [self.estimate, changed]
        self.assertEqual(snapshot(*rows,day="2026-06-11"), snapshot(self.estimate))
        just_before = snapshot(*rows,at="2026-06-11T23:59:59.999999+08:00")
        self.assertEqual(just_before["records"][0]["net_income"], 8)
        new = snapshot(*rows,at=changed["known"])["records"][0]
        self.assertEqual((new["version"],new["net_income"]), (2,13))
        self.assertEqual(new["previous_known"], self.estimate["known"])
        self.assertEqual(snapshot(*rows,at=changed["known"],strict=True)["records"][0]["net_income"], 8)
        self.assertEqual(snapshot(*rows,at=changed["collected"],strict=True)["records"][0], new)
        missing = dict(changed)
        del missing["collected"]
        self.assertEqual(snapshot(missing,strict=True)["records"], [])

    def test_forecasts_by_target_and_natural_key(self):
        other = dict(self.estimate, date="2027-12-31", net_income=1)
        self.assertEqual(len(snapshot(self.estimate, other)["records"]), 2)
        with self.assertRaisesRegex(ValueError, "重复"):
            snapshot(self.estimate, dict(self.estimate, known="2026-03-01T08:00:00+08:00", net_income=10))
        with self.assertRaisesRegex(ValueError, "重复"):
            snapshot(self.actual, dict(self.actual, unit=1))

    def test_bad_financial_fields_rejected(self):
        for item in [self.actual, self.estimate]:
            for patch in (dict(unit=True), dict(unit=1.5), dict(unit=10), dict(currency="usd"),
                          dict(standard="gaap"), dict(scope="group"), dict(revenue=True),
                          dict(fcff=float("inf")), dict(net_income=None), dict(extra=1)):
                with self.assertRaises(ValueError, msg=str(patch)):
                    snapshot(self.stock, dict(item, **patch))
            with self.assertRaisesRegex(ValueError, "仅适用于股票"):
                snapshot(dict(self.stock,asset="etf"), item)
            incomplete = dict(item)
            del incomplete["fcff"]
            with self.assertRaisesRegex(ValueError, "字段"):
                snapshot(self.stock, incomplete)
        for patch in (dict(shares=0), dict(capex=-1), dict(cash=-2), dict(debt=-1),
                      dict(preferred=-3), dict(period="Q4")):
            with self.assertRaises(ValueError, msg=str(patch)):
                snapshot(self.stock, dict(self.actual, **patch))

    def test_currency_diagnostics_and_missing_values(self):
        actual = dict(self.actual, currency="EUR", cfo=None, reason="暂无经营现金流", net_income=-3)
        forecast = dict(self.estimate, currency="CNY", net_income=None, reason="撤回盈利预测")
        view = snapshot(self.stock, actual, forecast)
        for message in ("暂无经营现金流", "撤回盈利预测", "财报与证券币种不同", "预测与证券币种不同"):
            self.assertIn(message, str(view["issues"]))
        self.assertIsNone(view["records"][-1]["net_income"])


class SupplyTests(unittest.TestCase):
    def setUp(self):
        self.stock = equity()
        self.supply = row("supply", known="2026-01-03T02:00Z", product="DRAM", spec="规格甲",
                          currency="USD", volume_unit="GB", spot=5, contract=6, asp=5.8, shipments=2000,
                          inventory=210, capacity=2200, capex=12000, unit_cost=3.2, collected="2026-01-04T02:00Z")
        self.deal = row("commitment", deal="C1", customer="虚构客户甲", product="HBM",
                        instrument="prepayment", status="signed", currency="USD",
                        amount=10000, new_shares=None, strike=None, terms="模拟可退预付款条款")

    def test_product_key_full_revision_and_visibility(self):
        other = dict(self.supply, product="NAND")
        revised = dict(self.supply, spec="规格乙", known="2026-01-07T09:00:00+08:00",
                       spot=None, reason="新规格无现货", collected="2026-01-07T11:00:00+08:00")
        rows = [self.supply, other, revised]
        cutoff = "2026-01-07T10:30:00+08:00"
        view = snapshot(*rows, at=cutoff)
        self.assertEqual(view, snapshot(*reversed(rows), at=cutoff))
        by_product = {x["product"]: x for x in view["records"]}
        self.assertEqual(len(view["records"]), 2)
        self.assertIsNone(by_product["DRAM"]["spot"])
        self.assertEqual(by_product["DRAM"]["version"], 2)
        self.assertEqual(by_product["NAND"]["version"], 1)
        self.assertEqual(snapshot(*rows, at=cutoff, strict=True), snapshot(*rows[:2], at=cutoff, strict=True))
        self.assertEqual(snapshot(*rows, at=revised["collected"], strict=True), view)
        self.assertEqual(snapshot(*rows, day="2025-12-30")["history"], [])
        self.assertEqual(snapshot(*rows, at="2026-01-03T01:59:59Z")["history"], [])

    def test_month_end_and_exchange_time(self):
        leap = dict(self.supply, date="2024-02-29")
        snapshot(leap)
        for invalid in (dict(leap, date="2024-02-28"), dict(leap, date="2024-02-30"),
                        dict(self.supply, known="2025-12-30T23:59:00Z")):
            with self.assertRaises(ValueError):
                snapshot(invalid)
        with self.assertRaisesRegex(ValueError, "当地月末"):
            snapshot(self.stock, dict(self.supply, known="2025-12-31T12:59:59+08:00"))
        snapshot(self.stock, dict(self.supply, known="2025-12-31T13:00:00+08:00"))

    def test_observation_missing_and_numeric_bounds(self):
        for field in engine.SUPPLY.split():
            for value in (-1, True, float("nan"), float("inf"), "4", None):
                with self.assertRaises(ValueError, msg=(field,value)):
                    snapshot(dict(self.supply, **{field: value}))
            snapshot(dict(self.supply, reason="缺项待核", **{field: None}))
            zero = dict(self.supply, **{field: 0})
            if field in ("spot", "contract", "asp"):
                with self.assertRaises(ValueError):
                    snapshot(zero)
            else:
                snapshot(zero)
        for changes in (dict(product="OTHER"),dict(spec=""),dict(volume_unit=" "),dict(currency="usd"),
                        dict(unknown=1)):
            with self.assertRaises(ValueError):
                snapshot(dict(self.supply, **changes))

    def test_equity_only(self):
        fund = dict(self.stock, asset="etf")
        for row_data in (self.supply, self.deal):
            with self.assertRaisesRegex(ValueError, "仅适用于股票"):
                snapshot(fund, row_data)

    def test_event_effective_day_and_latest_revision(self):
        second = dict(self.deal, deal="C2")
        paid = dict(self.deal, date="2026-04-15", known="2026-04-15T01:00:00Z", status="paid")
        partial = dict(paid, known="2026-04-15T10:00:00Z", amount=5000)
        rows = [self.deal, second, paid, partial]
        self.assertEqual(snapshot(*rows, day="2026-04-14"), snapshot(*rows[:2]))
        view = snapshot(*rows, day=paid["date"], at=partial["known"])
        self.assertEqual(len(view["records"]), 3)
        self.assertEqual(len(view["history"]), 4)
        self.assertEqual(view["records"][-1]["amount"], 5000)
        self.assertEqual(view["records"][-1]["previous_known"], paid["known"])
        self.assertEqual(snapshot(*rows, at=paid["known"])["records"][-1]["amount"], 10000)

    def test_deal_identity_and_conflicts(self):
        for changed in (dict(instrument="contract"), dict(customer="虚构客户乙")):
            for day in (self.deal["date"], "2026-01-20"):
                event = dict(self.deal, **changed, date=day, known="2026-01-20T10:00Z")
                with self.assertRaisesRegex(ValueError, "交易编号"):
                    snapshot(self.deal, event)
                snapshot(self.deal, dict(event, id="B"))
        for item in (self.supply, self.deal):
            changed = dict(item, source="转载同一版本")
            with self.assertRaisesRegex(ValueError, "重复"):
                snapshot(item, changed)

    def test_instrument_fields_do_not_cross(self):
        for instrument in ("prepayment", "expansion", "contract"):
            for extra in [dict(strike=0), dict(new_shares=0), dict(new_shares=1, strike=1)]:
                with self.assertRaises(ValueError):
                    snapshot(dict(self.deal, instrument=instrument, **extra))
        with self.assertRaises(ValueError):
            snapshot(dict(self.deal, instrument="financing", strike=1))
        snapshot(dict(self.deal, instrument="financing", new_shares=100))
        snapshot(dict(self.deal, instrument="warrant", strike=0, new_shares=100, amount=None))

    def test_commitment_unknown_amount_and_invalid_fields(self):
        result = snapshot(dict(self.deal, product="晶圆代工", amount=None))
        self.assertIsNone(result["records"][0]["amount"])
        for key in ("amount", "new_shares", "strike"):
            for value in (False, -1, float("nan"), float("inf"), "30"):
                with self.assertRaises(ValueError):
                    snapshot(dict(self.deal, instrument="warrant", **{key:value}))
        for changes in (dict(status="rumor"),dict(instrument="sales"),dict(currency="US"),dict(terms=""),
                        dict(deal=""),dict(customer=" "),dict(product=None),dict(fields={})):
            with self.assertRaises(ValueError):
                snapshot(dict(self.deal, **changes))


class EventTests(unittest.TestCase):
    def setUp(self):
        self.stock = equity(collected="2025-01-01T12:00Z")
        self.release = row("event", event="A1", category="earnings", role="release",
                           headline="模拟首发", detail="教学样本", metric="每股利润", unit="美元/股",
                           direction="higher", actual=2, related=[])
        self.expect = row("expectation", event="A1", metric="每股利润", unit="美元/股", value=1.7,
                          known="2025-12-31T19:00Z")

    def test_formal_chain_reposts_and_related_ids(self):
        revision = dict(self.release, date="2026-01-02", known="2026-01-02T14:00Z",
                        role="revision", actual=1.85)
        withdrawn = dict(revision, known="2026-01-02T15:00Z", role="withdrawn", actual=None)
        repost = dict(self.release, role="repost", known="2025-12-31T21:31:00Z")
        other = dict(self.release, event="A2", related=["A1"], actual=None)
        items = [self.stock, self.release, other, repost, dict(repost, source="独立转载渠道"),
                 revision, withdrawn]
        view = snapshot(*items)
        self.assertEqual(view, snapshot(*reversed(items)))
        self.assertEqual(len(view["history"]), 7)
        self.assertEqual(len(view["records"]), 5)
        self.assertEqual(sum(r.get("role") == "repost" for r in view["records"]), 2)
        self.assertEqual(sum(r.get("role") == "release" for r in view["history"]), 2)
        last = view["records"][-1]
        self.assertEqual((last["role"], last["version"]), ("withdrawn", 3))
        self.assertIsNone(last["actual"])
        self.assertEqual(last["first_known"], self.release["known"])
        self.assertEqual(last["previous_known"], revision["known"])
        self.assertEqual(snapshot(*items, day="2025-12-31"), snapshot(*items[:-2]))
        self.assertEqual(snapshot(*items, at=revision["known"]), snapshot(*items[:-1]))

    def test_strict_partial_evidence_does_not_promote_reposts(self):
        release = dict(self.release, collected="2025-12-31T21:55Z")
        repost = dict(self.release, role="repost", known="2025-12-31T21:31Z",
                      collected="2025-12-31T21:32Z")
        now = "2025-12-31T21:35Z"
        view = snapshot(self.stock, release, repost, at=now, strict=True)
        self.assertEqual(view, snapshot(self.stock, repost))
        self.assertIn("缺当时可见的正式首发", str(view["issues"]))
        self.assertFalse(snapshot(self.stock, release, repost, at=now)["issues"])
        self.assertFalse(snapshot(self.stock, release, repost, at=release["collected"], strict=True)["issues"])

    def test_one_official_publication_per_security_and_sequence(self):
        second = dict(self.release, known="2026-01-02T14:00Z", date="2026-01-02")
        with self.assertRaisesRegex(ValueError, "首发"):
            snapshot(self.stock, second, self.release)
        for role in ("revision", "repost", "withdrawn"):
            with self.assertRaisesRegex(ValueError, "首发"):
                snapshot(self.stock, dict(self.release, role=role), second)
        batch = snapshot(self.stock, self.release, equity("B", "ALT.US"), dict(second, id="B"))
        self.assertEqual(len(batch["records"]), 4)
        repost = dict(self.release, role="repost")
        self.assertEqual(len(snapshot(self.stock, self.release, repost)["records"]), 3)
        with self.assertRaisesRegex(ValueError, "重复"):
            snapshot(self.stock, repost, dict(repost, headline="同渠道时刻冲突"))

    def test_expectation_cross_day_revisions_and_simultaneous_conflict(self):
        later = dict(self.expect, date="2026-01-02", known="2026-01-02T09:00:00-05:00", value=1.9)
        other = dict(self.expect, event="A2", value=None, reason="未见可核预期")
        with self.assertRaisesRegex(ValueError, "重复"):
            snapshot(self.stock, later, dict(later, known="2026-01-02T14:00Z", source="另一份预期"))
        items = [self.stock, self.expect, other, self.release, later]
        self.assertEqual(snapshot(*items, at="2026-01-02T13:59:59.999999Z"), snapshot(*items[:-1]))
        view = snapshot(*items)
        self.assertEqual([r["value"] for r in view["history"] if r["kind"] == "expectation"], [1.7, None, 1.9])
        self.assertEqual(view["records"][-1]["version"], 2)
        self.assertIn("未见可核预期", str(view["issues"]))

    def test_exchange_date_and_timestamp_must_agree(self):
        for r in (self.release, self.expect):
            early = dict(r, known="2026-01-01T12:59:59+08:00")
            self.assertEqual(snapshot(self.stock, early)["records"][-1]["date"], "2025-12-31")
            with self.assertRaisesRegex(ValueError, "当地日期"):
                snapshot(self.stock, dict(early, known="2026-01-01T13:00:00+08:00"))
            with self.assertRaisesRegex(ValueError, "证券身份"):
                snapshot(early)
        korea = equity("K", "000123.KS", market="KR", currency="KRW")
        local = dict(self.release, id="K", known="2025-12-30T15:00Z")
        self.assertEqual(snapshot(korea, local)["records"][-1]["date"], "2025-12-31")

    def test_ny_daylight_saving_transition_and_naive_clocks(self):
        for stamp, local in [("03-08T04:30", "03-07T23:30:00-05:00"),
                             ("03-08T06:59", "03-08T01:59:00-05:00"),
                             ("03-08T07:00", "03-08T03:00:00-04:00"),
                             ("11-01T04:30", "11-01T00:30:00-04:00"),
                             ("11-01T05:30", "11-01T01:30:00-04:00"),
                             ("11-01T06:30", "11-01T01:30:00-05:00")]:
            known = "2026-" + stamp + "Z"
            self.assertEqual(engine.event_local("US", known).isoformat(), "2026-" + local)
            self.assertEqual(engine.event_local("US", engine._instant(known)).isoformat(), "2026-" + local)
        for item in (datetime(2026, 1, 1), "2026-01-01T10:00", "2006-01-01T11:30Z"):
            with self.assertRaises(ValueError):
                engine.event_local("US", item)

    def test_event_fields_and_numerical_bounds(self):
        for r in (self.release, self.expect):
            field = "actual" if r["kind"] == "event" else "value"
            for bad in ("123", True, float("nan"), float("inf")):
                with self.assertRaises(ValueError):
                    snapshot(self.stock, dict(r, **{field: bad}))
            for value in (0, -1):
                snapshot(self.stock, dict(r, **{field: value}))
            for changes in (dict(event="A/B"), dict(unit=""), dict(metric=None), dict(extra=1)):
                with self.assertRaises(ValueError):
                    snapshot(self.stock, dict(r, **changes))
        with self.assertRaisesRegex(ValueError, "预期缺失"):
            snapshot(self.stock, dict(self.expect, value=None))
        for change in (dict(related=["A1"]), dict(related=["A2", "A2"]), dict(related=[{}]),
                       dict(related="A3"), dict(category="tweet"), dict(direction="long"),
                       dict(detail=""), dict(headline=" "), dict(role="final")):
            with self.assertRaises(ValueError):
                snapshot(self.stock, dict(self.release, **change))

    def test_calendar_optional_start_and_early_close(self):
        cal = row("calendar", "US", market="US", timezone="America/New_York", open=True, close="13:00")
        self.assertNotIn("start", snapshot(cal)["records"][0])
        self.assertEqual(snapshot(dict(cal, start="09:30"))["records"][0]["start"], "09:30")
        snapshot(dict(cal, open=False, start=None, close=None))
        for start in ("14:00", "12:60", "13:00", "9:30", None, 4):
            with self.assertRaises(ValueError):
                snapshot(dict(cal, start=start))
        with self.assertRaises(ValueError):
            snapshot(dict(cal, open=False, start="09:00", close=None))


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.fund = equity("F", "FUND.US", asset="etf")
        self.stock = equity()
        self.pool = row("universe", "F", members=[dict(id="A", sector="模拟制造")])
        self.tape = row("tape", method="模拟成交方向", currency="USD", turnover=100,
                        net_flow=-20, band_low=31, band_high=34, holders=500)
        self.cal = row("calendar", "US", market="US", timezone="America/New_York", open=True,
                       start="09:30", close="16:00", known="2025-01-01T00:00:00Z")

    def test_universe_is_not_an_etf_holding(self):
        s = snapshot(self.stock, self.pool, self.fund)
        self.assertFalse(s["issues"])
        self.assertEqual(engine.lookthrough(s, "F")["uncovered"], 1)
        self.assertEqual(engine._latest(s, "universe")["F"]["members"], self.pool["members"])
        mixed = snapshot(self.stock, self.pool, self.fund, holding("F", {"A":.25}))
        self.assertEqual(engine.lookthrough(mixed, "F")["weights"], {"A":.25})

    def test_pool_constraints(self):
        for member_set in ([], {}, [{"id":"A","sector":""}], [{"id":"A","sector":True}],
                           [{"id":"A","sector":"制造","weight":.5}], [{"id":"A","weight":.1}],
                           [{"id":"A","sector":"甲"}, {"id":"A","sector":"乙"}]):
            with self.subTest(members=member_set), self.assertRaises(ValueError):
                snapshot(self.fund, self.stock, dict(self.pool, members=member_set))
        snapshot(self.fund, dict(self.pool, members=[], reason="尚未披露"))

    def test_pool_market_and_asset(self):
        for other in (dict(self.stock, asset="etf"),
                      equity("A","000660.KS",market="KR",currency="KRW")):
            with self.assertRaisesRegex(ValueError, "同市场股票"):
                snapshot(other, self.fund, self.pool)
        with self.assertRaisesRegex(ValueError, "基准"):
            snapshot(self.stock, dict(self.pool, id="A"))
        with self.assertRaisesRegex(ValueError, "身份"):
            snapshot(self.stock, self.pool)

    def test_pool_missing_member_keeps_denominator(self):
        for extras in ([], [dict(self.stock, state="delisted")], [dict(self.stock, date="2026-01-04")]):
            s = snapshot(self.fund, self.pool, *extras)
            self.assertIn("缺生效日在市身份", str(s["issues"]))
            self.assertEqual(len(engine._latest(s, "universe")["F"]["members"]), 1)

    def test_pool_revision_and_effective_day(self):
        revised = dict(self.pool, members=[dict(id="A", sector="修订")], known="2025-12-31T22:00:00Z")
        next_month = dict(self.pool, date="2026-01-02", members=[], reason="新一期未更新")
        def at(day, end):
            s = snapshot(self.fund, self.stock, next_month, revised, self.pool, day=day, at=end)
            return engine._latest(s, "universe")["F"]
        self.assertEqual(at("2025-12-31", "2025-12-31T21:59:00Z")["members"], self.pool["members"])
        self.assertEqual(at("2025-12-31", "2026-01-02T22:00:00Z")["members"], revised["members"])
        self.assertEqual(at("2026-01-02", "2026-01-02T22:00:00Z")["members"], [])
        with self.assertRaisesRegex(ValueError, "冲突"):
            snapshot(self.fund, self.stock, self.pool, dict(revised, known=self.pool["known"]))

    def test_tape_numbers_and_units(self):
        for change in (dict(holders=0), dict(holders=False), dict(holders=2.5), dict(net_flow=True),
                       dict(net_flow=-101), dict(net_flow=101), dict(turnover=-1),
                       dict(turnover=float("inf")), dict(net_flow=float("nan")), dict(method=""),
                       dict(band_low=0), dict(band_high=-2), dict(band_low=40), dict(currency="CNY"),
                       dict(chip_low=.2, chip_high=.3)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                snapshot(self.stock, self.cal, dict(self.tape, **change))
        for value in (-100,0,100):
            snapshot(self.stock, self.cal, dict(self.tape, net_flow=value))
        snapshot(self.stock, self.cal, dict(self.tape, turnover=0, net_flow=0))

    def test_tape_missing_values_and_pair(self):
        for key in ("net_flow", "turnover", "band_low", "band_high", "holders"):
            with self.assertRaisesRegex(ValueError, "缺失"):
                snapshot(self.stock, self.cal, dict(self.tape, **{key:None}))
        with self.assertRaisesRegex(ValueError, "成对"):
            snapshot(self.stock, self.cal, dict(self.tape, band_low=None, reason="缺下沿"))
        missing = dict(self.tape, band_low=None, band_high=None, holders=None, net_flow=None, reason="仅成交额")
        s = snapshot(self.stock, self.cal, missing)
        self.assertIn("仅成交额", str(s["issues"]))
        self.assertIsNone(engine._latest(s, "tape")["A"]["net_flow"])

    def test_tape_stock_and_trading_day(self):
        with self.assertRaisesRegex(ValueError, "身份"):
            snapshot(self.tape, self.cal)
        with self.assertRaisesRegex(ValueError, "股票"):
            snapshot(self.fund, dict(self.tape, id="F"), self.cal)
        with self.assertRaisesRegex(ValueError, "交易日"):
            snapshot(self.stock, dict(self.tape, known="2025-12-31T04:00:00Z"))
        with self.assertRaisesRegex(ValueError, "休市"):
            snapshot(self.stock, self.tape, dict(self.cal, open=False, start=None, close=None))
        self.assertIn("缺可核开市日历", str(snapshot(self.stock, self.tape)["issues"]))

    def test_tape_clock_uses_available_close(self):
        early = dict(self.tape, known="2025-12-31T20:59:59Z")
        with self.assertRaisesRegex(ValueError,"早于当地收市"):
            snapshot(early, self.stock, self.cal)
        snapshot(self.stock, self.cal, dict(self.tape, known="2025-12-31T21:00:00Z"))
        first = dict(self.cal, close="13:00")
        revised = dict(self.cal, known="2025-12-31T22:00:00Z")
        v = snapshot(self.stock, first, early, revised, at="2025-12-31T21:30:00Z")
        self.assertFalse(v["issues"])
        v = snapshot(self.stock, first, early, revised)
        self.assertIn("早于当前可见的收市", str(v["issues"]))

    def test_tape_revision_is_complete(self):
        original = dict(self.tape, collected="2025-12-31T21:35:00Z")
        new = dict(self.tape, known="2025-12-31T22:00:00Z", collected="2025-12-31T22:30:00Z",
                   net_flow=None, reason="提供方撤销方向判断")
        def take(strict):
            s = snapshot(self.stock, new, original, self.cal, strict=strict, at="2025-12-31T22:15:00Z")
            return engine._latest(s, "tape")["A"]
        self.assertIsNone(take(False)["net_flow"])
        self.assertEqual(take(False)["version"], 2)
        self.assertEqual(take(True)["net_flow"], -20)
        self.assertEqual(take(True)["version"], 1)
        with self.assertRaisesRegex(ValueError, "冲突"):
            snapshot(self.stock, self.tape, dict(self.tape, method="重复口径"))


if __name__ == "__main__":
    unittest.main()
