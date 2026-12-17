"""独立临时账本。所有价格与时间都是构造的教学样本。"""
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

import paper
import paper_automation as auto
import paper_store as store
from quotes import instant

NOW = "2026-06-10T21:00:00Z"
END = "2026-06-18T21:00:00Z"
DATES = ["2026-06-11", "2026-06-12", "2026-06-15", "2026-06-16", "2026-06-17", "2026-06-18"]


def decision(**kw):
    return dict(dict(symbol="SIM.US", date="2026-06-10", close=100., stop=95., signal="B1",
                     sector="行业一", benchmark="REF.US", environment="偏强待核", passed=True), **kw)


def bars(symbol="SIM.US", seq=(100, 101, 102, 103, 104, 105)):
    return {symbol: [dict(date=d, o=p, c=p) for d, p in zip(DATES, seq)],
            "REF.US": [dict(date=d, open=100, close=100) for d in DATES]}


class Tests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home = self.base/"local/paper"
        self.file = self.home/"paper.json"
        p = patch.object(store, "now", return_value=instant(NOW))
        self.clock = p.start()
        self.addCleanup(p.stop)

    def later(self, text=END):
        self.clock.return_value = instant(text)

    def test_no_files_on_read(self):
        self.assertFalse(paper.summary(self.home)["rows"])
        self.assertFalse(auto.status(self.base)["enabled"])
        self.assertFalse(list(self.base.iterdir()))

    def test_demo(self):
        r = paper.demo()
        self.assertEqual(r, paper.demo())
        self.assertEqual(r["count"], 3)
        self.assertEqual(r["books"][0]["completed"], 2)
        self.assertEqual([row["mode"] for row in r["rows"]], [paper.REPLAY]*3)
        self.assertIn("防线", paper.markdown(r))
        self.assertIn("半程收回动态仓", paper.markdown(r))
        self.assertIn(r["head"], paper.markdown(r))

    def test_earliest_visible_moment(self):
        self.later("2026-06-10T20:29:59Z")
        with self.assertRaisesRegex(ValueError, "未到"):
            paper.update(self.home, [decision()])
        self.assertFalse(self.file.exists())
        self.later("2026-06-10T20:30:00Z")
        row, = paper.update(self.home, [decision()])["rows"]
        self.assertEqual(row["mode"], paper.FORWARD)
        self.assertEqual(row["deadline"], "2026-06-11T13:30:00+00:00")

    def test_known_at(self):
        for known in ("2026-06-10T19:59:00Z", "2026-06-10T21:00:01Z", "2026-06-10T19:59:00"):
            with self.assertRaises(ValueError):
                paper.update(self.home, [decision(known_at=known)])

    def test_late_and_explicit_replay(self):
        paper.update(self.home, [decision()], replay=True)
        self.later("2026-06-11T13:30:00Z")
        r = paper.update(self.home, [decision(symbol="SECOND.US")])
        self.assertEqual({p["mode"] for p in r["rows"]}, {paper.REPLAY})

    def test_holiday_and_early_close(self):
        self.later("2026-11-27T18:30:00Z")
        row, = paper.update(self.home, [decision(date="2026-11-27")])["rows"]
        self.assertEqual(row["deadline"], "2026-11-30T14:30:00+00:00")
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision(date="2026-11-26")])

    def test_multi_market_separation(self):
        r = paper.update(self.home, [decision(), decision(symbol="000660.KS", benchmark="069500.KS"),
                                    decision(symbol="0700.HK", benchmark="2800.HK"),
                                    decision(symbol="600000.SH", benchmark="510300.SH")])
        self.assertEqual({b["currency"] for b in r["books"]}, {"CNY", "KRW", "HKD", "USD"})
        self.assertEqual(r["rows"][0]["lot"], 100)
        self.assertEqual(r["rows"][1]["block"], "缺交易单位")
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision(benchmark="069500.KS")])

    def test_same_time_distinct_ledgers(self):
        paper.update(self.home, [decision()])
        self.clock.return_value += timedelta(seconds=1)
        r = paper.update(self.home, [decision(symbol="OTHER.US")], replay=True)
        self.assertEqual({b["mode"] for b in r["books"]}, {paper.REPLAY, paper.FORWARD})

    def test_idempotent_and_frozen(self):
        first = paper.update(self.home, [decision()])
        original = self.file.read_bytes()
        self.assertEqual(first["head"], paper.update(self.home, [decision()])["head"])
        for kwargs in (dict(horizon=10), dict(capital=2000), dict(risk_pct=3),
                       dict(decisions=[decision(stop=91)]), dict(decisions=[decision(signal="B2")])):
            with self.assertRaises(ValueError):
                paper.update(self.home, **kwargs)
        self.assertEqual(self.file.read_bytes(), original)

    def test_bad_values(self):
        for d in [decision(extra=1), decision(lot=-1), decision(lot=True), decision(passed="true"),
                  decision(close=float("inf")), decision(stop=float("nan")), decision(symbol="xxx/..")]:
            with self.assertRaises(ValueError):
                paper.update(self.home, [d])
        for kwargs in (dict(cap_pct=0), dict(capital=-1), dict(cost_bps=600), dict(horizon=0)):
            with self.assertRaises(ValueError):
                paper.update(self.home, [decision()], **kwargs)

    def test_zero_volume_aliases_halt_and_replay(self):
        paper.update(self.home, [decision()])
        self.later()
        first = None
        for fields in [dict(v=0), dict(volume="0"), dict(v="0.0", volume=0), dict(volume=" 0e0 ")]:
            with self.subTest(fields=fields):
                quote = dict(date=DATES[0], o=100, c=104, **fields)
                report = paper.update(self.home, bars={"SIM.US": [quote]})
                row, = report["rows"]
                self.assertEqual((row["status"], row["filled"]), ("未成交", 0))
                self.assertEqual(report["books"][0]["equity"], 100000)
                first = first or self.file.read_bytes()
                self.assertEqual(self.file.read_bytes(), first)

    def test_invalid_volume_cannot_mutate_ledger(self):
        paper.update(self.home, [decision()])
        before = self.file.read_bytes()
        self.later()
        bad = [dict(volume=v) for v in [-1, "NaN", None, float("inf"), True, False, "", "abc", 10**19]]
        bad += [dict(v=1, volume=0), dict(v="0", volume=1),
                dict(volume="0", flag="open"), dict(v=10, flag="halt")]
        for fields in bad:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                paper.update(self.home, bars={"SIM.US": [dict(date=DATES[0], o=100, c=100, **fields)]})
            self.assertEqual(self.file.read_bytes(), before)
        ok = dict(date=DATES[0], o=100, c=100, v=123, volume="123.0", flag="open")
        self.assertGreater(paper.update(self.home, bars={"SIM.US": [ok]})["rows"][0]["filled"], 0)

    def test_idempotent_bars(self):
        paper.update(self.home, [decision()])
        self.later()
        s = paper.update(self.home, bars=bars())
        self.assertEqual(paper.update(self.home, bars=bars()), s)
        with self.assertRaises(ValueError):
            paper.update(self.home, bars=bars(seq=(105,)))
        self.assertEqual(s["batches"], 2)

    def test_basis_and_close_conflict(self):
        paper.update(self.home, [decision(basis="split")])
        self.later()
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision(date=DATES[0], basis="raw")])
        b = bars()
        b["SIM.US"][0]["basis"] = "raw"
        with self.assertRaises(ValueError):
            paper.update(self.home, bars=b)
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision(date=DATES[0], close=99)], bars=bars())

    def test_no_early_quotes(self):
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision()], bars())
        self.assertFalse(self.file.exists())

    def test_missing_basis_does_not_disable_stock_or_benchmark_checks(self):
        self.later()
        for symbol in ("SIM.US","REF.US"):
            with self.subTest(symbol=symbol), self.assertRaisesRegex(ValueError,"复权"):
                paper.update(self.home,[decision()],{symbol:[dict(date=d,o=100,c=100,basis=b)
                    for d,b in zip(DATES,("raw","","split"))]})
            self.assertFalse(self.file.exists())

    def test_basis_survives_reload_and_rejects_conflicting_later_data(self):
        self.later()
        first=dict(date=DATES[0],o=100,c=100,basis="raw")
        result=paper.update(self.home,[decision()],{"SIM.US":[first]})
        self.assertIn("人工核对",paper.markdown(result))
        self.assertEqual(store.read(self.file)[0]["payload"]["bars"]["SIM.US"][0]["basis"],"raw")
        raw=self.file.read_bytes()
        self.later("2026-06-18T21:01:00Z")
        self.assertEqual(result,paper.update(self.home,bars={"SIM":[dict(first,basis="")]}))
        for batch in (dict(decisions=[decision(date=DATES[1],basis="split")]),
                      dict(bars={"SIM":[dict(first,date=DATES[1],basis="split")]}),
                      dict(bars={"SIM.US":[dict(first,basis="split")]})):
            with self.subTest(batch=batch), self.assertRaisesRegex(ValueError,"复权"):
                paper.update(self.home,**batch)
            self.assertEqual(self.file.read_bytes(),raw)

    def test_later_basis_evidence_preserves_earlier_snapshot(self):
        self.later()
        first=dict(date=DATES[0],o=100,c=100)
        prior=paper.update(self.home,[decision()],{"SIM.US":[first]})
        self.later("2026-06-18T21:01:00Z")
        report=paper.update(self.home,bars={"SIM":[dict(first,basis="raw")]})
        self.assertEqual((report["batches"],report["rows"]),(2,prior["rows"]))
        self.assertEqual(paper.summary(self.home,at=prior["recorded"]),prior)
        with self.assertRaisesRegex(ValueError,"复权"):
            paper.update(self.home,bars={"SIM":[dict(first,date=DATES[1],basis="split")]})

    def test_first_judgment_halted_blocks_personal_plan_and_preview(self):
        self.later()
        raw,body=self.manual()
        prices=bars(seq=(11.26,11.27))
        prices["SIM.US"].insert(0,dict(date=raw["date"],o=11.25,c=11.26,flag="open",close_flag="halt"))
        report=paper.update(self.home,[raw],prices,research=body)
        row,=report["rows"]
        for result in (row,row["personal"]):
            self.assertEqual((result["planned"],result["filled"]),(0,0))
            self.assertIn("停牌",result["block"])
        self.assertIn("停牌",paper.preview(self.home,body))
        self.assertEqual(report,paper.summary(self.home))

    def test_transactional(self):
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision(), decision(stop=88)])
        self.assertFalse(self.file.exists())
        with store.writing(self.file):
            with self.assertRaisesRegex(ValueError, "任务"):
                paper.update(self.home, [decision()])
        with patch.object(store.os, "replace", side_effect=OSError("忙")):
            with self.assertRaises(OSError):
                paper.update(self.home, [decision()])
        self.assertFalse(list(self.home.iterdir()))

    def test_truncation_and_tamper(self):
        paper.update(self.home, [decision()])
        self.later()
        paper.update(self.home, bars=bars())
        original = self.file.read_bytes()
        for changed in (original[:-40], original.replace(b"SIM.US", b"NEW.US"), original+b"\n"):
            self.file.write_bytes(changed)
            with self.assertRaises(ValueError):
                paper.summary(self.home)
            with self.assertRaises(ValueError):
                paper.update(self.home, [decision()])
            self.assertEqual(self.file.read_bytes(), changed)

    def test_chain_cutoff(self):
        one = paper.update(self.home, [decision()])
        self.later()
        two = paper.update(self.home, bars=bars())
        self.assertEqual(paper.summary(self.home, at=NOW), one)
        self.assertNotEqual(one["head"], two["head"])
        self.assertFalse(paper.summary(self.home, "2026-06-10T20:59:59Z")["count"])
        self.assertEqual(paper.summary(self.home)["sha256"], two["sha256"])
        with self.assertRaises(ValueError):
            paper.summary(self.home, "2026-06-19T20:59:59Z")

    def test_cash_and_budget(self):
        candidates = [decision(symbol=f"A{n}", sector=str(n//4), stop=99.99) for n in range(11)]
        result = paper.optimize(candidates)
        self.assertLessEqual(result["planned_risk"], 2000)
        self.assertLessEqual(result["planned_cash"], 90000)
        r = paper.optimize(candidates[:4])
        self.assertLessEqual(r["planned_cash"], 40000)
        self.assertEqual(len({x["planned"] for x in r["rows"]}), 1)
        self.assertLessEqual(paper.optimize([decision()], risk_pct=.1)["planned_risk"], 100)
        self.assertLessEqual(paper.optimize([decision()], cap_pct=1)["planned_cash"], 1000)

    def test_rejected_watch(self):
        paper.update(self.home, [decision(environment="防守"), decision(symbol="C.US", stop=None),
                                 decision(symbol="D.US", passed=False, reason="行业落后")])
        self.later()
        rows = paper.update(self.home, bars=bars())["rows"]
        self.assertTrue(all(p["status"] == "未通过" for p in rows))
        self.assertEqual(rows[-1]["observed_pct"], 5.)
        self.assertIsNone(rows[-1]["net_pct"])
        self.assertEqual(rows[0]["observation"], "观察窗首尾缺价")

    def test_quote_gaps_suspend_and_resume(self):
        paper.update(self.home, [decision()])
        self.later()
        b = bars()
        omitted = b["SIM.US"].pop(1)
        bad = paper.update(self.home, bars=b)
        self.assertIsNone(bad["books"][0]["equity"])
        self.assertIn("2026-06-12", bad["books"][0]["gap"][0])
        self.assertIsNone(bad["rows"][0]["net_pct"])
        self.clock.return_value += timedelta(seconds=1)
        good = paper.update(self.home, bars={"SIM.US": [omitted]})
        self.assertEqual(good["rows"][0]["status"], "已退出")
        self.assertEqual(paper.summary(self.home, at=END), bad)

    def test_benchmark_gap(self):
        paper.update(self.home, [decision()])
        self.later()
        r = paper.update(self.home, bars={"SIM.US": bars()["SIM.US"]})
        self.assertIsNone(r["rows"][0]["excess_pct"])
        self.assertIsNone(r["books"][0]["matched_excess_pct"])
        self.assertIsNotNone(r["books"][0]["equity"])

    def test_realized_account(self):
        paper.update(self.home, [decision()])
        self.later()
        r = paper.update(self.home, bars=bars())
        row, = r["rows"]
        book, = r["books"]
        self.assertEqual(row["entry"], DATES[0])
        self.assertEqual(row["exit"], DATES[-1])
        self.assertEqual(row["fills"][2]["date"], DATES[3])
        self.assertEqual(row["fills"][2]["part"], "trade")
        self.assertAlmostEqual(book["cash"], 100000+row["pnl"], places=5)
        self.assertAlmostEqual(book["equity"], book["cash"])
        self.assertEqual(book["coverage_pct"], 100)
        self.assertAlmostEqual(row["benchmark_pct"], ((1-.001)/(1+.001)-1)*100, places=5)
        self.assertAlmostEqual(row["excess_pct"], row["net_pct"]-row["benchmark_pct"], places=5)

    def test_stop_and_delay(self):
        paper.update(self.home, [decision()])
        self.later()
        b = bars()
        b["SIM.US"][0]["c"] = 95
        b["SIM.US"][1]["flag"] = "limit_down"
        b["SIM.US"][2]["o"] = 92
        r = paper.update(self.home, bars=b)["rows"][0]
        self.assertEqual(r["trigger"], DATES[0])
        self.assertEqual(r["delays"], [DATES[1]])
        self.assertEqual(r["exit"], DATES[2])
        self.assertTrue(r["net_pct"] < 0)

    def test_no_chase_and_limited_orders(self):
        paper.update(self.home, [decision(), decision(symbol="ALT.US")])
        self.later()
        b = bars(seq=(94, 102))
        b["ALT.US"] = [dict(date=DATES[0], o=101, c=99, flag="limit_up")]
        r = paper.update(self.home, bars=b)
        self.assertTrue(all(x["status"] == "未成交" for x in r["rows"]))
        self.assertEqual(r["books"][0]["equity"], 100000)

    def test_prior_exposure_prevents_repeat(self):
        paper.update(self.home, [decision()])
        self.later("2026-06-11T20:30:01Z")
        b = {"SIM.US": [dict(date=DATES[0], o=106, c=100)]}
        r = paper.update(self.home, [decision(date=DATES[0])], bars=b)
        first, second = r["rows"]
        self.assertLess(first["filled"], first["planned"])
        self.assertEqual(first["status"], "持有中")
        self.assertEqual(r["books"][0]["completed"], 0)
        self.assertIn("仍有持仓", second["block"])

    def manual(self, cap=8, shares=0, nav=1000, **extra):
        raw = decision(close=11.26, stop=11.10, basis="raw", signal="B3")
        body = dict(version=paper.VERSION, demo=False, schema="dossier-1", day=raw["date"],
                    symbol=raw["symbol"], basis="raw", benchmark="REF.US", price=11.26,
                    gates=dict(passed=True, signal="B3", reasons=[], environment=raw["environment"]),
                    position=dict(nav=nav, shares=shares, cap=cap, stop=11.10, risk_pct=1),
                    assumptions=dict(dict(cap_pct=10, overlap=0, used_risk=0), **extra))
        raw["source"] = paper.quotes.digest(body)
        return raw, body

    def test_individual_vs_standard(self):
        raw, body = self.manual()
        text = paper.preview(self.home, body)
        self.assertIn("新增 8 股", text)
        self.assertIn("1774 股", text)
        self.assertFalse(self.file.exists())
        row, = paper.update(self.home, [raw], research=body)["rows"]
        self.assertEqual((row["planned"], row["personal"]["planned"]), (1774, 8))
        self.assertEqual(row["channel"], "一键研究")
        self.assertEqual(row["rule_version"], paper.VERSION)
        self.assertIsNone(row["personal"]["pnl"])
        self.later()
        report = paper.update(self.home, bars=bars(seq=(11.25, 11, 10.9, 10, 10, 11)))
        row, = report["rows"]
        personal = row["personal"]
        self.assertEqual(personal["status"], "已退出")
        self.assertEqual(personal["filled"], 8)
        self.assertAlmostEqual(personal["pnl"], 8*(10.9*.999-11.25*1.001))
        self.assertAlmostEqual(personal["curve"][-1]["equity"], 1000+personal["pnl"])
        self.assertEqual(personal["nav_change_pct"], personal["curve"][-1]["net_pct"])
        self.assertEqual(report["books"][0]["net_pct"], report["books"][0]["curve"][-1]["net_pct"])
        self.assertIn("个人计划与标准模拟", paper.markdown(report))
        self.assertEqual(paper.research_at(self.home,raw["source"])["position"],body["position"])

    def test_personal_existing_overlap_and_gap(self):
        raw, body = self.manual(shares=5, overlap=10)
        row, = paper.update(self.home, [raw], research=body)["rows"]
        self.assertEqual(row["personal"]["planned"], 2)
        self.later()
        missing = paper.summary(self.home)["rows"][0]["personal"]
        self.assertEqual(missing["status"], "待补数据")
        self.assertIsNone(missing["nav_change_pct"])
        report = paper.update(self.home, bars=bars(seq=(12, 13, 12, 11, 10, 10)))
        self.assertEqual(report["rows"][0]["personal"]["filled"], 2)

    def test_missing_budget_cannot_create_personal_quantity(self):
        raw, body = self.manual(used_risk=None)
        row, = paper.update(self.home, [raw], research=body)["rows"]
        self.assertEqual(row["personal"]["planned"], 0)
        self.assertIn("不全", row["personal"]["block"])

    def test_personal_disagreement_rejected(self):
        raw, body = self.manual()
        with self.assertRaises(ValueError):
            paper.update(self.home, [dict(raw,stop=11)], research=body)
        self.assertFalse(self.file.exists())

    def test_distinct_manual_auto_same_day(self):
        raw, body = self.manual()
        r = dict(raw, passed=False, reason="自动未通过", source="教学日报")
        paper.update(self.home, [r], automatic=True)
        self.clock.return_value += timedelta(seconds=2)
        report = paper.update(self.home, [raw], research=body)
        self.assertEqual(report["count"], 2)
        self.assertEqual({b["channel"] for b in report["books"]}, {"一键研究","收盘任务"})
        comp, = report["comparisons"]
        self.assertTrue(comp["manual_passed"])
        self.assertFalse(comp["auto_passed"])
        self.assertIsNone(comp["manual_minus_auto_pct"])
        self.assertEqual(paper.summary(self.home, at=NOW)["count"], 1)
        self.assertEqual(paper.update(self.home, [raw], research=body), report)
        with self.assertRaises(ValueError):
            paper.update(self.home, [decision(close=10, basis="raw")])

    def test_same_day_paired_results(self):
        raw, body = self.manual()
        paper.update(self.home, [raw], research=body)
        self.clock.return_value += timedelta(seconds=2)
        paper.update(self.home, [dict(raw, source="日报")], automatic=True)
        self.later()
        result = paper.update(self.home, bars=bars(seq=(11.25, 11, 10.9, 10, 10, 11)))
        self.assertEqual(result["comparisons"][0]["manual_minus_auto_pct"], 0.)
        for b in result["books"]:
            self.assertEqual((b["due"],b["unresolved"]), (1,0))

    def test_separate_replay_from_forward(self):
        raw, body = self.manual()
        paper.update(self.home, [raw], research=body)
        self.later()
        result = paper.update(self.home, [dict(raw,source="日报")],
                              bars(seq=(11.25, 11, 10.9, 10, 10, 11)), automatic=True)
        self.assertEqual([x["completed"] for x in result["books"]], [1,1])
        self.assertFalse(result["comparisons"][0]["same_basis"])
        self.assertIsNone(result["comparisons"][0]["manual_minus_auto_pct"])

    def test_day_coverage_and_maturity(self):
        paper.update(self.home,[decision(passed=False)])
        self.later("2026-06-12T21:00:01Z")
        paper.update(self.home,[decision(passed=False,date="2026-06-12")])
        self.later()
        b, = paper.summary(self.home)["books"]
        self.assertEqual(b["registered_days"],2)
        self.assertEqual(b["missing_dates"],["2026-06-11"])
        self.assertEqual((b["due"],b["unresolved"]), (1,1))

    def test_legacy_ledger_is_preserved(self):
        cfg = paper.config(100000, 2, 20, 10, 5)
        original = paper._freeze(paper._decision(decision()), instant(NOW), 5, False)
        payload = dict(version="2.13.0", calendar="original", config=cfg, decisions=[original], bars={})
        chain = store.extend([],payload,instant(NOW))
        with store.writing(self.file):
            store.commit(self.file,chain)
        self.later()
        row, = paper.update(self.home, bars=bars())["rows"]
        self.assertEqual((row["channel"],row["rule_version"],row["status"]),("旧版合并","2.13.0","已退出"))
        self.assertEqual(store.read(self.file)[0],chain[0])

    def lots(self):
        return ("symbol,lot,since,until,known_on,source\n"
                "0700.HK,100,2026-06-09,2026-06-11,2026-06-10,https://www.hkex.com.hk/teaching.xlsx\n")

    def test_lot_dates_and_consent(self):
        lots = paper.paper_lots
        for text, approved in [(self.lots(),False), (self.lots().replace(",100,",",1.5,"), True),
              (self.lots().replace("hkex.com.hk","hkex.com.hk.invalid"),True),
              (self.lots().replace("0700.HK","SIM.US"),True), (self.lots()+self.lots().splitlines()[1],True)]:
            with self.assertRaises(ValueError):
                lots.save(self.home,text,approved)
        result = lots.save(self.home,self.lots(),True)
        self.assertEqual(result["count"],1)
        table = lots.load(self.home)
        self.assertIsNone(lots.resolve(table,"0700.HK","2026-06-09"))
        self.assertEqual(lots.resolve(table,"0700.HK","2026-06-11")["lot"],100)
        self.assertIsNone(lots.resolve(table,"0700.HK","2026-06-12"))
        self.assertIsNone(lots.resolve(table,"0005.HK","2026-06-11"))

    def test_hk_auto_frozen_lot(self):
        raw = decision(symbol="0700.HK",benchmark="2800.HK")
        saved = paper.paper_lots.save(self.home,self.lots(),True)
        row, = paper.update(self.home,[raw], automatic=True)["rows"]
        self.assertEqual(row["planned"], 100)
        self.assertEqual(row["lot_evidence"]["sha256"],saved["sha256"])
        with self.assertRaises(ValueError):
            paper.update(self.home,[dict(raw,lot=500)])
        paper.paper_lots.save(self.home,self.lots().replace(",100,",",500,"),True)
        self.assertEqual(paper.summary(self.home)["rows"][0]["lot"],100)
        self.assertEqual(paper.summary(self.home)["rows"][0]["planned"],100)

    def test_hk_no_default_and_no_contact(self):
        raw = decision(symbol="0700.HK",benchmark="2800.HK")
        paper.paper_lots.save(self.home,self.lots().replace("2026-06-10","2026-06-11"),True)
        row, = paper.update(self.home,[raw], automatic=True)["rows"]
        self.assertEqual((row["planned"],row["block"]),(0,"缺交易单位"))
        with patch.object(store,"read",side_effect=AssertionError("不应读取个人资料")), \
                patch.object(paper.paper_lots,"load",side_effect=AssertionError("不应读取个人单位表")):
            _, body = self.manual()
            text = paper.preview(self.home,dict(body,symbol="0700.HK",demo=True))
            self.assertIn("待核",text)

    def test_forward_completion_requires_mature_window_and_known_exit(self):
        paper.update(self.home, [decision()])
        prices = bars(seq=(100, 91, 90, 99, 99, 97))
        self.later("2026-06-15T21:00:00Z")
        r = paper.update(self.home, bars={k:v[:3] for k,v in prices.items()})
        book = r["books"][0]
        self.assertEqual((book["completed"],book["forward_samples"],book["due"]), (1,0,0))
        self.later()
        r = paper.update(self.home, bars=prices)
        b = r["books"][0]
        self.assertEqual((b["due_settled"], b["forward_samples"], b["forward_assumed"]), (1,1,1))
        self.assertEqual((b["forward_paired"],b["forward_outperformed"],b["forward_gains"]), (1,0,0))
        self.assertEqual(paper.demo()["books"][0]["forward_samples"], 0)

    def test_forward_missing_benchmark_distinct_from_zero(self):
        paper.update(self.home, [decision()])
        self.later()
        book = paper.update(self.home, bars={"SIM.US":bars()["SIM.US"]})["books"][0]
        self.assertEqual((book["forward_samples"],book["forward_gains"],book["forward_paired"]),(1,1,0))
        self.assertIsNone(book["matched_excess_pct"])

    def test_logged_close_coverage_terminal_state_and_cutoff(self):
        import automation_engine as engine
        job = dict(id="a"*16,kind="close",time="06:00",retries=0)
        def record(day, state, now, task=job):
            slot = dict(date=day,status=state,reason="教学时段",end=(now+timedelta(minutes=30)).isoformat())
            return engine.run(self.base,task,slot,now,lambda *args:"完成")
        self.assertEqual(auto.coverage(self.base), [])
        record("2026-06-10","due", instant(NOW))
        record("2026-06-11","missed", instant(NOW)+timedelta(days=1))
        record("2026-06-12","blocked", instant(NOW)+timedelta(days=2))
        record("2026-06-12","rest", instant(NOW)+timedelta(days=2),
               dict(job,id="b"*16,kind="knowledge"))
        self.later()
        r, = auto.coverage(self.base, at=NOW)
        self.assertEqual((r["logged_days"],r["success"],r["pending"],r["missed"]), (1,1,0,0))
        r, = auto.coverage(self.base)
        self.assertEqual(r["logged_days"], 3)
        self.assertEqual(r["missed_dates"], ["2026-06-11"])
        self.assertEqual(r["blocked_dates"], ["2026-06-12"])
        self.assertEqual(r["rest"],0)
        with self.assertRaises(ValueError):
            auto.coverage(self.base,at="2026-06-19T00:00:00Z")

    def test_hk_sheet_to_automatic_lot(self):
        from io import BytesIO
        import hk_reference, zipfile
        # 只生成与官方文件相同结构的测试行，不能依赖本机原表。
        fixture = [
            dict(A="Updated as at 10/06/2026"),
            dict(A="Stock Code",C="Category",E="Board Lot"),
            dict(A="00001",C="Equity",E="100"),
            dict(A="00002",C="Exchange Traded Products",D="Exchange Traded Funds",E="500"),
            dict(A="00003",C="Warrants",E="10"),
            dict(A="00004",C="Equity",E="N/A")]
        body = "".join("<row>"+"".join(f'<c r="{k}{i}" t="str"><v>{v}</v></c>'
                       for k,v in fields.items())+"</row>" for i,fields in enumerate(fixture,1))
        stream = BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            z.writestr("xl/worksheets/sheet1.xml", '<sheet xmlns="test">'+body+'</sheet>')
        table = hk_reference.convert(stream.getvalue())
        self.assertEqual((table["day"],table["count"],table["skipped"]), ("2026-06-10",2,1))
        paper.paper_lots.save(self.home,table["csv"],True)
        rows = paper.update(self.home, [decision(symbol=f"{i}.HK",benchmark="2800.HK")
                            for i in (1,2,3)],automatic=True)["rows"]
        self.assertEqual([r["lot"] for r in rows], [100,500,None])
        self.assertEqual([r["planned"] for r in rows], [100,0,0])
        self.assertEqual(rows[2]["block"], "缺交易单位")
        with self.assertRaises(ValueError):
            hk_reference.convert(b"corrupt")

    def test_auto_consent_and_disable(self):
        for on, confirm in [(True, False), (False, 1), ("true", True)]:
            with self.assertRaises(ValueError):
                auto.enable(self.base, on, confirm)
        self.assertTrue(auto.enable(self.base, True, True)["enabled"])
        self.assertFalse((self.base/"local").exists())
        self.assertFalse(auto.enable(self.base, False, True)["enabled"])
        self.assertEqual(auto.capture(self.base, self.base, {}), "")

    def test_automatic_close_verified_and_idempotent(self):
        sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2]/"tools")]
        import test_job_actions as testjobs
        instance = testjobs.ActionTests()
        instance.setUp()
        self.addCleanup(instance.doCleanups)
        with patch.object(store, "now", wraps=lambda: paper.datetime.now(paper.quotes.UTC)):
            key = instance.setup_pool(csv=True)
            job = instance.job("close", key)
            def close():
                return testjobs.actions.perform(instance.root, job, testjobs.SLOT, testjobs.NOW)
            self.assertIn("日报已核验", close())
            root = instance.root/"local/paper"
            self.assertFalse(root.exists())
            auto.enable(instance.root, True, True)
            self.assertIn("模拟登记", close())
            self.assertIn("未重复执行", close())
            result = paper.summary(root)
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["batches"], 1)
            self.assertEqual(result["rows"][0]["symbol"], "DRAM.US")
            self.assertEqual(result["rows"][0]["status"], "未通过")
            auto.enable(instance.root, False, True)
            self.assertNotIn("模拟登记", close())


if __name__ == "__main__":
    unittest.main()
