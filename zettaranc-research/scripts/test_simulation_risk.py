"""V2 收官复核。只用独立模拟输入，复核旧版链头、压力、时序和新增计划。"""
from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import paper
import paper_store
import simulation_account as desk
import simulation_engine as engine
from test_simulation_account import NOW, CFG, bar, item, plan, run

X, Y = "600001.SH", "600002.SH"
OPTS = dict(market="CN",risk=2,cap=40,sector_cap=40,reserve=10,days=5)
OPENING = dict(market="CN",risk=5,blocked_shock=20)
ROWS = [bar(8,10,X),plan(1000,X,stop=8.9),dict(bar(9,9,X,flag="limit_down"),high=9,low=9)]


def quote(d, p, flag="open", **extra):
    return dict(date=f"2026-06-{d:02d}",o=p,c=p,flag=flag,**extra)


def decision(d, s, stop=9.5):
    return dict(date=f"2026-06-{d:02d}",symbol=s,close=10,stop=stop,passed=True,signal="B1",
                environment="偏强待核",sector=s,benchmark="510300.SH",basis="raw")


def ledger(inputs, bars, **options):
    cfg=dict(dict(capital=10000,risk_pct=2,cap_pct=40,cost_bps=0,horizon=5,replay=True),**options)
    with TemporaryDirectory() as tmp, patch.object(paper_store,"now",return_value=NOW):
        path=Path(tmp).resolve()/"local"/"paper"
        report=paper.update(path,inputs,bars,**cfg)
        assert paper.summary(path)==report
        return report


def blocked():
    return ledger([decision(8,X),decision(11,Y)],
                  {X:[quote(9,10),quote(10,9,"limit_down"),quote(11,8.1,"limit_down"),
                      quote(12,8.1,"halt")],Y:[quote(12,10)]})


class OrderBoundaries(unittest.TestCase):
    def test_placeholder_signals_remain_observations_when_linked(self):
        for signal in ("", "无", "未知", "无买点", "B3"):
            with self.subTest(signal=signal):
                original = dict(decision(8, X, 9), signal=signal)
                result = ledger([original], {X:[quote(9,10)]})
                row = result["rows"][0]
                account = engine.Account(dict(CFG, **OPTS))
                linked = desk.linked(row, account)
                self.assertEqual(linked["kind"], "buy" if signal=="B3" else "watch")
                report = run([bar(8,10,X),linked,bar(9,10,X)], **OPTS)
                self.assertEqual(sum(f["qty"] for f in report["fills"]), row["filled"])
                self.assertEqual(row["filled"], 200 if signal=="B3" else 0)

    @patch.object(paper, "VERSION", "2.16.3")
    def test_exact_risk_lot_boundary_matches_continuous(self):
        for stop, wanted in [(9.699999999,0), (9.7,100), (9.700000001,100)]:
            with self.subTest(stop=stop):
                row = decision(8,X,stop)
                report = ledger([row], {X:[quote(9,10)]}, risk_pct=.3)
                order, = report["rows"]
                self.assertEqual((order["planned"],order["filled"]),(wanted,wanted))
                cont = run([bar(8,10,X),plan(100,X,stop=stop),bar(9,10,X)],
                           **dict(OPTS,risk=.3))
                self.assertEqual(sum(f["qty"] for f in cont["fills"]),wanted)
                trial = paper.optimize([row], capital=10000, risk_pct=.3, cost_bps=0)
                self.assertEqual(trial["rows"][0]["planned"],wanted)
                json.dumps(trial, allow_nan=False)

    @patch.object(paper, "VERSION", "2.16.3")
    def test_open_rechecks_fees_and_personal_budget_without_rounding_up(self):
        # 次开 10 元，防线 9.7，单边 10 bp。100 股刚好用完 31.97。
        cfg = paper.config(10000, .3197, 20, 10, 5)
        personal = dict(position=dict(nav=10000,shares=0,risk_pct=.3197,cap=100),
                        assumptions=dict(used_risk=0,cap_pct=20,overlap=0))
        for price, wanted in [(10,100), (10.000000001,0)]:
            with self.subTest(price=price):
                raw = dict(decision(8,X,9.7),close=9.9)
                report = ledger([raw], {X:[quote(9,price)]}, risk_pct=.3197, cost_bps=10)
                row, = report["rows"]
                self.assertEqual((row["planned"],row["filled"]),(100,wanted))
                row["allowance"] = paper.plans_api.allowance(row,personal,cfg)
                self.assertEqual(row["allowance"]["planned"],100)
                order = paper.plans_api.track(row,{X:{"2026-06-09":quote(9,price)}},cfg,"2026-06-09")
                self.assertEqual(order["filled"],wanted)
                linked = desk.linked(row,engine.Account(dict(CFG, **OPTS)),10)
                cont = run([bar(8,9.9,X),linked,bar(9,price,X)], **dict(OPTS, risk=.3197, fee=10))
                self.assertEqual(sum(f["qty"] for f in cont["fills"]),wanted)

    @patch.object(paper, "VERSION", "2.16.3")
    def test_shared_and_personal_risk_exact_after_existing_exposure(self):
        # 先有 100 股，防线风险 30；总预算 60，另一笔仍可买一手。
        cfg = paper.config(10000,.6,20,0,5)
        raw = [decision(8,X,9.7),decision(9,Y,9.7)]
        # 首笔受 10% 单股上限约束，只能买 100 股。
        report = ledger(raw,{X:[quote(9,10),quote(10,10)],Y:[quote(10,10)]},
                        risk_pct=.6,cap_pct=10)
        self.assertEqual([row["filled"] for row in report["rows"]],[100,100])
        self.assertEqual(report["books"][0]["risk_left"],0)
        personal = dict(position=dict(nav=10000,risk_pct=.6,shares=100,cap=200),
                        assumptions=dict(used_risk=0,cap_pct=20,overlap=0))
        spec = paper.plans_api.allowance(report["rows"][0],personal,cfg)
        self.assertEqual((spec["planned"],spec["budget"],spec["allocation"]),(100,30,1000))

    def test_paper_before_precision_upgrade_preserves_receipt_and_trajectory(self):
        with TemporaryDirectory() as tmp, patch.object(paper_store,"now",return_value=NOW):
            folder = Path(tmp).resolve()/"local"/"paper"
            cfg = dict(capital=10000,risk_pct=.3,cap_pct=20,cost_bps=0,horizon=5,replay=True)
            with patch.object(paper,"VERSION","2.16.2"):
                prior = paper.update(folder,[decision(8,X,9.7)],{X:[quote(9,10)]},**cfg)
            path = paper_store.ledger(folder)
            before = path.read_bytes()
            with patch.object(paper,"VERSION","2.16.3"):
                replay = paper.summary(folder)
                self.assertEqual(replay["rows"],prior["rows"])
                self.assertEqual(replay["books"],prior["books"])
                self.assertEqual(replay["rows"][0]["planned"],0)
                self.assertEqual(path.read_bytes(),before)


