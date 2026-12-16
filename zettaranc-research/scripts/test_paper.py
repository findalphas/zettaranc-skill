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
