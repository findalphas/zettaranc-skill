"""独立验收。对用户入口投喂可手算的小样本，不从引擎抽取期望值。"""
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE/"zettaranc-research"/"scripts"))

import cohort
import compare
import dossier
import execution
import monitor_windows
import paper
import paper_automation
import paper_store


# 美股样例。第一天为判断日，接着 20 个观察日和第 21 日开盘。
DAYS = (
    "2026-06-10 2026-06-11 2026-06-12 2026-06-15 2026-06-16 2026-06-17 2026-06-18 "
    "2026-06-22 2026-06-23 2026-06-24 2026-06-25 2026-06-26 2026-06-29 2026-06-30 "
    "2026-07-01 2026-07-02 2026-07-06 2026-07-07 2026-07-08 2026-07-09 2026-07-10 2026-07-13"
).split()
HEADER = "date,open,high,low,close,volume\n"
CANDLE = HEADER + "2026-06-10,100,105,98,104,10\n"
END = "2026-07-13T21:00:00+00:00"


def paths():
    # 刻意使第 20 日收盘大涨、第 21 日开盘反向跳空。基准两端也不同。
    for i, day in enumerate(DAYS):
        for code in ("SIM.US", "REF.US"):
            asset = code == "SIM.US"
            o = (95 if asset else 103) if i == 21 else 100
            c = (110 if asset else 102) if i == 20 else o
            yield dict(symbol=code, date=day, open=o, close=c, high=max(o, c)+1, low=min(o, c)-1,
                       volume=500, status="open")


def watch(records, at=END):
    plan = dict(id="audit", start=DAYS[0], split=DAYS[0], end=DAYS[0],
                universe=["SIM.US"], rules=["B1"], benchmarks={"US": "REF.US"},
                schedule={"US": [DAYS[0]]}, cost_bps=25)
    signal = dict(id="audit", kind="observation", symbol="SIM.US", date=DAYS[0],
                  triggered=True, rule="B1", known=DAYS[0]+"T21:00:00+00:00")
    events = [signal] + [dict(x, id="audit", kind="trackbar", known=x["date"]+"T20:30:00+00:00")
                         for x in records]
    result = monitor_windows.evaluate(plan, events, at[:10], at)
    return next(item for item in result if item["horizon"] == 20)


def study():
    plan = dict(horizon=20, max_delay=0, fee_bps=10, slippage_bps=0, sell_tax_bps=0, require_flags=True)
    bars = {k: [dict(date=x["date"], o=x["open"], c=x["close"]) for x in paths() if x["symbol"] == code]
            for k, code in (("stock", "SIM.US"), ("market", "REF.US"))}
    return execution.Simulator(bars, dict.fromkeys(DAYS, "open"), plan).trade(DAYS[0])


