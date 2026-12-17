"""统一账本入口、收盘停牌、次日旁观补录和旧口径保护。"""
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

import paper
import paper_store
import paper_engine
import simulation_account as desk
import simulation_engine as engine
from test_simulation_account import A, B, CFG, NOW, bar, item, plan, run
from test_simulation_risk import X, Y, OPTS, decision, ledger, quote


def at_close(status="halt"):
    return [bar(8, 10, X), plan(400, X, stop=9.5),
            dict(bar(9, 10, X, close=9.4), close_flag=status), bar(10, 9.6, X, close=9)]


class Consistency(unittest.TestCase):
    def test_unknown_industry_budget_across_entry_points(self):
        symbols = [f"60000{n}.SH" for n in range(1,5)]
        bars = {s:[quote(9,10)] for s in symbols}
        for name in ("", None, "未分类", " 未 知 ", "待核", "Unknown", "Ｎ／Ａ", "-",
                     "未分類", "未分類行業", "未知板块", "无行业", "待核实", "Uncategorized",
                     "Not classified", "N.A."):
            with self.subTest(sector=name):
                rows = [dict(decision(8,s,9.9),sector=name if i<2 else "") for i,s in enumerate(symbols)]
                optimized = paper.optimize(rows)["rows"]
                standard = ledger(rows,bars,capital=100000,cap_pct=20,cost_bps=10)["rows"]
                self.assertEqual([r["planned"] for r in optimized], [900]*4)
                self.assertEqual([r["filled"] for r in standard], [900]*4)
                self.assertEqual(standard[0]["sector"], (name or "").strip())
                first = [bar(8,10,s) for s in symbols]
                offers = [plan(200,s,stop=9.9,sector=r["sector"]) for s,r in zip(symbols,rows)]
                report = run(first+offers+[bar(9,10,s) for s in symbols],**OPTS)
                self.assertEqual([f["qty"] for f in report["fills"]],[200,200])
                self.assertEqual(report["controls"]["sectors"][0]["name"],"未分类")
                self.assertEqual(report["orders"][-1]["open_check"]["reason"],"行业上限")

    def test_unclassified_existing_holdings_reduce_next_budget(self):
        decisions = [dict(decision(8,X,9.9),sector=""),dict(decision(9,Y,9.9),sector="未知")]
        report = ledger(decisions,{X:[quote(9,10),quote(10,10)],Y:[quote(10,10)]})
        self.assertEqual([r["planned"] for r in report["rows"]],[400,0])
        account=run([bar(8,10,X),bar(8,10,Y),item("seed",8,X,qty=200,cost=10,stop=9.9,sector="未知"),
                     plan(100,X,stop=9.9),plan(400,Y,stop=9.9,sector="N/A")],**OPTS)
        self.assertEqual([o["qty"] for o in account["orders"]],[100,200])
        self.assertEqual(account["orders"][1]["close_check"]["sector_left"],2800)

    def test_known_industries_remain_distinct(self):
        rows=[dict(decision(8,X,9.9),sector="资源"),dict(decision(8,Y,9.9),sector="制造")]
        report=ledger(rows,{X:[quote(9,10)],Y:[quote(9,10)]})
        self.assertEqual([r["filled"] for r in report["rows"]],[400,400])

    def test_initial_halt_blocks_new_plan_without_cancelling_prior_open(self):
        for status in (dict(close_flag="halt"),dict(flag="halt"),dict(flag="",volume=0),
                       dict(close_flag="open"),dict(close_flag="limit_down")):
            with self.subTest(status=status):
                report=ledger([decision(8,X)],{X:[dict(quote(8,10),**status),quote(9,10)]})
                row,=report["rows"]
                expected=400 if status.get("close_flag") in ("open","limit_down") else 0
                self.assertEqual((row["planned"],row["filled"]),(expected,expected))
                link=desk.linked(row,engine.Account(dict(CFG,**OPTS)))
                self.assertEqual(link["kind"], "buy" if expected else "watch")
        report=ledger([dict(decision(8,X),passed=False),decision(9,X)],
                      {X:[quote(9,10,close_flag="halt"),quote(10,10)]})
        self.assertEqual(report["rows"][1]["filled"],0)
        self.assertIn("停牌",report["rows"][1]["block"])

    def test_structured_halts_and_non_halts(self):
        for status in ("open","limit_down","halt"):
            with self.subTest(status=status):
                rows=at_close(status)[:3]
                rows.append(dict(bar(9,10,Y),close_flag="halt")) # 无持仓的旁观日线
                report=run(rows,**OPTS)
                for segment in report["intervals"]:
                    self.assertEqual(segment["stale"],int(status=="halt"))
                    self.assertEqual(segment["windows"][0]["stale"],["2026-06-09"] if status=="halt" else [])
        canceled=run([bar(8),plan(),item("bar",9,flag="halt")])
        self.assertEqual(canceled["intervals"][0]["stale"],1)

    def test_continuous_basis_conflicts_in_csv_and_automatic_capture(self):
        raw="date,open,close,basis\n2026-06-08,10,10,"
        self.assertEqual(run(engine.table(raw+"raw",X),**OPTS)["verified_days"],1)
        with self.assertRaisesRegex(ValueError,"复权"):
            run(engine.table(raw+"split",X),**OPTS)
        p=dict(decision(8,X),mode=paper.REPLAY,market="CN")
        plans={(X,p["date"],paper.plans_api.AUTO):p}
        with self.assertRaisesRegex(ValueError,"复权"):
            desk.capture_rows(engine.Account(dict(CFG,**OPTS)),plans,[p],{X:[quote(8,10,basis="split")]})

    def test_grouped_bar_keys_match_in_standard_and_automatic_accounts(self):
        p = dict(decision(8,X),mode=paper.REPLAY,market="CN")
        plans = {(X,p["date"],paper.plans_api.AUTO):p}
        def capture(row):
            return desk.capture_rows(engine.Account(dict(CFG,**OPTS)),plans,[p],{X:[row]})
        def standard(row):
            return ledger([decision(8,X)],{X:[row,quote(9,10)]})["rows"][0]
        for read in (standard, capture):
            with self.subTest(consumer=read.__name__):
                with self.assertRaisesRegex(ValueError,"复权"):
                    read(dict(quote(8,10), **{" Basis ":"split"}))
                with self.assertRaisesRegex(ValueError,"重名"):
                    read(dict(quote(8,10),basis="raw", BASIS="split"))
        bar = dict(quote(8,10), **{"BASIS":"raw", " Close_Flag ":"halt"})
        self.assertEqual(standard(bar)["filled"],0)
        first = capture(bar)[0]
        self.assertEqual((first["basis"],first["close_flag"]),("raw","halt"))
        self.assertNotIn("close_flag",bar)

    @patch.object(paper, "VERSION", "2.16.4")
    def test_legacy_unclassified_labels_keep_original_allocation(self):
        rows = [dict(decision(8,X,9.9),sector="未分類"),dict(decision(8,Y,9.9),sector="")]
        report = ledger(rows,{X:[quote(9,10)],Y:[quote(9,10)]})
        self.assertEqual([r["filled"] for r in report["rows"]],[400,400])

    def test_2164_effect_and_restored_positions_remain_unchanged(self):
        # 用公开 V2.16.4 的 append 独立生成，两笔行业原名不同的旧委托在原版均可成交。
        first=[bar(8,10,X),bar(8,10,Y),plan(400,X,stop=9.9,sector="未知"),plan(400,Y,stop=9.9)]
        last=[dict(bar(9,10,X),close_flag="halt"),bar(9,10,Y)]
        for rows,effect,head in (
            (first,"4622b55d5c3037c2623039985ea3e9699143e1f8b800e7e06ef20110a886904b",
             "a00ab6f409cc1645987422c06825a5aff432aa6686e55615aa5062e64319eaf6"),
            (first+last,"155034b6b7b2a231349e9675d3e14615abfe92daa03ecc230a1d75a026f19a02",
             "ba1393f6494364204b7af3a636768dd45e45f21ecbdbffabb976199fc14dac92")):
            payload=dict(desk.event(rows,"离线演练",config=dict(CFG,**OPTS)),
                         version="2.16.4",schema="continuous-4",effect=effect)
            chain=paper_store.extend([],payload,NOW-timedelta(seconds=2))
            self.assertEqual(chain[0]["sha256"],head)
            prior=desk.evaluate(chain,NOW)
            doc=dict(schema="sim215-backup",id="OLD",events=chain,digest=desk.digest(chain))
            with patch.object(paper_store,"now",return_value=NOW):
                restored=desk.restore(dict(backup=json.dumps(doc)),"COPY")
            self.assertEqual(desk.process(None,restored,NOW).fills,prior.fills)
            if rows==first:
                upgraded,_=desk.append(chain,prior,desk.event(last,"升级后开盘"),NOW)
                new=desk.evaluate(upgraded,NOW)
                self.assertEqual([f["qty"] for f in new.fills],[400])
                self.assertEqual(new.report(NOW)["intervals"][0]["stale"],1)
            else:
                self.assertEqual([f["qty"] for f in prior.fills],[400,400])
                self.assertEqual(prior.report(NOW)["intervals"][0]["stale"],0)
                self.assertEqual(prior.prior_close_halts,{(X,"2026-06-09")})

    def test_halt_is_a_valuation_not_a_new_stop(self):
        for status, remaining, nav in (("halt",400,9600),("open",0,9840),("limit_down",0,9840)):
            with self.subTest(status=status):
                standard = ledger([decision(8,X)], {X:[dict(quote(9,10), c=9.4, close_flag=status),
                                                      dict(quote(10,9.6), c=9)]})
                row, = standard["rows"]
                linked = desk.linked(row, engine.Account(dict(CFG, **OPTS)))
                bars = at_close(status)
                bars[1] = linked
                continuous = run(bars, **OPTS)
                self.assertEqual((row["left"], standard["books"][0]["equity"]), (remaining, nav))
                self.assertEqual((sum(x["qty"] for x in continuous["positions"]), continuous["nav"]),
                                 (remaining, nav))
                self.assertEqual(continuous["curve"][1]["risk"],standard["books"][0]["curve"][1]["risk"])
                self.assertEqual(continuous["fills"][0]["qty"], 400)
                if remaining:  # 次日真实收盘再次触线
                    self.assertEqual(continuous["pending"], [X])
                    self.assertEqual(row["trigger"], "2026-06-10")

    def test_halt_does_not_cancel_prior_stop_or_maturity(self):
        rows = at_close()[:3]
        self.assertEqual(run(rows, **OPTS)["pending"], [])
        due = run(rows, **dict(OPTS, days=1))
        self.assertEqual(due["pending"], [X])
        self.assertEqual(due["orders"][-1]["reason"], "观察期已满")
        delayed = run(at_close("open")[:3]+[item("bar",10,X,flag="halt"),bar(11,9.7,X)], **OPTS)
        self.assertEqual(delayed["fills"][-1]["date"], "2026-06-11")

    def test_previous_closing_protocol_keeps_its_exit_and_restore(self):
        # 独立运行公开 V2.16.3 获得。原协议在收盘停牌时也生成次开退出。
        events = []
        for i,(payload,effect) in enumerate((
                (desk.event([],"建立账户",config=dict(CFG,**OPTS)),
                 "e6312ae9a94ac1b82b6fd6c73a57c32bb3dd8af84a800e2329326f052c274303"),
                (desk.event(at_close(),"复核"),
                 "9d634397d2590cd2fc485fd09f5de94ec7080c4c9859c49c1e24183b8945c801"))):
            payload.update(schema="continuous-3", version="2.16.3", effect=effect)
            events = paper_store.extend(events,payload,NOW-timedelta(seconds=2-i))
        self.assertEqual(events[-1]["sha256"],"58ece97b1af121a28534fe2b7b5978ff767266361c49042eece16ae2f76f7493")
        old = desk.evaluate(events,NOW)
        self.assertEqual(old.values()[0],9840)
        doc=dict(schema="sim215-backup",id="A",events=events,digest=desk.digest(events))
        with patch.object(paper_store,"now",return_value=NOW):
            payload = desk.restore(dict(backup=json.dumps(doc)), "COPY")
        self.assertEqual(desk.process(None,payload,NOW).fills, old.fills)
        new, upgraded = desk.append(events, old, desk.event([item("tick",11,None)],"新口径"), NOW)
        self.assertEqual(upgraded.schema, "continuous-5")
        self.assertEqual(desk.evaluate(new,NOW).values()[0],9840)

    def test_missed_same_day_refill_and_repeated_import(self):
        def observe(split):
            first = [bar(8),plan()]
            tick, price = item("tick",9,None),bar(9,100,close=120)
            groups = [first,[tick],[price],[price]] if split else [first,[tick,price]]
            events,book = [],None
            for i,rows in enumerate(groups):
                events,book = desk.append(events,book,desk.event(rows,"演练",
                    config=None if i else dict(CFG,cap=.5)),NOW-timedelta(seconds=4-i))
            return desk.evaluate(events,NOW).report(NOW)
        batch, late = observe(False), observe(True)
        self.assertEqual(batch["controls"]["missed"],late["controls"]["missed"])
        self.assertEqual((late["controls"]["observed"],late["controls"]["mean"]),(1,20))
        self.assertEqual(late["curve"],batch["curve"])
        self.assertEqual(late["fills"],[])

    def test_missing_is_not_carried_forward_or_turned_into_halt_return(self):
        rows = [bar(8),plan(),item("tick",9,None),bar(10,100,close=120)]
        self.assertEqual(run(rows,cap=.5)["controls"]["observed"],0)
        for stop in ("halt","limit_up"):
            r=run([bar(8),plan(),bar(9,100,close=120,flag=stop)],cap=.5)
            self.assertEqual(r["controls"]["observed"],0)
        r=run([bar(8),plan(),dict(bar(9,100,close=120),close_flag="halt")],cap=.5)
        self.assertEqual(r["controls"]["observed"],0)

    def test_refill_does_not_use_today_to_settle_yesterday(self):
        b=engine.Account(dict(CFG,cap=.5))
        for rows in ([bar(8),plan()], [item("tick",9,None)], [bar(9),plan(day=9)],
                     [bar(10,100,close=110)]):
            b.batch(rows, NOW, "演练")
        self.assertEqual([x["change"] for x in b.missed],[0,10])

    def test_grouped_market_and_stock_must_agree_with_row(self):
        for code in (X,"510300.SH"):
            for name in ("symbol","ticker","证券代码"):
                for value in ("",Y,None):
                    with self.subTest(code=code,name=name,value=value), self.assertRaises(ValueError):
                        ledger([decision(8,X)], {code:[dict(quote(9,10), **{name:value})]})
            report = ledger([decision(8,X)],{code:[dict(quote(9,10),symbol=code,ticker=code.split(".")[0])]})
            self.assertEqual(len(report["rows"]),1)

    def test_continuous_single_csv_conflicts_and_identity(self):
        raw="date,open,close,symbol,ticker\n2026-06-09,10,10,"+X+","
        for value in ("",Y):
            with self.subTest(value=value),self.assertRaises(ValueError):
                engine.table(raw+value,X)
        self.assertEqual(engine.table(raw+X,X),
                         [dict(date="2026-06-09",kind="bar",open="10",close="10",symbol=X)])

    def test_automation_capture_checks_embedded_code(self):
        row = dict(decision(8,X),mode=paper.REPLAY,market="CN")
        plans={(X,row["date"],paper.plans_api.AUTO):row}
        with self.assertRaises(ValueError):
            desk.capture_rows(engine.Account(dict(CFG,**OPTS)),plans,[row],{X:[dict(quote(8,10),ticker=Y)]})

    @patch.object(paper, "VERSION", "2.16.4")
    def test_cross_gate_all_opening_signals(self):
        signals = ("B1","B2","B3","SB1","超级B1","B1 缩量回撤","B3 中继","SB1 放量反包","超级B1 二次企稳",
                   "B2 双口径·平台突破","B2 仅增量版·回升确认")
        for signal in (*signals,"无信号","无有效序列","资料不足","待核","观察","B1 失效","B3 中继观察到期","N/A","B1 待核"):
            with self.subTest(signal=signal):
                d = dict(decision(8,X),signal=signal)
                planned = paper.optimize([d],capital=10000,cost_bps=0)["rows"][0]["planned"]
                r, = ledger([d],{X:[quote(9,10)]})["rows"]
                link=desk.linked(r,engine.Account(dict(CFG,**OPTS)))
                self.assertEqual(planned>0, signal in signals)
                self.assertEqual(r["filled"]>0,signal in signals)
                self.assertEqual(link["kind"], "buy" if signal in signals else "watch")

    def test_explicit_custom_needs_research_basis_and_source_even_on_link(self):
        for source, reason, passed, valid in [
                ("教学记录","复盘演练",True,True), ("教学记录"," ",True,False),
                ("","复盘演练",True,False), ("待核","复盘演练",True,False),
                *(("教学记录", name+status,True,False) for name in paper_engine.ENTRY_SIGNALS
                  for status in ("失效","观察到期","未通过","待核")),
                ("教学记录","信号失效",True,False), ("教学记录","失效",True,False), ("教学记录","未通过",True,False),
                ("教学记录","B1 失效",True,False), ("教学记录","观察",True,False),
                ("教学记录","B3 中继观察到期",True,False), ("教学记录","B1 待核",True,False),
                ("教学记录","无信号",True,False), ("教学记录","复盘演练",False,False)]:
            with self.subTest(source=source,reason=reason,passed=passed):
                d=dict(decision(8,X),signal="自定义",source=source,reason=reason,passed=passed)
                planned=paper.optimize([d],capital=10000,cost_bps=0)["rows"][0]["planned"]
                row, = ledger([d],{X:[quote(9,10)]})["rows"]
                link=desk.linked(row,engine.Account(dict(CFG,**OPTS)))
                acct=run([bar(8,10,X),link,bar(9,10,X)],**OPTS)
                self.assertEqual(planned>0,valid)
                self.assertEqual(row["filled"]>0,valid)
                self.assertEqual(bool(acct["fills"]),valid)
                if valid:
                    self.assertEqual(link["link"]["source"],source)
                    self.assertEqual(link["link"]["reason"],reason)

    def test_link_from_old_pending_unverified_signal_cannot_buy_on_upgrade(self):
        for signal in ("无信号",None,"B1"):
            link=dict(channel="收盘任务",id="old",close=100)
            if signal:
                link.update(signal=signal)
            payload=dict(desk.event([bar(8),plan(link=link)],"原计划",config=CFG),
                         schema="continuous-3", version="2.16.3")
            chain,b=desk.append([],None,payload,NOW-timedelta(seconds=1))
            self.assertTrue(b.pending)
            _,b=desk.append(chain,b,desk.event([bar(9)],"升级"),NOW)
            self.assertEqual(bool(b.fills),signal=="B1")

    def test_code_review_uses_only_the_selected_trading_dates(self):
        raw="date,open,close,symbol\n2026-06-09,10,10,"+X+"\n2026-06-10,9,9,"+Y
        rows=desk.prepare(None,engine.Account(dict(CFG,**OPTS)),
                          dict(bars=[dict(symbol=X,csv=raw)],through="2026-06-09"))
        self.assertEqual([r["symbol"] for r in rows],[X])

    @patch.object(paper,"VERSION","2.16.3")
    def test_legacy_placeholder_fill_preserved_only_in_original_ledger(self):
        d = dict(decision(8,X),signal="资料不足")
        row, = ledger([d],{X:[quote(9,10)]})["rows"]
        self.assertEqual(row["filled"],400)
        self.assertEqual(desk.linked(row,engine.Account(dict(CFG,**OPTS)))["kind"],"watch")


if __name__ == "__main__":
    unittest.main()
