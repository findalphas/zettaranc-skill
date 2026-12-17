"""回放、成交、统计与冻结协议的离线验收。"""
from datetime import date, timedelta
import json
from math import inf, nextafter
from pathlib import Path
import tempfile
import unittest

from casebook import encoded, sha
from engine import load_bars
from execution import Simulator, read_flags
from study import DEFAULT, HERE, VARIANTS, demo_inputs, freeze, prepare, read_plan, replay, run, waiting
from study_stats import paired, sign_test, summarize, verdict


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(read_plan(DEFAULT), horizon=3, fee_bps=0, slippage_bps=0)
        self.days = [str(date(2025, 1, 2) + timedelta(days=i)) for i in range(14)]
        self.bars = dict(stock=[dict(date=d, o=100+i, c=105) for i, d in enumerate(self.days)],
                         market=[dict(date=d, o=200+i) for i, d in enumerate(self.days)])
        self.flags = {}
        self.sim = Simulator(self.bars, self.flags, self.p)
        self.d = self.days[0]

    def test_next_open_and_same_benchmark_dates(self):
        r = self.sim.trade(self.d)
        self.assertEqual((r["entry"], r["exit"]), (self.days[1], self.days[4]))
        self.assertAlmostEqual(r["net"], 300/101)
        self.assertAlmostEqual(r["excess"], 300/101 - 300/201)

    def test_buy_blocks_are_not_retried(self):
        for flag in ("halt", "limit_up"):
            self.flags[self.days[1]] = flag
            self.assertEqual(self.sim.trade(self.d)["status"], "buy_"+flag)
        self.flags[self.days[1]] = "limit_down"
        self.assertEqual(self.sim.trade(self.d)["status"], "filled")

    def test_strict_and_assumed(self):
        self.assertEqual(self.sim.trade(self.d)["assumed"], 4)
        self.p["require_flags"] = True
        self.assertEqual(self.sim.trade(self.d)["status"], "buy_unknown")
        self.flags.update(dict.fromkeys(self.days, "open"))
        self.assertEqual(self.sim.trade(self.d)["assumed"], 0)
        del self.flags[self.days[3]]
        self.assertEqual(self.sim.trade(self.d)["status"], "path_missing")

    def test_delay_and_censor(self):
        self.flags.update({self.days[4]: "limit_down", self.days[5]: "halt"})
        r = self.sim.trade(self.d)
        self.assertEqual((r["exit"], r["delayed"]), (self.days[6], ["limit_down", "halt"]))
        self.assertAlmostEqual(r["benchmark"], 500/201)
        self.flags[self.days[6]] = "halt"
        self.assertEqual(self.sim.trade(self.d)["status"], "sell_halt")
        self.assertNotIn("net", self.sim.trade(self.d))

    def test_missing_delisted(self):
        del self.sim.stock[self.days[2]]
        self.assertEqual(self.sim.trade(self.d)["status"], "path_missing")
        self.sim.delisted = self.days[1]
        self.assertEqual(self.sim.trade(self.d)["status"], "sell_delisted")

    def test_fixed_and_missing_levels(self):
        self.sim.stock[self.days[1]]["c"] = 90
        self.assertEqual(self.sim.trade(self.d, "white")["status"], "no_level")
        for method in ("fixed", "white", "yellow", "signal", "key"):
            r = self.sim.trade(self.d, method, 90)
            self.assertEqual((r["trigger"], r["exit"]), (self.days[1], self.days[2]))
            self.assertEqual(r["price"], 101)
            self.assertEqual(r["exit_price"], 102)

    def test_fixed_stop_grid_and_adjacent_quotes(self):
        entry, following = self.days[1:3]
        for opening in range(1, 101):
            level = opening * 95 / 100
            for close in (nextafter(level, 0), level, nextafter(level, inf)):
                with self.subTest(opening=opening, close=close):
                    self.sim.stock[entry].update(o=opening, c=close)
                    result = self.sim.trade(self.d, "fixed")
                    self.assertEqual(result["level"], level)
                    self.assertEqual(result["trigger"], entry if close <= level else None)
                    self.assertEqual(result["exit"], following if close <= level else self.days[4])

    def test_fixed_stop_full_b3_replay(self):
        stock = load_bars(HERE.parent/"data/synthetic.csv", date(2026, 6, 10))
        for day, opening, close in (("2026-06-11", 12, 11.4), ("2026-06-12", 11.4, 12), ("2026-06-15", 12.6, 12.6)):
            stock.append(dict(stock[-1], date=day, o=opening, l=min(opening, close)-.02, h=max(opening, close)+.01, c=close))
        market = [dict(row, o=100, c=100, h=101, l=99) for row in stock]
        meta = dict(delisted=None, id="demo", benchmark="ABC.US", region="US", group="US/EQUITY/raw")
        self.p.update(horizon=2, max_delay=0)
        for close in (11.39, 11.4, 11.41):
            with self.subTest(close=close):
                stock[-3]["c"] = close
                events, _ = replay(meta, dict(stock=stock, market=market), {}, self.p, {"base": {}})
                event = next(row for row in events if row["signal"] == "B3")
                self.assertEqual((event["exit"], event["net"]), ("2026-06-15", 5))
                fixed = event["alternatives"]["fixed"]
                self.assertEqual(fixed["level"], 11.4)
                self.assertEqual(fixed["trigger"], "2026-06-11" if close <= 11.4 else None)
                self.assertEqual(fixed["exit"], "2026-06-12" if close <= 11.4 else "2026-06-15")
                self.assertEqual(fixed["net"], -5 if close <= 11.4 else 5)

    def test_fractional_stop_is_not_rounded_to_cents(self):
        self.p.update(stop_pct=3.125)
        for close in (8.5249, 8.525, 8.5251):
            with self.subTest(close=close):
                self.sim.stock[self.days[1]].update(o=8.8, c=close)
                result = self.sim.trade(self.d, "fixed")
                self.assertEqual(result["level"], 8.525)
                self.assertEqual(result["trigger"], self.days[1] if close <= 8.525 else None)

    def test_fees_both_sides(self):
        self.p.update(fee_bps=10, slippage_bps=50, sell_tax_bps=15)
        result = self.sim.trade(self.d)
        self.assertAlmostEqual(result["net"], (104*.995*.9975/(101*1.005*1.001)-1)*100)
        self.assertLess(result["net"], result["gross"])

    def test_mark_drawdown_giveback(self):
        self.sim.stock[self.days[1]]["c"] = 120
        self.sim.stock[self.days[2]]["c"] = 90
        r = self.sim.trade(self.d)
        self.assertAlmostEqual(r["giveback"], 1600/101)
        self.assertAlmostEqual(r["drawdown"], -25)

    def test_overlap_and_purge(self):
        self.assertIsNone(self.sim.window(self.d, "B1"))
        self.assertEqual(self.sim.window(self.days[6], "B1"), "overlap")
        self.assertIsNone(self.sim.window(self.days[6], "B2"))
        self.assertIsNone(self.sim.window(self.days[7], "B1"))
        self.assertEqual(self.sim.window(self.days[8], "B1"), "purged")
        self.p["test_start"] = self.days[6]
        self.assertEqual(self.sim.window(self.d, "B3"), "purged")
        self.p["test_start"] = self.days[7]
        self.assertIsNone(self.sim.window(self.d, "B3"))

    def test_waiting_needs_same_parent_and_same_end(self):
        rows = [dict(date=d, active=None, prior=None) for d in self.days]
        a = dict(i=0, step=1)
        rows[1].update(active=a, prior=a)
        rows[2].update(active=dict(step=2, i=2), prior=a)
        r = waiting(self.sim, rows, 0)
        self.assertEqual((r["entry"], r["exit"]), (self.days[3], self.days[4]))
        rows[2]["prior"] = dict(i=1)
        self.assertEqual(waiting(self.sim, rows, 0), dict(status="cash", net=0.))
        self.assertEqual(waiting(self.sim, rows[:2], 0)["status"], "confirmation_missing")


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.p = read_plan(DEFAULT)
        self.rows = [dict(id=str(i%3), group="test", signal="B1", variant="base", status="filled",
                          fold=str(2024+i//12), entry=f"{2024+i//12}-{1+i%12:02}-01", trend="牛",
                          environment="强", liquidity="放量", assumed=0, delayed=[], net=2., gross=3.,
                          drawdown=-4., benchmark=1., excess=1., giveback=0.) for i in range(36)]

    def test_sign_ties_and_both_tails(self):
        self.assertEqual(sign_test([1, 1, 1, 1, 0]), (4, 4, .125))
        self.assertEqual(sign_test([-1, -1, -1, 1])[2], .625)
        self.assertEqual(sign_test([0]), (0, 0, 1))

    def test_labels_and_missing_data_downgrade(self):
        self.assertEqual(verdict(self.rows[:29], self.p, 5, True)["label"], "证据不足")
        self.assertEqual(verdict(self.rows, self.p, 5, True)["label"], "已验证")
        self.assertEqual(verdict(self.rows, self.p, 5, False)["label"], "初步有效")
        self.rows[0]["assumed"] = 1
        self.assertEqual(verdict(self.rows, self.p, 5, True)["label"], "初步有效")
        for r in self.rows:
            r.update(net=-1., excess=-2.)
        self.assertEqual(verdict(self.rows, self.p, 5, True)["label"], "验证失败")

    def test_month_cluster_and_family(self):
        for r in self.rows:
            r["entry"] = "2024-02-01"
        out = summarize(self.rows, {"test": True, "other": False}, VARIANTS, self.p)
        self.assertEqual(out["family"], 10)
        self.assertEqual(next(r for r in out["primary"] if r["group"] == "test" and
                              r["signal"] == "B1")["months"], 1)

    def test_expanding_history_excludes_future(self):
        self.rows[-1]["net"] = 3000
        out = summarize(self.rows, {"test": True}, VARIANTS, self.p)
        self.assertEqual([r["train_n"] for r in out["rolling"][:3]], [0, 12, 24])
        self.assertEqual(out["rolling"][2]["train_net"], 2)

    def test_cash_and_missing_are_distinct(self):
        for r, status in zip(self.rows, ("cash", "buy_limit_up", "filled")):
            r["alternatives"] = {"wait_B2": dict(status=status, net=4 if status == "filled" else 0)}
        stats = paired(self.rows[:3], "wait_B2")
        self.assertEqual((stats["cash"], stats["n"], stats["delta"]), (1, 2, 0))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.m = demo_inputs(self.root)
        self.lock = self.root / "frozen.json"
        self.out = self.root / "run"
        self.plan = self.root / "plan.json"

    def test_plan_and_flags_validation(self):
        for key, value in (("horizon", True), ("min_trades", 1), ("alpha", .2), ("fee_bps", -.1),
                           ("test_start", "2027-01-01"), ("unknown", 1)):
            self.plan.write_bytes(encoded(dict(read_plan(DEFAULT), **{key: value})))
            with self.assertRaises(ValueError):
                read_plan(self.plan)
        flags = self.root / "flags.csv"
        flags.write_bytes(b"date,halt,limit_up,limit_down\n2025-01-01,0,1,1\n")
        with self.assertRaises(ValueError):
            read_flags(flags)

    def test_frozen_input_and_protocol(self):
        freeze(self.m, DEFAULT, self.lock)
        with self.assertRaises(FileExistsError):
            freeze(self.m, DEFAULT, self.lock)
        self.plan.write_bytes(encoded(dict(read_plan(DEFAULT), horizon=7)))
        with self.assertRaisesRegex(ValueError, "冻结"):
            run(self.m, self.plan, self.lock, self.out)
        with (self.root / "SIM0.csv").open("ab") as f:
            f.write(b"\n")
        with self.assertRaisesRegex(ValueError, "冻结"):
            run(self.m, DEFAULT, self.lock, self.out)
        self.assertFalse(self.out.exists())

    def test_freeze_includes_execution_flags(self):
        flags = self.root / "flags.csv"
        flags.write_bytes(b"date,halt,limit_up,limit_down\n2025-01-01,0,1,0\n")
        entries = json.loads(self.m.read_bytes())
        entries[0]["sessions"] = "flags.csv"
        self.m.write_bytes(encoded(entries))
        freeze(self.m, DEFAULT, self.lock)
        flags.write_bytes(flags.read_bytes().replace(b",0,1,0", b",0,0,0"))
        with self.assertRaisesRegex(ValueError, "冻结"):
            run(self.m, DEFAULT, self.lock, self.out)

    def test_variant_replay_and_future_cut(self):
        lock, datasets = prepare(self.m)
        meta, bars, flags = datasets[0]
        variants = {k: VARIANTS[k] for k in ("base", "V20")}
        full, _ = replay(meta, bars, flags, lock["plan"], variants)
        cutoff = "2025-01-01"
        sub = {k: [r for r in v if r["date"] < cutoff] for k, v in bars.items()}
        past, _ = replay(meta, sub, flags, lock["plan"], variants)
        self.assertEqual(past, [r for r in full if r["date"] < cutoff])
        b2 = [r["variant"] for r in full if r["signal"] == "B2"]
        self.assertGreater(b2.count("base"), b2.count("V20"))
        self.assertGreater(b2.count("V20"), 0)

    def test_reproducible_report(self):
        freeze(self.m, DEFAULT, self.lock)
        stats = run(self.m, DEFAULT, self.lock, self.out)
        self.assertEqual(stats["lock"], sha((self.out / "lock.json").read_bytes()))
        self.assertEqual((self.out / "report.md").read_bytes(),
                         (HERE.parent / "references" / "study-example.md").read_bytes())
        events = [json.loads(line) for line in (self.out / "events.jsonl").read_bytes().splitlines()]
        self.assertTrue(any(x["status"] == "purged" for x in events))
        self.assertEqual({x["signal"] for x in events if x["variant"] == "base"},
                         {"B1", "SB1", "超级B1", "B2", "B3", "无触发"})
        self.assertTrue(any(r["method"] == "wait_B2" and r["cash"] for r in stats["comparisons"]))
        self.assertTrue(all(x["label"] == "证据不足" for x in stats["primary"]))
        self.assertTrue(all(x["date"] < x["entry"] < x["exit"] for x in events if x["status"] == "filled"))


if __name__ == "__main__":
    unittest.main()
