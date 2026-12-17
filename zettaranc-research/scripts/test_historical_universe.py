"""全球历史池与交易路径。所有测试离线，不读取任何用户缓存。"""
import io
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import historical_universe as ui
import universe_metrics as calc
import universe_recovery as rescue
import universe_sources as src


def days(n=23):
    return [str(date(2025,1,2)+timedelta(days=i)) for i in range(n)]


def bars(dates):
    return {d:dict(o=100+i,l=99+i,h=101+i,c=100+i) for i,d in enumerate(dates)}


class SourceTest(unittest.TestCase):
    def test_prior_announcement_only_effective_on_23(self):
        previous={"QRVO","AMTM","CTLT","AAPL"}
        self.assertEqual(src.us_rebalance(previous,"2024-12-21"),previous)
        self.assertEqual(src.us_rebalance(previous,"2024-12-23"),{"AAPL","LII","APO","WDAY"})
        with self.assertRaises(ValueError):
            src.us_rebalance({"CTLT"},"2024-12-23")

    def test_shanghai_pagination_and_prior_exits(self):
        stock=[dict(A_STOCK_CODE=str(600000+i),LIST_DATE="20230101") for i in range(401)]
        history=[dict(A_STOCK_CODE="603000",LIST_DATE="20200101",DELIST_DATE="20250507"),
                 dict(A_STOCK_CODE="603002",LIST_DATE="20200101",DELIST_DATE="20241231")]
        def encode(items):
            return json.dumps(dict(result=items,pageHelp=dict(total=len(items))))
        raw=dict(sh1=encode(stock),sh8=encode([dict(A_STOCK_CODE="688001",LIST_DATE="20250103")]),shd=encode(history))
        pool,exits,_=src.universe("SH",raw)
        self.assertIn("603000.SS",pool)
        self.assertEqual(exits,{"603000.SS":"2025-05-07"})
        self.assertNotIn("603002.SS",pool)
        self.assertNotIn("688001.SS",pool)
        raw["sh1"]=raw["sh1"].replace('"total": 401','"total": 402')
        with self.assertRaises(ValueError):
            src.universe("SH",raw)

    def test_sampling_is_order_independent_and_retains_all(self):
        pool="AAPL INTC JNPR DFS".split()
        self.assertEqual(src.selection(pool,2),src.selection(reversed(pool),2))
        self.assertEqual(set(src.selection(pool,0)),set(pool))
        with self.assertRaises(ValueError):
            src.selection(pool,-1)

    def test_reject_bad_symbol(self):
        for s in ("../foo","https://host","ZZ.KS?x=1","股票"):
            with self.assertRaises(ValueError):
                src.address(s)

    def test_missing_raw_does_not_request(self):
        with tempfile.TemporaryDirectory() as t, patch.object(src,"build_opener") as external:
            with self.assertRaises(FileNotFoundError):
                src.read_source(Path(t),"c",src.LINKS["c"])
            external.assert_not_called()

    def test_cache_reject_modified(self):
        with tempfile.TemporaryDirectory() as t:
            f=Path(t)/"c"
            f.write_bytes(b"original")
            url=src.LINKS["c"]
            (f.parent/"c.info").write_text(json.dumps(dict(url=url,received="2025-01-01T09:00:00+08:00",
                                                           sha256=src.digest(f.read_bytes()))), encoding="utf8")
            self.assertEqual(src.read_source(f.parent,"c",url)[0],b"original")
            f.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                src.read_source(f.parent,"c",url)

    def test_reject_wrong_exchange_and_double_session(self):
        q=dict(open=[2],close=[2],low=[1],high=[3],volume=[100])
        ts=int(datetime(2024,6,3,13,30,tzinfo=timezone.utc).timestamp())
        meta=dict(symbol="SPY",currency="USD",dataGranularity="1d",exchangeTimezoneName="America/New_York")
        row=dict(meta=meta,indicators=dict(quote=[q]),timestamp=[ts])
        def run():
            return calc.parse(json.dumps(dict(chart=dict(result=[row]))),"US","SPY")
        self.assertEqual(run()["dates"],["2024-06-03"])
        meta["currency"]="JPY"
        with self.assertRaises(ValueError):
            run()
        meta["currency"]="USD"
        row["timestamp"].append(ts)
        for v in q.values():
            v.extend(v)
        with self.assertRaises(ValueError):
            run()

    def test_tencent_field_order(self):
        d=["2024-05-01","10.4","11","12","9","200"]
        sample=json.dumps(dict(code=0,data=dict(sz300391=dict(qfqday=[d]))))
        self.assertEqual(rescue.parse_extra("300391.SZ",[sample])["prices"]["2024-05-01"]["c"],11)

    def test_korean_halt_dates_retained(self):
        b=b'<chartdata symbol="005390" timeframe="day"><item data="20250102|5|6|4|5|30"/><item data="20250103|0|0|0|5|0"/></chartdata>'
        data=rescue.parse_extra("005390.KS",[b])
        self.assertEqual(len(data["dates"]),2)
        self.assertEqual(list(data["prices"]),["2025-01-02"])
        with self.assertRaises(ValueError):
            rescue.parse_extra("010620.KS",[b])

    def test_twse_month_range(self):
        self.assertEqual(len(rescue.files("6288.TW")),20)
        with self.assertRaises(ValueError):
            rescue.parse_extra("6288.TW",[b"{}"])