class Acceptance(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        for name in ("socket.getaddrinfo", "urllib.request.urlopen"):
            guard = patch(name, side_effect=AssertionError("独立验收不应联网"))
            guard.start()
            self.addCleanup(guard.stop)

    def test_20_sessions_are_not_interchangeable(self):
        held, tracked = study(), watch(paths())
        self.assertEqual(held["entry"], tracked["entry_day"])
        self.assertEqual((held["exit"], held["exit_price"]), (DAYS[21], 95))
        self.assertEqual((tracked["exit_day"], tracked["exit_price"]), (DAYS[20], 110))
        self.assertAlmostEqual(held["excess"], (95-103)*.999/1.001, places=7)
        self.assertAlmostEqual(tracked["excess"], .10-.02-.0025, places=7)
        self.assertLess(held["excess"], 0)
        self.assertGreater(tracked["excess"], 0)

    def test_20_trailing_is_close_to_close(self):
        out = compare.run(self.root, dict(demo=True, q="PULL", cost_bps=25))
        p = out["performance"]
        self.assertEqual((p["start"], p["end"]), ("2026-05-15", "2026-06-12"))
        self.assertAlmostEqual(p["excess"], 101.2/100 - 109.2514/107.7755 - .0025, places=8)
        no_fees = compare.run(self.root, dict(demo=True, q="PULL", cost_bps=0))
        self.assertAlmostEqual(no_fees["performance"]["excess"] - p["excess"], .0025)
        self.assertNotEqual(no_fees["envelope_hash"], out["envelope_hash"])

    def test_pending_missing_and_no_partial_return(self):
        self.assertEqual(watch(paths(), "2026-07-10T20:29:59+00:00")["status"], "pending")
        self.assertEqual(watch(paths(), "2026-07-10T20:30:00+00:00")["status"], "ok")
        incomplete = [r for r in paths() if (r["symbol"], r["date"]) != ("REF.US", DAYS[3])]
        self.assertEqual(watch(incomplete)["status"], "missing")
        self.assertIsNone(watch(incomplete)["excess"])
        before = compare.run(self.root, dict(demo=True, at="2026-06-12T11:00:00+08:00"))
        self.assertIsNone(before["performance"]["excess"])

    def test_missing_evidence_is_not_a_vote(self):
        old = compare.run(self.root, dict(demo=True, q="PULL"))
        reduced = compare.run(self.root, dict(demo=True, q="PULL", sector=""))
        self.assertEqual(old["performance"], reduced["performance"])
        self.assertEqual(old["counts"]["insufficient"], 4)
        self.assertFalse(old["conflicts"])
        self.assertEqual([next(c["stance"] for c in out["cards"] if c["key"] == "z")
                          for out in (old, reduced)], ["support", "neutral"])
        self.assertGreater(sum(p["relation"] == "missing" for p in reduced["pairs"]), 0)
        other = compare.run(self.root, dict(demo=True))
        self.assertTrue(other["conflicts"])
        self.assertTrue(other["counts"]["support"] and other["counts"]["oppose"])

    def test_nine_groups_and_no_future_membership(self):
        args = cohort.demo()
        a = cohort.run(**args, detail=True)
        b = cohort.run(**dict(args, pool=args["pool"]+[dict(args["pool"][0], known_on="2099-12-30")]),
                       detail=True)
        self.assertEqual(a["markets"], b["markets"])
        train, forward = [a["markets"]["US"][key] for key in ("train", "test")]
        self.assertLess(train["last"], forward["first"])
        self.assertEqual(forward["first"], args["test_start"])
        for row in train["archive"]:
            if row["after"]["end"]:
                self.assertLess(row["after"]["end"], forward["first"])
        self.assertTrue(forward["failures"])
        self.assertTrue(forward["rejections"])
        self.assertTrue(forward["missing"])
        self.assertEqual(set(forward["groups"]), set("ABCDEFGHI"))
        for metric in ("net_pct", "turnover", "drawdown_pct", "trades", "costs_pct", "cash_pct"):
            aggregate = sum(forward["contributions"][x+"-"+y][metric] for x, y in zip("DEFGHI", "CDEFGH"))
            self.assertAlmostEqual(aggregate, forward["groups"]["I"][metric]-forward["groups"]["C"][metric])

    def test_cohort_costs_and_timing_agree_with_study(self):
        panel = list(paths())
        # 调整校准段，仅留一个足够长的样本外窗口。
        panel += [dict(x, date="2026-06-09") for x in panel[:2]]
        pool = [dict(id="candidate", symbol="SIM.US", since=DAYS[0], known_on=DAYS[0],
                     benchmark="REF.US", leader=1)]
        request = dict(start="2026-06-09", test_start=DAYS[0], end=DAYS[-1], horizon=20, fee_bps=10,
                       slippage_bps=0, detail=True, require_flags=True)
        out = cohort.run(panel, pool, **request)["markets"]["US"]["test"]
        row = out["archive"][0]["after"]
        self.assertEqual(out["windows"], 1)
        self.assertAlmostEqual(row["endpoint_pct"], study()["net"])
        self.assertAlmostEqual(out["groups"]["A"]["net_pct"], study()["benchmark"])
        self.assertEqual(out["groups"]["B"]["trades"], 1)
        # 20 个子账户中仅一个实际动用。不可将交易收益直接当作账本收益。
        self.assertAlmostEqual(out["groups"]["B"]["net_pct"], row["endpoint_pct"]/20)
        first = next(x for x in panel if x["date"] == DAYS[1] and x["symbol"] == "SIM.US")
        first["status"] = "limit_up"
        blocked = cohort.run(panel, pool, **request)["markets"]["US"]["test"]["groups"]["B"]
        self.assertEqual(blocked["trades"], 0)
        self.assertEqual(blocked["blocked"], 1)
        self.assertAlmostEqual(blocked["cash_pct"], 100)

    def test_four_markets_one_second_boundary(self):
        for query, canonical, market, currency, moment in (
                ("600000.SH", "600000.SH", "CN", "CNY", "07:30"),
                ("腾讯", "0700.HK", "HK", "HKD", "08:40"),
                ("DRAM.US", "DRAM.US", "US", "USD", "20:30"),
                ("SK 海力士", "000660.KS", "KR", "KRW", "07:00")):
            with self.subTest(symbol=query):
                stamp = datetime.fromisoformat(DAYS[0]+"T"+moment+":00+00:00")
                data = dict(demo=False, q=query, stock_csv=CANDLE, day=DAYS[0])
                with self.assertRaises(ValueError):
                    dossier.run(self.root, dict(data, at=(stamp-timedelta(seconds=1)).isoformat()))
                result = dossier.run(self.root, dict(data, at=stamp.isoformat()))
                self.assertEqual((result["symbol"], result["market"], result["currency"]),
                                 (canonical, market, currency))
                self.assertEqual(result["price"], 104)
                self.assertFalse(result["gates"]["passed"])
                self.assertEqual(result["asset"], "etf" if query == "DRAM.US" else "stock")
        with self.assertRaises(ValueError):
            dossier.run(self.root, dict(demo=False, q="DRAM", stock_csv=CANDLE, day=DAYS[0]))

    def test_no_intraday_close_outside_calendar(self):
        with self.assertRaises(ValueError):
            dossier.run(self.root, dict(demo=False, q="SIM.US", day="2024-06-10",
                        at="2024-06-10T10:00:00-04:00", stock_csv=CANDLE.replace("2026", "2024")))

    def test_price_cutoff_and_no_hidden_network(self):
        a = dict(demo=False, q="SIM.US", day=DAYS[0], at="2026-06-10T21:00:00Z", stock_csv=CANDLE)
        current = dossier.run(self.root, a)
        future = dossier.run(self.root, dict(a, stock_csv=CANDLE+"2026-06-11,110,210,95,200,30\n"))
        self.assertEqual(current["revision"], future["revision"])
        self.assertEqual(current["gates"], future["gates"])
        for opts in (dict(strict=True), dict(mode="live"), dict(benchmark="0700.HK")):
            with self.assertRaises(ValueError):
                dossier.run(self.root, dict(a, **opts))

    def test_shape_environment_and_budget_are_separate(self):
        snapshot = dossier.run(self.root, dict(demo=True))
        self.assertEqual(len(snapshot["sections"]), 15)
        self.assertTrue(all(row["source"] and row["fact"] and row["counter"] for row in snapshot["sections"]))
        self.assertTrue(all(case["start"] > case["day"] and case["end"] < snapshot["day"]
                            for case in snapshot["cases"]))
        self.assertNotEqual(snapshot["gates"]["budget"], "预算内")
        capital = dict(demo=False, q="SIM.US", day=DAYS[0], stock_csv=CANDLE, shares=0, nav=100000,
                       risk_pct=0, cap_pct=0, used_risk=0, overlap=0, stop=100)
        empty = dossier.run(self.root, capital)
        self.assertEqual(empty["position"]["cap"], 0)
        self.assertNotEqual(empty["gates"]["budget"], "预算内")
        self.assertFalse(empty["gates"]["passed"])

    def test_industry_growth_does_not_imply_earnings(self):
        options = dict(demo=False, q="SIM.US", day=DAYS[0], stock_csv=CANDLE,
                       asp=-20, volume=25, inventory=-5, forecast=-2, eps=-1, pe=10)
        sales = dossier.run(self.root, options)
        self.assertAlmostEqual(sales["cycle"]["revenue_change"], 0)
        self.assertFalse(sales["valuation"]["scenarios"])
        self.assertIsNone(sales["valuation"]["value"])
        fund = dossier.run(self.root, dict(options, q="DRAM.US", forecast=2, eps=1))
        self.assertFalse(fund["valuation"]["scenarios"])
        self.assertIsNone(fund["valuation"]["value"])

    def test_preview_and_registration_do_not_cross_boundaries(self):
        data = dict(demo=False, q="SIM.US", day=DAYS[0], stock_csv=CANDLE)
        dossier.run(self.root, dict(demo=True))
        dossier.run(self.root, data)
        with self.assertRaises(ValueError):
            dossier.run(self.root, dict(demo=True, record=True))
        self.assertFalse(paper_automation.status(self.root)["enabled"])
        self.assertEqual(list(self.root.iterdir()), [])
        at = datetime.fromisoformat("2026-06-11T13:29:59+00:00")
        with patch.object(paper_store, "now", return_value=at):
            dossier.run(self.root, dict(data, record=True))
        at += timedelta(seconds=1)
        with patch.object(paper_store, "now", return_value=at):
            dossier.run(self.root, dict(data, q="LATE.US", record=True))
            now = paper.summary(self.root/"local/paper")
            earlier = paper.summary(self.root/"local/paper", at=(at-timedelta(seconds=1)).isoformat())
        self.assertEqual({r["symbol"]: r["mode"] for r in now["rows"]},
                         {"SIM.US": "前瞻", "LATE.US": "补录重演"})
        self.assertEqual(earlier["count"], 1)
        self.assertFalse(any(b["completed"] for b in now["books"]))
        self.assertEqual([str(p.relative_to(self.root).as_posix()) for p in self.root.rglob("*") if p.is_file()],
                         ["local/paper/paper.json"])

    def test_paper_and_study_when_one_share_has_no_dynamic_exit(self):
        data = {code: [dict(date=r["date"], o=r["open"], c=r["close"], flag=r["status"])
                       for r in paths() if r["symbol"] == code] for code in ("SIM.US", "REF.US")}
        plan = dict(symbol="SIM.US", benchmark="REF.US", date=DAYS[0], environment="偏强",
                    passed=True, close=100, stop=95, signal="B1")
        book = paper.update(self.root/"local/paper", [plan], data, capital=1000, horizon=20,
                            cost_bps=10, replay=True)
        row, = book["rows"]
        self.assertEqual((row["filled"], row["exit"]), (1, DAYS[21]))
        self.assertAlmostEqual(row["net_pct"], study()["net"], places=5)
        self.assertAlmostEqual(row["excess_pct"], study()["excess"], places=5)
        self.assertAlmostEqual(book["books"][0]["net_pct"], (95*.999-100*1.001)/10)

    def test_variants_require_their_own_prior_state(self):
        # 将前版的人工量价路径贴到连续美股交易日，保持最后五天日期不变。
        lines = (BASE/"zettaranc-research/data/synthetic.csv").read_text("utf-8-sig").splitlines()
        days, d = [], date(2026, 6, 12)
        closed = {"2026-05-25", "2026-04-03", "2026-02-16", "2026-01-19", "2026-01-01", "2025-12-25"}
        while len(days) < len(lines)-1:
            if d.weekday() < 5 and str(d) not in closed:
                days.append(str(d))
            d -= timedelta(days=1)
        csv = "\n".join([lines[0]] + [dt+r[10:] for dt, r in zip(reversed(days), lines[1:])])
        def calc(day):
            result = dossier.run(self.root, dict(demo=False, q="SIM.US", stock_csv=csv, day=day))
            self.assertFalse(result["gates"]["passed"])
            return {r["profile"]: r for r in result["variants"]}
        b1, b2, b3, invalid, end = [calc("2026-06-"+d) for d in ("08", "09", "10", "11", "12")]
        self.assertEqual(b1["base"]["line"], 10.60)
        self.assertIsNone(b1["dual30"]["line"])
        self.assertTrue(b2["base"]["name"].startswith("B2"))
        self.assertTrue(b3["volume"]["name"].startswith("B1"))
        self.assertEqual(b3["base"]["line"], 11.10)
        self.assertIsNone(invalid["base"]["line"])
        self.assertAlmostEqual(invalid["midpoint"]["line"], 10.905)
        self.assertIsNone(end["midpoint"]["line"])

    def test_aftershock_cannot_rewrite_b1(self):
        fixture = cohort.demo()
        def first():
            result = cohort.run(**fixture, detail=True)["markets"]["US"]["test"]
            return next(r for r in result["archive"] if r["b1"] and r["after"]["complete_window"])
        opening = first()
        last = next(r for r in fixture["prices"] if r["symbol"] == opening["symbol"]
                    and r["date"] == opening["after"]["end"])
        last.update(open=2, high=3, low=1, close=2)
        changed = first()
        self.assertNotEqual(opening["after"]["endpoint_pct"], changed["after"]["endpoint_pct"])
        self.assertEqual({k:v for k,v in opening.items() if k != "after"},
                         {k:v for k,v in changed.items() if k != "after"})


if __name__ == "__main__":
    unittest.main()