class Standard(unittest.TestCase):
    def test_two_books_same_locked_capital(self):
        standard=blocked()
        b,=standard["books"]
        first,second=standard["rows"]
        self.assertEqual((first["left"],second["planned"],second["filled"],second["budget"]),(400,0,0,0))
        self.assertIn("受阻",second["block"])
        self.assertEqual((b["blocked"],b["risk"],b["risk_left"]),(3240,648,-463.2))
        self.assertEqual(b["curve"][-2]["risk"],648)
        self.assertIn("受阻市值",paper.markdown(standard))
        rows=[bar(8,10,X),plan(400,X,stop=9.5,sector=X),bar(9,10,X),
              bar(10,9,X,flag="limit_down"),bar(11,8.1,X,flag="limit_down"),
              bar(11,10,Y),plan(400,Y,day=11,stop=9.5,sector=Y),
              bar(12,8.1,X,flag="halt"),bar(12,10,Y)]
        for strict in (False,True):
            cont=run(rows,strict=strict,**OPTS)
            self.assertFalse(any(f["symbol"]==Y for f in cont["fills"]))
            self.assertEqual(cont["controls"]["blocked"],b["blocked"])
            self.assertEqual(cont["risk"],b["risk"])
            self.assertAlmostEqual(cont["controls"]["risk_left"],b["risk_left"])

    def test_old_paper_preserves_trajectory(self):
        with patch.object(paper,"VERSION","2.16.0"):
            prior=blocked()
        self.assertEqual(prior["rows"][1]["filled"],300)
        self.assertNotIn("blocked_shock",prior["books"][0])

    def test_recheck_existing_position_when_open_changes(self):
        # 昨晚两笔都有预算。今早甲受阻，即使今收恢复，乙也不能获取重复的风险额度。
        r=ledger([decision(8,X,9.95),decision(9,Y)],
                 {X:[quote(9,10),quote(10,9,"limit_down",close_flag="open")],
                  Y:[quote(10,10)]})
        row=r["rows"][1]
        self.assertGreater(row["planned"],0)
        self.assertEqual(row["open_budget"],0)
        self.assertEqual(row["status"],"未成交")

    def test_new_lock_known_before_execution(self):
        r=ledger([decision(8,X,8.9)],{X:[quote(9,9,"limit_down")]},risk_pct=5)
        entry=r["rows"][0]
        self.assertEqual((entry["planned"],entry["filled"],entry["risk_price"]),(400,200,7.2))
        self.assertEqual(r["books"][0]["risk_left"],140)

    def test_personal_curve_uses_frozen_budget(self):
        row=ledger([decision(8,X,8.9)],{X:[quote(9,9,"limit_down")]},risk_pct=5)["rows"][0]
        row["allowance"]=dict(planned=200,budget=275,allocation=2500,nav=10000,block="")
        prices={X:{"2026-06-09":quote(9,9,"limit_down")}}
        personal=paper.plans_api.track(row,prices,paper.config(10000,5,40,0,5),"2026-06-09")
        self.assertEqual(personal["filled"],100)
        self.assertEqual([x["risk_left"] for x in personal["curve"]],[275,95])

    def test_late_flag_and_halt(self):
        # 盘后才知跌停，不得提前缩量。次日停牌的占位价不覆盖最后有效价。
        r=ledger([decision(8,X,8.9)],{X:[quote(9,9,close_flag="limit_down"),quote(10,1,"halt")]},
                 risk_pct=5)
        self.assertEqual(r["rows"][0]["filled"],400)
        self.assertEqual(r["books"][0]["risk_left"],-220)
        self.assertEqual(r["books"][0]["blocked"],3600)
        with self.assertRaisesRegex(ValueError,"状态无效"):
            ledger([decision(8,X)],{X:[quote(9,10,close_flag="unknown")]})

    def test_no_duplicate_loss_and_costs(self):
        r=ledger([decision(8,X,7)],{X:[quote(9,10,close_flag="limit_down")]},
                 risk_pct=50,cost_bps=100)
        # 防线更低，取 7 元而非 8 元，另收一次卖出成本。
        shares=r["rows"][0]["filled"]
        self.assertAlmostEqual(r["books"][0]["risk"],shares*(10-7*.99))

    def test_deferral_clears_after_unblocked_sale(self):
        r=ledger([decision(8,X)],{X:[quote(9,10),quote(10,9),quote(11,8.1,"limit_down"),quote(12,8)]})
        b=r["books"][0]
        self.assertEqual([x["blocked"] for x in b["curve"][-3:]],[3600,3240,0])
        self.assertEqual(b["risk"],0)
        self.assertEqual(r["rows"][0]["exit"],"2026-06-12")