class PathTest(unittest.TestCase):
    def setUp(self):
        self.days=days(21)
        self.panel=bars(self.days)
        self.market=bars(self.days)

    def run_order(self,exits=None,limits=None,strict=False):
        return calc.observe("MU","SPY",self.panel,self.market,self.days,limits or {},exits or {},strict,10)

    def test_unchanged_has_negative_net_positive_has_cost(self):
        self.assertLess(calc.net(100,100,10),0)
        self.assertAlmostEqual(self.run_order()["net"],100*(1.2*(.9995/1.0005)**2-1))
        self.assertEqual(self.run_order()["reference"],self.run_order()["net"])
        self.assertLess(self.run_order()["stress"],self.run_order()["net"])

    def test_cost_crosscheck(self):
        with self.assertRaises(ValueError):
            calc.crosscheck(self.panel,self.days,10,20)

    def test_no_status_no_strict_trade(self):
        self.assertEqual(self.run_order(strict=True)["outcome"],"unverified")
        endpoints={(s,d):{"state":"open"} for d in (self.days[0],self.days[-1]) for s in ("MU","SPY")}
        self.assertTrue(self.run_order(limits=endpoints,strict=True)["verified"])
        endpoints["SPY",self.days[-1]]["state"]="no_sell"
        self.assertEqual(self.run_order(limits=endpoints)["outcome"],"limit")

    def test_late_disclosure_limits_fill_on_effective_date(self):
        text="symbol,date,state,known_on,source\nMU,2025-01-02,halt,2025-05-01,https://example.org/report"
        limits=calc.states(text,{"MU"})
        self.assertEqual(self.run_order(limits=limits)["outcome"],"limit")

    def test_interior_halt(self):
        limits={("MU",self.days[8]):{"state":"halt"}}
        self.assertEqual(self.run_order(limits=limits)["outcome"],"limit")

    def test_duplicate_status_bad_source(self):
        head="symbol,date,state,known_on,source\n"
        line="MU,2025-01-02,open,2025-01-02,https://example.org/report\n"
        for s in (line+line,line.replace("https:","http:"),line.replace("2025","2999"),line.replace("MU","QQQ")):
            with self.assertRaises(ValueError):
                calc.states(head+s,{"MU"})

    def test_delist_before_exit_blocks_old_quotes(self):
        self.assertEqual(self.run_order(exits={"MU":self.days[-1]})["outcome"],"exit")
        self.assertEqual(self.run_order(exits={"MU":"2025-01-31"})["outcome"],"priced")

    def test_no_price_and_flat_limit(self):
        self.panel[self.days[0]]["h"]=self.panel[self.days[0]]["l"]
        self.assertEqual(self.run_order()["outcome"],"halt")
        self.panel.pop(self.days[0])
        self.assertEqual(self.run_order()["outcome"],"gap")
        self.days.pop()
        self.assertEqual(self.run_order()["outcome"],"young")

    def test_equal_allocation_and_null_if_unresolved(self):
        events=[dict(outcome="priced",net=10,reference=-4,stress=8,day=self.days[0]),
                dict(outcome="priced",net=32,reference=4,stress=30,day=self.days[0])]
        result=calc.account(self.days,events)
        self.assertAlmostEqual(result["net"],1.0)
        self.assertEqual(result["reference"],0)
        events.append(dict(outcome="gap",day=self.days[0]))
        self.assertIsNone(calc.account(self.days,events)["net"])

    def test_missing_window_cannot_move_signal_forward(self):
        dates=days(45)
        prices={k:bars(dates) for k in ("MU","SPY")}
        del prices["MU"][dates[1]]
        feats={"MU":{d:dict(j=2,b1=True,failed=[]) for d in dates[:2]}}
        result=calc.period("US",["MU"],prices,dates,feats,{},{},False,10,dates[0],dates[-1],None)
        self.assertEqual(result["complete_both"],1)
        self.assertEqual(result["D"]["summary"]["independent_n"],0)
        self.assertEqual(result["D"]["all"]["pending"],1)
        self.assertEqual(result["reasons"],dict(d=2,unknown=43))


class PublicTest(unittest.TestCase):
    def test_document_and_summary_counts(self):
        with patch.object(src,"build_opener") as network:
            data=ui.dispatch(ui.ROOT,"universe215.published",dict(demo=True))
            network.assert_not_called()
        self.assertEqual(set(data["markets"]),set(src.BENCH))
        for k,v in data["markets"].items():
            self.assertEqual(len(set(v["members"])),60)
            self.assertEqual(v["benchmark"],src.BENCH[k])
            self.assertTrue(set(v["missing_prices"])<=set(v["members"]))
            self.assertEqual(v["active"]+len(v["missing_prices"]),60)
            for period in ("early","late"):
                part=v[period]
                self.assertEqual(sum(part["reasons"].values()),part["candidates"])
                self.assertEqual(part["reasons"]["d"],part["D"]["summary"]["signals"])
                for group in ("C","D"):
                    summary=part[group]["summary"]
                    self.assertEqual(sum(summary["counters"].values()),summary["signals"])
                    self.assertTrue(summary["checked"]==0)
                    if part[group]["all"]["pending"]:
                        self.assertIsNone(part[group]["all"]["net"])

    def test_demo_and_missing_confirmation_never_write(self):
        with tempfile.TemporaryDirectory() as t:
            for demo,confirmed in [(True,True),(False,False),(False,"yes")]:
                with self.assertRaises(ValueError):
                    ui.dispatch(Path(t),"universe215.fetch",dict(market="CN",demo=demo,confirmed=confirmed))
            self.assertFalse((Path(t)/"local").exists())

    def test_unknown_market_or_action(self):
        with self.assertRaises(ValueError):
            ui.dispatch(ui.ROOT,"universe215.fetch",dict(market="XX",demo=False,confirmed=True))
        with self.assertRaises(ValueError):
            ui.dispatch(ui.ROOT,"universe215.unknown",dict(market="US",demo=False))


if __name__=="__main__":
    unittest.main()
