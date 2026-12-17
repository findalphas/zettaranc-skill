"""连续账户的交易、时点、预算、原判断联动与恢复验收。使用离线合成样本。"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import paper
import paper_store
import simulation_account as desk
import simulation_calendar as clock
import simulation_engine as engine


NOW=datetime(2026,6,12,22,tzinfo=timezone.utc)
DAY="2026-06-08"
NEXT="2026-06-09"
CFG=dict(market="US",cash=10000,fee=0,tax=0,slip=0,risk=100,cap=100,
         sector_cap=100,reserve=0,days=0)
A="AAA.US"
B="BBB.US"


def item(kind,day=8,s=A,**kwargs):
    row=dict(kind=kind,date=f"2026-06-{day:02d}",**kwargs)
    if s:
        row.update(symbol=s)
    return row


def bar(day,price=100,s=A,close=None,flag="open"):
    return item("bar",day,s,open=price,close=price if close is None else close,flag=flag)


def plan(n=20,s=A,day=8,stop=95,**kwargs):
    return item("buy",day,s,qty=n,stop=stop,**kwargs)


def run(rows,stamp=NOW,**settings):
    b=engine.Account(dict(CFG,**settings))
    b.batch(rows,stamp,"单元验收")
    return engine.public(b.report(stamp))


class Engine(unittest.TestCase):
    def test_five_days_demo(self):
        r=desk.demo()
        self.assertEqual([x["qty"] for x in r["fills"]],[100,194,100,200])
        self.assertEqual(r["positions"][0]["qty"],188)
        self.assertAlmostEqual(r["nav"],10032.43972)
        self.assertAlmostEqual(r["pnl"],-167.56028)
        self.assertAlmostEqual(r["realized"]+r["positions"][0]["gain"]+r["received"],r["pnl"])
        self.assertEqual(r["curve"][2]["unpaid"],19.4)
        self.assertEqual(r["curve"][-1]["unpaid"],0)
        self.assertEqual(r["net_in"],10200)
        self.assertAlmostEqual(r["excess"],r["change"]+1)

    def test_same_cash_not_reused(self):
        r=run([bar(8),bar(8,100,B),plan(70),plan(60,B),bar(9),bar(9,100,B)])
        self.assertEqual([x["qty"] for x in r["positions"]],[70,30])
        self.assertEqual(r["cash"],0)
        self.assertIn("部分成交",r["orders"][1]["state"])

    def test_sector_and_budget_share_limits(self):
        rows=[bar(8),bar(8,100,B),plan(40),plan(40,B),bar(9),bar(9,100,B)]
        for kwargs in (dict(sector_cap=50),dict(risk=2.5),dict(reserve=50)):
            r=run(rows,**kwargs)
            self.assertEqual([x["qty"] for x in r["positions"]],[40,10])

    def test_gap_and_close_do_not_change_open_size(self):
        rows=[bar(8),plan(60)]
        a=run(rows+[bar(9,120,close=84)],risk=3)
        b=run(rows+[bar(9,120,close=200)],risk=3)
        self.assertEqual(a["fills"],b["fills"])
        self.assertEqual(a["fills"][0]["qty"],12)
        self.assertEqual(a["pending"],[A])
        self.assertEqual(b["pending"],[])

    def test_open_below_stop_expires(self):
        r=run([bar(8),plan(),bar(9,94,close=110)])
        self.assertFalse(r["fills"])
        self.assertFalse(r["pending"])

    def test_stop_and_delayed_sale(self):
        r=run([bar(8),plan(),bar(9,102,close=95),bar(10,90,flag="limit_down"),
               item("bar",11,flag="halt"),bar(12,76)])
        self.assertEqual(r["fills"][-1]["date"],"2026-06-12")
        self.assertEqual(r["fills"][-1]["gain"],-520)
        self.assertFalse(r["positions"])
        self.assertEqual(r["curve"][3]["nav"],r["curve"][2]["nav"])

    def test_split_and_stop_multiply_once(self):
        r=run([bar(8),plan(),bar(9),item("split",10,ratio=2),bar(10,50)])
        self.assertEqual(r["positions"][0]["stop"],47.5)
        self.assertEqual(r["positions"][0]["qty"],40)
        self.assertEqual(r["change"],0)
        self.assertEqual(r["risk"],100)

    def test_raw_basis_required_for_split(self):
        with self.assertRaises(ValueError):
            run([bar(8),plan(),item("split",9,ratio=2),bar(9,50)],basis="split")

    def test_dividend_after_prior_holder_exits(self):
        r=run([bar(8),plan(),bar(9),item("sell",9),item("dividend",10,amount=1,pay="2026-06-12"),
               bar(10,99),item("tick",11,None),item("tick",12,None)])
        self.assertEqual(r["curve"][2]["cash"],9980)
        self.assertEqual(r["curve"][2]["nav"],10000)
        self.assertEqual(r["cash"],10000)
        self.assertEqual(r["received"],20)

    def test_total_basis_refuses_dividend(self):
        with self.assertRaises(ValueError):
            run([bar(8),plan(),bar(9),bar(10),item("dividend",10,amount=1)],basis="total")

    def test_cap_previous_units_and_fifo(self):
        r=run([bar(8),plan(10),bar(9),plan(20,day=9),bar(10,110),item("sell",10,qty=12),bar(11,120)],cap=25)
        self.assertEqual(r["fills"][1]["qty"],12)
        self.assertEqual(r["fills"][-1]["gain"],220)
        self.assertEqual(r["positions"][0]["qty"],10)
        self.assertEqual(r["positions"][0]["basis"],1100)

    def test_expire_only_first_tranche(self):
        r=run([bar(8),plan(10,days=2),bar(9),plan(20,day=9),bar(10),bar(11)])
        self.assertEqual([x["qty"] for x in r["positions"]],[20])
        self.assertEqual(r["orders"][-1]["reason"],"观察期已满")

    def test_cancel_then_revise(self):
        r=run([bar(8),plan(),item("cancel"),plan(18),bar(9)])
        self.assertEqual([x["qty"] for x in r["fills"]],[18])

    def test_stop_can_only_rise(self):
        with self.assertRaises(ValueError):
            run([bar(8),plan(),bar(9),item("stop",9,stop=91)])
        r=run([bar(8),plan(),bar(9),item("stop",9,stop=98)])
        self.assertEqual(r["positions"][0]["stop"],98)

    def test_seed_and_flow_neutrality(self):
        r=run([bar(8),item("seed",qty=100,cost=90,stop=70),bar(9,110),
               item("cash",9,None,amount=10000),bar(10,99),item("cash",10,None,amount=-3000)])
        self.assertEqual(r["net_in"],27000)
        self.assertEqual(r["pnl"],-100)
        self.assertAlmostEqual(r["change"],100*(1.05*29900/31000-1))
        self.assertAlmostEqual(r["dd"],-1100/31000*100)

    def test_no_seed_after_day_one(self):
        with self.assertRaises(ValueError):
            run([bar(8),bar(9),item("seed",9,qty=1,cost=10,stop=80)])

    def test_no_sells_over_balance(self):
        with self.assertRaises(ValueError):
            run([bar(8),plan(),bar(9),item("sell",9,qty=21)])
        with self.assertRaises(ValueError):
            run([item("cash",8,None,amount=-10001)])

    def test_empty_or_missing_day_stops(self):
        for bad in ([bar(8),plan(),bar(10)],[bar(8),plan(),bar(9,100,B)],[]):
            with self.assertRaises(ValueError):
                run(bad)

    def test_strict_and_unknown(self):
        rows=[bar(8),plan(),bar(9,flag="")]
        self.assertEqual(run(rows)["assumed"],1)
        self.assertFalse(run(rows,strict=True)["fills"])
        for status in ("halt","limit_up"):
            self.assertFalse(run([bar(8),plan(),bar(9,flag=status)])["fills"])

    def test_zero_volume_and_conflicts(self):
        with self.assertRaises(ValueError):
            run([bar(8),plan(),dict(bar(9),volume=0)])
        self.assertFalse(run([bar(8),plan(),dict(bar(9,flag=""),volume=0)])["fills"])
        with self.assertRaises(ValueError):
            run([bar(8),bar(8,90)])

    def test_no_assumed_clearance(self):
        with self.assertRaises(ValueError):
            run([bar(8),plan(),bar(9),item("settle",10,amount=0)])
        r=run([bar(8),plan(),bar(9),item("settle",10,amount=0,note="教学清算文件")])
        self.assertEqual(r["realized"],-2000)
        self.assertFalse(r["positions"])

    def test_fees_and_slippage(self):
        r=run([bar(8),plan(),bar(9),item("sell",9),bar(10)],slip=10,fee=1,minimum=3,tax=20)
        self.assertAlmostEqual(r["fees"],6+99.9*20*.002)
        self.assertAlmostEqual(r["slippage"],4)
        self.assertAlmostEqual(r["pnl"],-r["fees"]-r["slippage"])

    def test_benchmark_needs_first_day(self):
        a=run([bar(8),bar(9,110,B)],benchmark=B)
        self.assertIsNone(a["excess"])
        b=run([bar(8,100,B),bar(9,110,B)],benchmark=B)
        self.assertEqual(b["excess"],-10)

    def test_intervals_unfinished_and_unknown_benchmark(self):
        rows=[bar(8),plan(),bar(9,110,flag=""),bar(10,100),bar(11,110),bar(12,110),
              bar(15,120),bar(16,130)]
        result=run(rows,stamp=datetime(2026,6,16,22,tzinfo=timezone.utc))
        part=result["intervals"][0]
        self.assertEqual(part["complete"],1)
        self.assertEqual(part["partial"],1)
        self.assertEqual(part["observed"],1)
        self.assertEqual(part["paired"],0)
        self.assertIsNone(part["excess"])
        self.assertAlmostEqual(part["mean"],2)
        self.assertEqual(part["assumed"],1)
        self.assertEqual(part["windows"][0]["assumed"],[NEXT])
        self.assertEqual(part["windows"][0]["end"],"2026-06-15")
        self.assertEqual(part["windows"][1]["start"],"2026-06-15")
        self.assertIsNone(part["windows"][1]["change"])

    def test_paired_windows_and_endpoint_mean(self):
        values=[100,90,100,100,100,110,110,110,110,110,99]
        curve=[dict(date=str(k),change=Decimal(x-100),benchmark=Decimal(0)) for k,x in enumerate(values)]
        result=engine.intervals(curve,[],[])[0]
        self.assertEqual(result["paired"],2)
        self.assertEqual(result["losses"],1)
        self.assertEqual(result["mean"],0)
        self.assertEqual(result["excess"],0)

    def test_updated_stop_recomputes_close_risk(self):
        r=run([bar(8),plan(),bar(9),item("stop",9,stop=98)])
        self.assertEqual(r["risk"],40)
        self.assertEqual(r["curve"][-1]["risk"],40)

    def test_order_limits(self):
        for params in (dict(days=1.2),dict(fee=-1),dict(cap=True),dict(risk=float("nan")),
                       dict(benchmark="000660.KS"),dict(cash=0),dict(typo="")):
            with self.assertRaises(ValueError):
                engine.Account(params)
        with self.assertRaises(ValueError):
            run([bar(8),plan(21,lot=10)])


class Controls(unittest.TestCase):
    def test_same_personal_budget_at_gap(self):
        import paper_plans
        cfg=dict(capital=10000,risk_pct=2,cap_pct=20,cost_bps=0,horizon=1)
        p=dict(symbol=A,date=DAY,close=100,stop=95,passed=True,basis="raw",signal="B3",
               environment="偏强",benchmark="REF.US",source="模拟",lot=1,market="US",
               days=[NEXT,"2026-06-10"],horizon=1,sector="模拟",mode="补录",reason="",channel="一键研究")
        sample=dict(position=dict(nav=10000,risk_pct=2,shares=0,cap=20),
                    assumptions=dict(used_risk=100,cap_pct=20,overlap=0))
        p["allowance"]=paper_plans.allowance(p,sample,cfg)
        self.assertEqual(p["allowance"]["planned"],20)
        quotes={A:{NEXT:dict(o=120,c=120,flag="open")}}
        single=paper_plans.track(p,quotes,cfg,NEXT)
        row=desk.linked(p,engine.Account(CFG))
        r=run([bar(8),row,bar(9,120)],risk=2,cap=20)
        self.assertEqual(single["filled"],4)
        self.assertEqual(r["fills"][0]["qty"],single["filled"])
        self.assertEqual(r["risk"],100)
        self.assertEqual(r["orders"][0]["open_check"]["reason"],"个人剩余风险")
        self.assertEqual(r["controls"]["observed"],1)

    def test_personal_cash_and_highest_cost(self):
        link=dict(channel="一键研究",id="test",close=100,signal="B3",
                  limits=dict(planned=20,budget=500,allocation=2000,cost_bps=10))
        r=run([bar(8),plan(link=link),bar(9,125)])
        self.assertEqual(r["fills"][0]["qty"],15)
        self.assertEqual(r["orders"][0]["open_check"]["reason"],"个人剩余配置金额")
        r=run([bar(8),plan(link=link),bar(9,125)],fee=1000)
        self.assertEqual(r["fills"][0]["qty"],9)  # 每股 125×1.1−95×0.9=52

    def test_exit_locked_stress_and_strict_gate(self):
        a,b="600001.SH","600002.SH"
        rows=[bar(8,10,a),item("seed",8,a,qty=400,cost=10,stop=9.5),
              bar(9,9,a,flag="limit_down"),bar(9,10,b),plan(400,b,9,9.5),
              bar(10,8.1,a,flag="limit_down"),bar(10,10,b,close=11)]
        opts=dict(market="CN",cash=6000,cap=40,sector_cap=80,risk=2)
        r=run(rows,strict=True,**opts)
        self.assertEqual(r["pending"],[a])
        self.assertEqual(r["controls"]["blocked"],3240)
        self.assertEqual(r["risk"],648)
        self.assertEqual(r["controls"]["stress"][1]["loss"],648)
        self.assertFalse(r["fills"])
        self.assertEqual(r["controls"]["mean"],10)
        self.assertEqual(r["curve"][-1]["gain"],-360)
        self.assertEqual(r["positions"][0]["locked"],"跌停")
        # 即使风险额度充足，严格模式也不得在受阻时新增。
        opts.update(risk=100)
        self.assertFalse(run(rows,strict=True,**opts)["fills"])
        ordinary=run(rows,strict=False,blocked_shock=30,**opts)
        self.assertEqual(ordinary["positions"][0]["risk"],972)
        self.assertEqual(ordinary["fills"][0]["qty"],300)

    def test_block_only_at_open(self):
        rows=[bar(8),item("seed",qty=20,cost=100,stop=95),bar(8,100,B),
              plan(20,B),item("bar",9,flag="halt"),bar(9,100,B)]
        r=run(rows,strict=True)
        self.assertFalse(r["fills"])
        self.assertEqual(r["risk"],400)
        self.assertIn("受阻",r["orders"][0]["open_check"]["reason"])

    def test_benchmark_actions_not_cash(self):
        rows=[bar(8,100,B),bar(9,50,B)]
        r=run(rows,benchmark=B)
        self.assertIsNone(r["excess"])
        self.assertEqual(r["controls"]["benchmark_block"],NEXT)
        r=run(rows+[item("split",9,B,ratio=2),item("dividend",10,B,amount=1),bar(10,49,B)],benchmark=B)
        self.assertEqual(r["cash"],10000)
        self.assertEqual(r["received"],0)
        self.assertEqual(r["excess"],0)
        self.assertEqual(r["controls"]["benchmark_units"],2)
        self.assertEqual(r["controls"]["benchmark_income"],2)
        with self.assertRaises(ValueError):
            run(rows+[item("split",9,B,ratio=2)],basis="split",benchmark=B)
        with self.assertRaises(ValueError):
            run(rows+[item("split",9,B,ratio=1)],benchmark=B)
        self.assertEqual(run(rows+[item("split",9,B,ratio=1,note="已核实")],benchmark=B)["excess"],50)

    def test_benchmark_gap_not_zero(self):
        r=run([bar(8,100,B),bar(9,110,B),item("tick",10,None),bar(11,120,B)],benchmark=B)
        self.assertEqual(r["controls"]["gap_days"],1)
        self.assertEqual(r["controls"]["cash_gap"],1000)
        self.assertIsNone(r["curve"][-1]["cash_gap"])
        self.assertEqual(r["curve"][-1]["excess"],-20)

    def test_odd_lot_after_reverse_split(self):
        a="600001.SH"
        first=[bar(8,10,a),item("seed",8,a,qty=400,cost=10,stop=9.5)]
        later=[item("split",9,a,ratio=0.5),bar(9,20,a)]
        r=run(first+[item("sell",8,a,qty=100)]+later,market="CN")
        self.assertFalse(r["fills"])
        self.assertEqual(r["positions"][0]["qty"],200)
        self.assertIn("取消",r["orders"][0]["state"])
        r=run(first+[item("sell",8,a,qty=200)]+later,market="CN")
        self.assertEqual(r["fills"][0]["qty"],100)
        r=run(first+[item("sell",8,a)]+later,market="CN")
        self.assertEqual(r["fills"][0]["qty"],200)

    def test_previous_volume_only_and_sell_carry(self):
        for today in (20,200000):
            r=run([dict(bar(8),volume=150),plan(),dict(bar(9),volume=today)],participation=10)
            self.assertEqual(r["fills"][0]["qty"],15)
        r=run([bar(8),plan(),bar(9)],participation=10)
        self.assertFalse(r["fills"])
        self.assertIn("成交量",r["orders"][0]["state"])
        r=run([dict(bar(8),volume=150),item("seed",qty=20,cost=100,stop=95),item("sell"),
               dict(bar(9),volume=60),bar(10)],participation=10)
        self.assertEqual([f["qty"] for f in r["fills"]],[15,5])
        self.assertEqual(r["curve"][1]["held_back"],500)
        self.assertFalse(r["positions"])
        self.assertEqual(r["controls"]["blocked"],0)
        self.assertEqual(r["audit"]["residual"],0)

    def test_auto_exit_partial_multiple_days(self):
        rows=[dict(bar(8),volume=300),plan(20,days=1),dict(bar(9),volume=100),
              dict(bar(10),volume=20),dict(bar(11),volume=500),bar(12)]
        r=run(rows,participation=10)
        self.assertEqual([f["qty"] for f in r["fills"]],[20,10,2,8])
        self.assertFalse(r["pending"])
        self.assertEqual(r["audit"]["residual"],0)

    def test_weights_and_cash_flows(self):
        r=run([bar(8),item("seed",qty=100,cost=100,stop=95),bar(9,110),
               item("cash",9,None,amount=10000)],cap=20,sector_cap=30)
        self.assertEqual(r["curve"][-1]["gain"],1000)
        self.assertEqual(r["curve"][-1]["day_pct"],5)
        self.assertEqual(r["curve"][-1]["concentration"],2)
        self.assertTrue(r["controls"]["stocks"][0]["over"])
        self.assertAlmostEqual(r["curve"][-1]["cash_pct"],100*20/31)
        self.assertEqual(r["controls"]["sectors"][0]["amount"],11000)

    def test_input_limits(self):
        for cfg in (dict(participation=-1),dict(participation=101),dict(blocked_shock=0),dict(blocked_shock=101)):
            with self.assertRaises(ValueError):
                engine.Account(cfg)


class Calendar(unittest.TestCase):
    def test_six_cash_markets(self):
        pairs=[("US",A,1),("TW","2330.TW",1000),("HK","0700.HK",500),("CN","601138.SH",100),
               ("KR","000660.KS",1),("KR","000990.KQ",1),("JP","8035.T",100)]
        for market,s,n in pairs:
            extra=dict(lot=n) if market=="HK" else {}
            r=run([bar(8,s=s),plan(n,s,**extra),bar(9,s=s)],market=market,cash=200000)
            self.assertEqual(r["positions"][0]["lot"],n)

    def test_annual_holidays(self):
        for m,d,expected in (("TW","2026-02-11","2026-02-23"),("JP","2026-05-01","2026-05-07"),
                             ("TW","2026-10-22","2026-10-27"),
                             ("TW","2026-07-09","2026-07-13"),("US","2026-07-02","2026-07-06")):
            self.assertEqual(str(clock.next_day(m,date.fromisoformat(d),{})[0]),expected)
        self.assertIsNone(clock.session("TW",date(2040,1,3),{}))
        self.assertIsNone(clock.session("JP",date(2040,1,3),{}))

    def test_calendar_requires_whole_year(self):
        yearly="date,open,available,source\n"
        for n in range(365):
            d=date(2030,1,1)+timedelta(days=n)
            hours=f"{d}T09:00:00+09:00,{d}T16:00:00+09:00" if d.weekday()<5 else ","
            yearly+=f"{d},{hours},https://example.org/test\n"
        cal=clock.custom("JP",yearly)
        self.assertEqual(clock.session("JP",date(2030,1,3),cal)[0].hour,0)
        with self.assertRaises(ValueError):
            clock.custom("JP",yearly.rsplit("\n",2)[0])

    def test_not_ready_or_too_late(self):
        for t in ("2026-06-08T20:29:59+00:00","2026-06-09T13:30:00+00:00"):
            with self.assertRaises(ValueError):
                run([bar(8),plan()],datetime.fromisoformat(t),forward=True)
        r=run([bar(8),plan()],datetime.fromisoformat("2026-06-09T13:29:59+00:00"),forward=True)
        self.assertEqual(r["next"],NEXT)

    def test_invalid_or_mixed_codes(self):
        for m,s in [("JP","2330.TW"),("US","0001.HK"),("CN","A.US"),("TW","8035.T")]:
            with self.assertRaises(ValueError):
                clock.symbol(m,s)

    def test_hk_does_not_default_to_100(self):
        with self.assertRaises(ValueError):
            run([bar(8,s="0700.HK"),plan(100,"0700.HK")],market="HK")

class Ledger(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.clock=patch.object(paper_store,"now",return_value=NOW-timedelta(days=5))
        self.now=self.clock.start()
        self.addCleanup(self.clock.stop)

    def call(self,action,**kwargs):
        return desk.dispatch(self.root,"sim215."+action,dict(dict(demo=False,id="UNIT"),**kwargs))

    def save(self,**kwargs):
        self.now.return_value+=timedelta(seconds=1)
        preview=self.call("preview",**kwargs)
        return self.call("save",token=preview["token"],confirmed=True,**kwargs)

    def init(self,**cfg):
        return self.save(config=dict(CFG,**cfg))["head"]

    def test_open_requires_confirmation(self):
        preview=self.call("preview",config=CFG)
        with self.assertRaises(ValueError):
            self.call("save",config=CFG,token=preview["token"])
        self.assertFalse((self.root/"local").exists())
        self.assertEqual(self.call("list")["ids"],[])

    def test_no_unsafe_paths(self):
        for uid in ("../LOCAL","C:/A","NUL","a","USER@EXAMPLE"):
            with self.assertRaises(ValueError):
                self.call("preview",id=uid,config=CFG)

    def test_prevent_one_click_overwrite(self):
        head=self.init()
        self.now.return_value=NOW
        rows=[bar(8),plan()]
        token=self.call("preview",head=head,rows=rows)["token"]
        with self.assertRaises(ValueError):
            self.call("save",head=head,rows=[bar(8),plan(22)],token=token,confirmed=True)
        self.call("save",head=head,rows=rows,token=token,confirmed=True)
        with self.assertRaises(ValueError):
            self.call("save",head=head,rows=rows,token=token,confirmed=True)
        with self.assertRaises(ValueError):
            self.call("preview",config=CFG)

    def test_replay_selects_actual_recorded_time(self):
        head=self.init()
        self.now.return_value=NOW
        first=self.save(head=head,rows=[bar(8),plan()])
        result=self.save(head=first["head"],rows=[bar(9)])
        when=first["recorded"]
        self.assertEqual(self.call("show",at=when)["fills"],[])
        self.assertEqual(self.call("show",at=when)["day"],DAY)
        self.assertEqual(len(result["fills"]),1)
        self.assertEqual(result["late"],["2026-06-10","2026-06-11","2026-06-12"])
        self.assertEqual(self.call("show"),dict(result,automatic=False))

    def test_isolated_demo(self):
        self.init()
        self.assertEqual(self.call("list",demo=True)["ids"],[])
        with self.assertRaises(ValueError):
            self.call("export",demo=True)
        self.assertEqual(self.call("show",demo=True)["id"],"DEMO")

    def test_frozen_2151_account_then_new_batch(self):
        # 摘要由原版独立产生。旧风险值保留，新增批次使用新规则。
        rows=[bar(8),plan(),bar(9,100,close=90),bar(10,80,flag="limit_down")]
        events=[]
        for i,(payload,effect) in enumerate([
                (desk.event([],"建立账户",config=CFG),"8fc07cc7ce144d783520265c1da5ad9ab68402b2af84e11ea35ccca97475c2a9"),
                (desk.event(rows,"演练"),"66a267800288ff283b1dce8a97e2ebd36027475b1e1ae35d1dd50b198f39079e")]):
            legacy=dict(payload,version="2.15.1",schema="continuous-1",effect=effect)
            events=paper_store.extend(events,legacy,NOW-timedelta(seconds=2-i))
        self.assertEqual(events[-1]["sha256"],"f7c1cf77548547259ee5e817115de18291b55a9366307b7bc1e9e6d6a8438a88")
        self.now.return_value=NOW
        path=desk.path(self.root,"UNIT")
        path.parent.mkdir(parents=True)
        path.write_bytes(paper_store._encode(events))
        old=self.call("show")
        self.assertEqual(old["risk"],0)
        self.assertTrue(old["legacy"])
        self.assertEqual(old["legacy_batches"],1)
        backup=self.call("export")
        fresh=self.save(id="OLD",backup=json.dumps(backup))
        self.assertEqual(fresh["curve"],old["curve"])
        after=self.save(head=old["head"],rows=[item("bar",11,flag="halt")])
        self.assertEqual(after["risk"],320)
        self.assertEqual(after["curve"][:-1],old["curve"])
        self.assertFalse(after["legacy"])
        self.assertEqual(self.call("show",at=old["recorded"])["risk"],0)
        self.assertEqual(paper_store.read(path)[:2],events)
        restored=self.save(id="COPY",backup=json.dumps(self.call("export")))
        self.assertEqual(restored["curve"],after["curve"])
        self.assertEqual(restored["risk"],after["risk"])

    def test_legacy_order_without_personal_amount_stops(self):
        old=dict(desk.event([bar(8),plan(link=dict(channel="一键研究",id="old",close=100))],
                            "演练",config=CFG),schema=engine.LEGACY_SCHEMA,version="2.15.1")
        chain,b=desk.append([],None,old,NOW-timedelta(seconds=1))
        _,b=desk.append(chain,b,desk.event([bar(9)],"升级"),NOW)
        self.assertFalse(b.fills)
        self.assertIn("旧计划缺个人预算",b.orders[0]["state"])

    def test_legacy_approval_requires_confirmation(self):
        self.init(forward=True)
        chain=paper_store.read(desk.path(self.root,"UNIT"))
        approval=desk.path(self.root,"UNIT",True)
        approval.parent.mkdir(parents=True,exist_ok=True)
        approval.write_bytes(chain[0]["sha256"].encode())
        self.assertFalse(self.call("show")["automatic"])
        self.assertTrue(self.call("auto",enabled=True,head=chain[-1]["sha256"],confirmed=True)["enabled"])

    def test_import_restore_and_verify(self):
        head=self.init(forward=True)
        self.now.return_value=datetime(2026,6,8,22,tzinfo=timezone.utc)
        first=self.save(head=head,rows=[bar(8),plan()])
        self.now.return_value=NOW
        second=self.save(head=first["head"],rows=[bar(9)])
        backup=self.call("export")
        copied=self.save(id="COPY",backup=json.dumps(backup))
        self.assertEqual(second["curve"],copied["curve"])
        self.assertFalse(copied["config"]["forward"])
        self.assertEqual(sorted(self.call("list")["ids"]),["COPY","UNIT"])
        backup["events"][0]["payload"]["config"]["cash"]=999
        with self.assertRaises(ValueError):
            self.call("preview",backup=json.dumps(backup),id="CHANGED")

    def test_invalid_entry_fails_atomic(self):
        head=self.init()
        self.now.return_value=NOW
        for rows in ([plan(),bar(9)], [bar(9),bar(11)],[dict(plan(),link={"id":"forged"})]):
            with self.assertRaises(ValueError):
                self.save(head=head,rows=rows)
        self.assertEqual(self.call("show")["head"],head)

    def test_mutated_ledger_detected(self):
        self.init()
        p=desk.path(self.root,"UNIT")
        p.write_bytes(p.read_bytes().replace(b"10000",b"10001"))
        with self.assertRaises(ValueError):
            self.call("show")

    def test_csv_and_price_filter(self):
        head=self.init()
        self.now.return_value=NOW
        csv="date,open,high,low,close,volume\n2026-06-08,105,105,98,100,200\n2026-06-09,99,101,90,96,999\n"
        result=self.save(**dict(head=head,rows=[plan()],bars=[dict(symbol=A,csv=csv)],through=DAY))
        self.assertEqual(result["day"],DAY)
        self.assertEqual(result["pending"],[A])
        result=self.save(**{"head":result["head"],"bars":[dict(symbol=A,csv=csv)],"from":NEXT})
        self.assertEqual(result["positions"][0]["mark"],96)
        self.assertEqual(result["assumed"],1)

    def test_preserve_original_quantity_and_fingerprint(self):
        head=self.init()
        self.now.return_value=NOW
        original=dict(version=paper.VERSION,demo=False,schema="dossier-1",day=DAY,symbol=A,basis="raw",
                      benchmark="REF.US",price=11.26,gates=dict(passed=True,signal="B3",environment="偏强"),
                      position=dict(nav=1000,shares=0,cap=8,stop=11.10,risk_pct=1),
                      assumptions=dict(cap_pct=10,overlap=0,used_risk=0))
        choice=dict(symbol=A,date=DAY,close=11.26,stop=11.10,passed=True,basis="raw",signal="B3",
                    environment="偏强",benchmark="REF.US",source=desk.digest(original))
        paper.update(self.root/"local/paper",[choice],research=original)
        link,=self.call("decisions")["items"]
        with self.assertRaises(ValueError):
            self.save(head=head,decisions=[link["id"]],rows=[bar(8)])
        result=self.save(head=head,decisions=[link["id"]],rows=[bar(8,11.26),bar(9,11.25)])
        self.assertEqual(result["orders"][0]["link"]["source"],choice["source"])
        self.assertEqual(result["fills"][0]["qty"],8)
        self.assertEqual(self.call("decisions")["items"],[])

    def test_authorized_auto_capture_and_repeat(self):
        head=self.init(forward=True)
        first=dict(symbol=A,date=DAY,close=100,stop=95,passed=True,basis="raw",signal="B1",
                   environment="偏强",source="演练日报")
        self.now.return_value=datetime(2026,6,8,22,tzinfo=timezone.utc)
        paper.update(self.root/"local/paper",[first],automatic=True)
        prices={A:[dict(date=DAY,o=99,c=100,v=2000)]}
        self.assertEqual(desk.capture(self.root,[first],prices),"")
        self.call("auto",enabled=True,confirmed=True,head=head)
        self.now.return_value+=timedelta(seconds=5)
        self.assertIn("推进 1",desk.capture(self.root,[first],prices))
        self.assertEqual(desk.capture(self.root,[first],prices),"")
        self.assertEqual(self.call("show")["pending"],[A])
        self.now.return_value+=timedelta(days=1)
        second=dict(first,date=NEXT,passed=False,reason="已持有")
        paper.update(self.root/"local/paper",[second],automatic=True)
        prices={A:[dict(date=NEXT,o=100,c=100,v=100)]}
        self.assertIn("推进 1",desk.capture(self.root,[second],prices))
        report=self.call("show")
        self.assertEqual(report["fills"][0]["qty"],100)
        self.assertEqual(len(report["links"]),2)
        self.assertEqual(report["actions"][0]["link"]["reason"],"已持有")
        self.call("auto",enabled=False,confirmed=True,head=report["head"])
        self.assertFalse(self.call("show")["automatic"])

    def test_automatic_halt_keeps_pending_execution_but_only_watches_fresh_judgment(self):
        head=self.init(forward=True)
        self.call("auto",enabled=True,confirmed=True,head=head)
        self.now.return_value=datetime(2026,6,8,22,tzinfo=timezone.utc)
        for day, symbol, paused in ((DAY,A,False),(NEXT,B,True)):
            row=dict(symbol=symbol,date=day,close=100,stop=95,passed=True,basis="raw",signal="B1",
                     environment="偏强",source="演练日报")
            bars={s:[dict(date=day,o=100,c=100,flag="open",close_flag="halt" if paused else "open",
                          basis="raw")] for s in {A,symbol}}
            paper.update(self.root/"local/paper",[row],bars,automatic=True)
            self.assertIn("推进 1",desk.capture(self.root,[row],bars))
            self.now.return_value+=timedelta(days=1)
        report=self.call("show")
        self.assertEqual([r["symbol"] for r in report["fills"]],[A])
        self.assertEqual(report["intervals"][0]["stale"],1)
        self.assertEqual(report["pending"],[])
        self.assertIn("停牌",report["actions"][-1]["note"])
        self.assertEqual(self.call("decisions")["items"],[])

    def test_halted_paper_judgment_cannot_buy_via_fresh_link(self):
        head=self.init()
        self.now.return_value=NOW
        row=dict(symbol=A,date=DAY,close=100,stop=95,passed=True,basis="raw",signal="B1",environment="偏强")
        paper.update(self.root/"local/paper",[row],{A:[dict(date=DAY,o=100,c=100,flag="open",close_flag="halt")]})
        link,=self.call("decisions")["items"]
        self.assertTrue(link["close_halted"])
        report=self.save(head=head,decisions=[link["id"]],rows=[bar(8),bar(9)])
        self.assertEqual((report["fills"],report["orders"]),([],[]))
        self.assertEqual(report["links"],[link["id"]])
        self.assertIn("停牌",report["actions"][0]["note"])

    def test_forward_save_fails_after_cutoff(self):
        head=self.init(forward=True)
        self.now.return_value=datetime(2026,6,9,13,29,59,tzinfo=timezone.utc)
        rows=[bar(8),plan()]
        token=self.call("preview",head=head,rows=rows)["token"]
        self.now.return_value+=timedelta(seconds=1)
        with self.assertRaises(ValueError):
            self.call("save",head=head,rows=rows,token=token,confirmed=True)
        self.assertEqual(self.call("show")["head"],head)

    def test_replay_never_automatic(self):
        head=self.init()
        with self.assertRaises(ValueError):
            self.call("auto",enabled=True,confirmed=True,head=head)

    def test_hk_preview_and_confirm_same_input(self):
        head=self.init(market="HK")
        self.now.return_value=NOW
        rows=[bar(8,s="0700.HK"),plan(100,"0700.HK",lot=100)]
        result=self.save(head=head,rows=rows)
        self.assertEqual(result["orders"][0]["lot"],100)
        self.assertNotIn("unit",rows[1])

    def test_global_cache_prices_actions_and_provenance(self):
        import company_store as gs
        self.now.return_value=NOW
        head=self.init(basis="split",benchmark="SPY.US")
        stamp="2026-06-10T22:00:00+00:00"
        def batch(code,region,price):
            stock=gs.identify(code)
            data={"quotes":dict(bars=[dict(date=d,open=price,close=price,high=price+5,low=price-5,volume=200)
                                      for d in [DAY,NEXT]],actions=[dict(day=NEXT,kind="dividends",value=1)]),
                  "market":dict(bars=[dict(date=d,open=300,close=300,high=305,low=290,volume=900)
                                      for d in [DAY,NEXT]],actions=[])}
            src=dict(url="https://example.org/trades",received=stamp,sha256="0"*64)
            return dict(schema=1,identity=stock,span="1y",full=False,benchmark="SPY.US",data=data,issues={},
                        sources=dict(quotes=src,market=src),collected=stamp)
        fingerprint=gs.save(self.root,batch(A,"US",100))
        request={"head":head,"symbols":[A],"from":DAY,"through":NEXT,"rows":[plan()]}
        result=self.save(**request)
        self.assertEqual(result["assumed"],1)
        self.assertEqual(result["received"],0)
        self.assertEqual(result["batches"][-1]["references"][0]["digest"],fingerprint)
        self.assertEqual(result["curve"][-1]["benchmark"],0)
        self.assertEqual(len(result["batches"][-1]["references"][0]["actions"]),1)

    def _session_cache(self, when="08:00"):
        import company_store as gs
        self.now.return_value=datetime(2027,1,4,9,tzinfo=timezone.utc)
        mocked=patch.object(gs,"now",return_value=self.now.return_value)
        mocked.start()
        self.addCleanup(mocked.stop)
        day="2027-01-04"
        s="600000.SH"
        source="https://example.org/trades"
        start=date(2027,1,1)
        calendar="date,open,available,source\n"
        for n in range(365):
            dt=start+timedelta(days=n)
            hours=f"{dt}T01:30:00+00:00,{dt}T07:30:00+00:00" if dt.weekday()<5 else ","
            calendar+=f"{dt},{hours},{source}\n"
        stamp=day+"T"+when+":00+00:00"
        data={k:dict(bars=[dict(date=day,open=100,close=101,high=103,low=95,volume=200)],actions=[])
              for k in ("quotes","market")}
        sources={k:dict(url=source,received=stamp,sha256=gs.digest(v)) for k,v in data.items()}
        gs.save(self.root,dict(schema=1,identity=gs.identify(s),span="1y",full=False,
                benchmark="510300.SH",data=data,issues={},sources=sources,collected=stamp))
        cfg=dict(CFG,market="CN",basis="split",benchmark="510300.SH")
        return cfg,calendar,{"from":day,"through":day,"symbols":[s]}

    def test_cache_uses_existing_custom_calendar(self):
        cfg,calendar,obj=self._session_cache()
        head=self.save(config=cfg,calendar=calendar)["head"]
        result=self.save(head=head,**obj)
        self.assertEqual(result["day"],obj["through"])
        self.assertEqual(len(result["batches"][-1]["references"]),2)
        self.assertEqual(result["curve"],self.call("show")["curve"])

    def test_cache_uses_calendar_submitted_alongside_input(self):
        cfg,calendar,obj=self._session_cache()
        head=self.save(config=cfg)["head"]
        with self.assertRaisesRegex(ValueError,"首尾交易日"):
            self.save(head=head,**obj)
        result=self.save(head=head,calendar=calendar,**obj)
        self.assertEqual(result["day"],obj["through"])
        self.assertEqual(result["curve"],self.call("show")["curve"])

    def test_cache_custom_calendar_still_checks_availability(self):
        cfg,calendar,obj=self._session_cache(when="07:29")
        head=self.save(config=cfg,calendar=calendar)["head"]
        with self.assertRaisesRegex(ValueError,"首尾交易日"):
            self.save(head=head,**obj)
        self.assertEqual(self.call("show")["head"],head)

    def test_global_cache_remote_access_is_not_implicit(self):
        import company_store as gs
        self.now.return_value=NOW
        head=self.init(basis="split")
        with patch.object(gs,"collect") as online:
            with self.assertRaises(ValueError):
                self.save(**{"head":head,"symbols":[A],"from":DAY,"through":NEXT})
            online.assert_not_called()

    def test_csv_rejects_illegal_nested_operations(self):
        for body in ("date,date\n2026-06-08,2026-06-09\n",
                     "date,kind\n2026-06-08,cash\n", "date,kind\n2026-06-09\n"):
            with self.assertRaises(ValueError):
                engine.table(body,A)


if __name__=="__main__":
    unittest.main()