class Continuous(unittest.TestCase):
    def test_strict_refuses_new_lock(self):
        r=run(ROWS,strict=True,**OPENING)
        self.assertEqual((r["fills"],r["risk"],r["controls"]["risk_left"]),([],0,500))
        self.assertIn("开盘已知跌停",r["orders"][0]["open_check"]["reason"])

    def test_ordinary_stresses_first(self):
        r=run(ROWS,strict=False,**OPENING)
        detail=r["orders"][0]["open_check"]
        self.assertEqual((detail["shares"],detail["estimated_loss"],detail["risk_price"]),(200,360,7.2))
        self.assertEqual((r["risk"],r["controls"]["risk_left"]),(360,140))
        self.assertEqual(r["fills"][0]["qty"],200)

    def test_slippage_commission_and_tax(self):
        r=run(ROWS,fee=50,minimum=10,slip=100,tax=50,**OPENING)
        detail=r["orders"][0]["open_check"]
        qty=r["fills"][0]["qty"]
        self.assertEqual(qty,200)
        self.assertAlmostEqual(detail["estimated_loss"],(9*1.01-7.2*.99*.995)*qty+20)
        self.assertLessEqual(detail["estimated_loss"],detail["risk_left"])
        self.assertGreater(r["controls"]["risk_left"],0)

    def test_original_personal_ceiling(self):
        link=dict(channel="一键研究",id="unit",close=10,signal="B3",
                  limits=dict(planned=400,budget=330,allocation=5000,cost_bps=20))
        r=run([ROWS[0],dict(ROWS[1],link=link),ROWS[2]],**OPENING)
        self.assertEqual(r["fills"][0]["qty"],100)
        self.assertEqual(r["orders"][0]["open_check"]["reason"],"个人剩余风险")

    def test_close_only_never_changes_morning_fills(self):
        clear=ROWS[:2]+[dict(ROWS[-1],flag="open")]
        late=ROWS[:2]+[dict(ROWS[-1],flag="open",close_flag="limit_down")]
        before=run(clear,strict=True,**OPENING)
        after=run(late,strict=True,**OPENING)
        self.assertEqual(before["fills"],after["fills"])
        self.assertEqual(after["fills"][0]["qty"],400)
        self.assertEqual((before["risk"],after["risk"]),(40,720))
        self.assertEqual(after["positions"][0]["locked"],"跌停")
        self.assertEqual(after["controls"]["risk_left"],-220)
        reopened=run(ROWS[:2]+[dict(ROWS[-1],close_flag="open")],**OPENING)
        self.assertEqual(reopened["fills"][0]["qty"],200)
        self.assertEqual(reopened["risk"],20)

    def test_csv_status_and_conflicts(self):
        csv="date,open,close,flag,close_flag\n2026-06-09,9,9,open,limit_down\n"
        rows=engine.table(csv,X)
        self.assertEqual(run(ROWS[:2]+rows,**OPENING)["risk"],720)
        with self.assertRaisesRegex(ValueError,"封存"):
            run(ROWS[:2]+rows+[dict(rows[0],close_flag="open")],**OPENING)
        for invalid in (dict(rows[0],close_flag="other"),dict(rows[0],flag="halt")):
            with self.assertRaises(ValueError):
                run(ROWS[:2]+[invalid],**OPENING)

    def test_halt_at_close_does_not_cancel_open_or_settle_benchmark(self):
        r=run(ROWS[:2]+[dict(ROWS[-1],flag="open",close_flag="halt"),
                        bar(8,100,Y),dict(bar(9,101,Y),close_flag="halt")],benchmark=Y,strict=True,**OPENING)
        self.assertEqual(r["fills"][0]["qty"],400)
        self.assertIsNone(r["excess"])
        self.assertEqual(r["positions"][0]["locked"],"停牌")
        with self.assertRaisesRegex(ValueError,"有效收盘价"):
            run([dict(bar(8),close_flag="halt"),plan()])

    def test_original_v2160_chain_upgrade_and_restore(self):
        # 用原版独立生成的效果摘要，含尚待成交的旧版计划。
        cfg=dict(CFG,strict=True,**OPENING)
        events=[]
        cases=[(desk.event([],"建立账户",config=cfg),"e6312ae9a94ac1b82b6fd6c73a57c32bb3dd8af84a800e2329326f052c274303"),
               (desk.event(ROWS[:2],"计划"),"1b514a053124d1ba50fb4cb47da9d62dedbf1ecb02a215e0bb6fc9951f492218"),
               (desk.event(ROWS[2:],"成交"),"5036377ef2d89947cffcdb42b04d011ebe06227d67c0162f27147168cbf40a4f")]
        for i,(payload,effect) in enumerate(cases):
            old=dict(payload,schema="continuous-2",version="2.16.0",effect=effect)
            events=paper_store.extend(events,old,NOW-timedelta(seconds=3-i))
        self.assertEqual(events[-1]["sha256"],"7ac95e4b13da329abb9fc13434e205cf55136b90ae487d50c9c0820c48d79154")
        old=desk.evaluate(events,NOW)
        self.assertEqual(old.report(NOW)["risk"],720)
        self.assertEqual(old.fills[0]["qty"],400)
        branch=desk.evaluate(events[:2],NOW)
        chain,book=desk.append(events[:2],branch,desk.event(ROWS[2:],"新协议"),NOW)
        self.assertFalse(book.fills)
        self.assertEqual([x["schema"] for x in book.sealed],["continuous-2","continuous-5"])
        self.assertFalse(desk.evaluate(chain,NOW).fills)
        with self.assertRaisesRegex(ValueError,"切回"):
            desk.process(book,cases[-1][0] | {"schema":"continuous-2"},NOW)
        for source,count in [(events,1),(chain,0)]:
            raw=json.dumps(dict(schema="sim215-backup",id="A",events=source,digest=desk.digest(source)))
            with patch.object(paper_store,"now",return_value=NOW):
                payload=desk.restore(dict(backup=raw),"B")
                clone=desk.process(None,payload,NOW)
            self.assertEqual(len(clone.fills),count)
            self.assertEqual(clone.curve,desk.evaluate(source,NOW).curve)


if __name__=="__main__":
    unittest.main()
