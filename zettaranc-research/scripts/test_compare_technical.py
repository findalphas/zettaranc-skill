"""独立模拟多市场收盘，核对量价基线、成本与均值偏离的时点边界。"""
from copy import deepcopy
from datetime import date, timedelta
import unittest
from unittest.mock import patch

import compare as comparison
from compare_technical import evaluate
import quality
import quality_engine as qe
import quotes
import trading_calendar


DAY = "2026-06-12"
AT = DAY + "T23:00:00+08:00"
NAMES = {"CN": ("900001.SH", "900002.SH", "900003.SH"),
         "US": ("A.US", "M.US", "S.US"), "HK": ("0771.HK", "0772.HK", "0773.HK"),
         "KR": ("000001.KS", "000002.KS", "000003.KS")}
B1 = [105, 110, 115, 120, 115, 110, 104, 103, 102, 101, 101.2]


def sample(market="CN", day=DAY, n=110):
    d, days, rows = date.fromisoformat(day), [], []
    while len(days) < n:
        if not trading_calendar.covered(market, d.year):
            raise AssertionError("测试日期不足")
        if quotes.available(market, d):
            days.insert(0, d)
        d -= quotes.DAY
    for k, symbol in enumerate(NAMES[market]):
        uid = ("stock", "market", "sector")[k]
        rows.append(dict(kind="identity", id=uid, date=str(days[0]), known=str(days[0])+"T00:00:00Z",
                         symbol=symbol, name=symbol, aliases=[], market=market, currency=quotes.MARKETS[market][1],
                         asset="stock" if not k else "etf", state="listed", source="虚构资料"))
        for i, d in enumerate(days):
            price = 100 + (.2, .05, .1)[k]*i
            if k == 0 and d == days[-1]:
                price += 5
            rows.append(dict(kind="bar", id=uid, date=str(d), known=quotes.available(market, d).isoformat(),
                             status="trading", open=price-.1, high=price+.1, low=price-.2, close=price,
                             adjusted=price, volume=100, source="现场模拟"))
    return rows


def quote(rows, i=-1, uid="stock"):
    return [r for r in rows if r["kind"] == "bar" and r["id"] == uid][i]


def point(rows, day=DAY, at=AT, strict=False):
    view = qe.snapshot(dict(schema=1, records=rows), day, at, strict)
    return view, *[qe.resolve(view, name) for name in ("stock", "market", "sector")]


def compare(rows, day=DAY, at=AT, cost=25, strict=False):
    return evaluate(*point(rows, day, at, strict), day, at, cost)


def pattern(extra=()):
    """放量上攻、缩量回落，最后一根给出企稳，再接任意量价。"""
    rows = sample()
    bars = [r for r in rows if r["kind"] == "bar" and r["id"] == "stock"]
    prices = [100]*(len(bars)-len(B1)-len(extra)) + B1 + list(extra)
    start = len(bars)-len(B1)-len(extra)
    for i, (r, c) in enumerate(zip(bars, prices)):
        op = prices[max(0, i-1)]
        v = 100 if i < start else 180 if i < start+4 else 40 if i < start+len(B1) else 120
        r.update(open=op, high=max(c, op)+.1, low=min(c, op)-.1, close=c, adjusted=c, volume=v)
    return rows


class TechnicalTests(unittest.TestCase):
    def test_common_net_relative_and_lookback(self):
        rows = sample()
        cards, r = compare(rows)
        self.assertEqual([c["key"] for c in cards], ["z", "momentum", "reversion"])
        self.assertEqual([c["stance"] for c in cards], ["neutral", "support", "oppose"])
        self.assertEqual((r["n"], r["start"], r["end"], r["drawdown"]), (20, quote(rows, -21)["date"], DAY, 0))
        self.assertAlmostEqual(r["gross"], quote(rows)["close"]/quote(rows, -21)["close"] - 1)
        self.assertAlmostEqual(r["net"], r["gross"]-.0025)
        self.assertAlmostEqual(r["excess"], r["net"]-r["benchmark"])
        self.assertEqual(cards[1]["metrics"]["excess20"], r["excess"])
        self.assertTrue(all(x["refs"] and x["invalidation"] and x["counter"] and x["facts"] for x in cards))
        self.assertTrue(all(len(c["refs"]) == len(set(c["refs"])) for c in cards))

    def test_common_drawdown_adjusted_and_cost(self):
        rows = sample()
        quote(rows, -10)["adjusted"] = 200
        _, p = compare(rows, cost=0)
        self.assertAlmostEqual(p["drawdown"], quote(rows, -9)["adjusted"]/200 - 1)
        self.assertEqual(p["gross"], p["net"])
        zero, _ = compare(sample(), cost=0)
        dear, _ = compare(sample(), cost=1000)
        self.assertEqual(dear[0], zero[0])
        self.assertAlmostEqual(dear[1]["metrics"]["excess5"], zero[1]["metrics"]["excess5"] - .1)
        self.assertEqual(dear[2]["stance"], "neutral")
        for invalid in (True, -1, 1001):
            with self.assertRaises(ValueError):
                compare(sample(), cost=invalid)

    def test_z_sequence_defense_and_failure(self):
        for extra, key in (([], "B1"), ([106], "B2"), ([106, 107], "B3")):
            with self.subTest(key=key):
                z = compare(pattern(extra))[0][0]
                self.assertEqual(z["stance"], "support")
                self.assertTrue(z["metrics"]["signal"].startswith(key))
                self.assertGreater(z["metrics"]["line"], 0)
        z = compare(pattern())[0][0]
        self.assertAlmostEqual(z["metrics"]["line"], 100.9)
        self.assertIn("洗盘", z["metrics"]["stage"])
        failed = compare(pattern([100]))[0][0]
        self.assertEqual(failed["stance"], "oppose")
        self.assertIn("失效", "".join(failed["facts"]))

    def test_z_data_alignment_does_not_mutate_snapshot(self):
        view, target, base, sector = point(pattern())
        copy = deepcopy(view)
        cards, _ = evaluate(view, target, base, None, DAY, AT, 25)
        self.assertEqual(view, copy)
        self.assertEqual(cards[0]["stance"], "neutral")
        self.assertIn("行业 ETF", "".join(cards[0]["counter"]))
        self.assertIn("B1", cards[0]["summary"])
        with self.assertRaises(ValueError):
            evaluate(view, target, base, base, DAY, AT, 25)
        with self.assertRaises(ValueError):
            evaluate(view, target, dict(base, market="US"), sector, DAY, AT, 25)

    def test_z_market_shock_blocks_support(self):
        rows = pattern()
        quote(rows, uid="market").update(open=99, high=100, low=98, close=99, adjusted=99)
        z = compare(rows)[0][0]
        self.assertEqual(z["stance"], "neutral")
        self.assertEqual(z["metrics"]["environment"], "防守")

    def test_z_split_starts_new_volume_series(self):
        rows = sample()
        ref = quote(rows, -20)
        rows.append(dict(kind="action", id="stock", action="split", value=2,
                         known=ref["known"], date=ref["date"], source="模拟拆并股"))
        cards, perf = compare(rows)
        self.assertEqual(perf["n"], 20)
        self.assertEqual(cards[0]["stance"], "insufficient")
        self.assertIn("拆并股", cards[0]["facts"][0])

    def test_z_missing_volume_not_fabricated(self):
        for k in ("volume", "open", "high", "low"):
            rows = sample()
            quote(rows, -3).pop(k)
            cards, perf = compare(rows)
            self.assertEqual(cards[0]["stance"], "insufficient")
            self.assertEqual(cards[1]["stance"], "support")
            self.assertEqual(perf["n"], 20)

    def test_91_and_21_close_boundaries(self):
        self.assertNotEqual(compare(sample(n=91))[0][0]["stance"], "insufficient")
        cards, perf = compare(sample(n=90))
        self.assertEqual(cards[0]["stance"], "insufficient")
        self.assertEqual(perf["n"], 20)
        self.assertEqual(compare(sample(n=21))[1]["n"], 20)
        cards, perf = compare(sample(n=20))
        self.assertTrue(all(c["stance"] == "insufficient" for c in cards))
        self.assertEqual(perf["n"], 19)
        self.assertIsNone(perf["gross"])

    def test_baseline_price_lines_use_adjusted_basis(self):
        rows = pattern()
        for r in rows:
            if r["kind"] == "bar" and r["id"] == "stock":
                for k in ("open", "high", "low", "close"):
                    r[k] *= 2
        cards, p = compare(rows)
        self.assertAlmostEqual(cards[0]["metrics"]["line"], 100.9)
        self.assertAlmostEqual(p["gross"], .012)

    def test_negative_momentum(self):
        rows = sample()
        quote(rows)["adjusted"] = 90
        cards, _ = compare(rows)
        self.assertEqual(cards[1]["stance"], "oppose")
        self.assertEqual(cards[2]["stance"], "neutral")

    def test_reversion_excludes_current_day_and_checks_shock(self):
        rows = sample()
        quote(rows, -2)["adjusted"] = 80
        quote(rows)["adjusted"] = 82
        rev = compare(rows)[0][2]
        prior = [quote(rows, -i)["adjusted"] for i in range(2, 22)]
        self.assertAlmostEqual(rev["metrics"]["mean"], sum(prior)/20)
        self.assertEqual(rev["stance"], "support")
        quote(rows, uid="market")["adjusted"] = 90
        self.assertEqual(compare(rows)[0][2]["stance"], "neutral")

    def test_zero_dispersion(self):
        rows = sample()
        for i in range(2, 22):
            quote(rows, -i)["adjusted"] = 90
        rev = compare(rows)[0][2]
        self.assertEqual(rev["stance"], "insufficient")
        self.assertIn("无波动", rev["facts"][0])

    def test_cutoff_for_market_hours_and_date(self):
        dates = {"CN": DAY, "KR": "2026-11-19", "US": "2026-11-27", "HK": "2026-12-24"}
        for market, day in dates.items():
            with self.subTest(market=market):
                rows = sample(market, day, n=31)
                ready = quotes.available(market, date.fromisoformat(day))
                self.assertEqual(compare(rows, day, ready.isoformat())[1]["n"], 20)
                cards, early = compare(rows, day, (ready-timedelta(microseconds=1)).isoformat())
                self.assertIn("未至", early["reason"])
                self.assertTrue(all(c["stance"] == "insufficient" for c in cards))
                self.assertIsNone(early["gross"])

    def test_stale_and_late_identity(self):
        rows = sample()
        stock = next(r for r in rows if r["id"] == "stock" and r["kind"] == "identity")
        stock["date"] = quote(rows, -5)["date"]
        self.assertEqual(compare(rows)[1]["n"], 4)
        stock["state"] = "delisted"
        self.assertEqual(compare(rows)[1]["n"], 0)

    def test_gaps_and_suspensions_are_not_zero(self):
        for kind in ("missing", "suspended", "invisible", "unadjusted"):
            rows = sample()
            bar = quote(rows, -8, "market")
            if kind == "invisible":
                rows.remove(bar)
            elif kind == "unadjusted":
                bar.update(adjusted=None, reason="缺复权")
            else:
                bar.update(status=kind, close=None, adjusted=None, open=None, low=None,
                           high=None, volume=0, reason="模拟停牌或缺报价")
            cards, perf = compare(rows)
            self.assertEqual(perf["n"], 6)
            self.assertTrue(all(c["stance"] == "insufficient" for c in cards))
            self.assertIsNone(perf["drawdown"])

    def test_calendar_conflict_and_missing_year(self):
        rows = sample()
        rows.append(dict(quote(rows), date="2026-06-07"))
        cards, perf = compare(rows)
        self.assertIn("休市", perf["reason"])
        self.assertIsNone(perf["gross"])
        self.assertEqual(cards[0]["stance"], "insufficient")
        _, holiday = compare(rows, day="2026-06-06")
        self.assertIn("休市", holiday["reason"])
        for row in rows:
            if row["kind"] == "identity":
                row.update(date="2024-12-01", known="2024-12-01T09:00:00Z")
        _, unknown = compare(rows, day="2024-12-02")
        self.assertIn("年表", unknown["reason"])

    def test_early_quote_and_extreme_factor_bounds(self):
        rows = sample()
        bar = quote(rows)
        original = bar["known"]
        bar["known"] = DAY + "T14:59:59+08:00"
        self.assertIn("早于当地收市", compare(rows)[1]["reason"])
        bar.update(known=original, adjusted=1e-98)
        self.assertIn("超出计算范围", compare(rows)[1]["reason"])

    def test_revisions_respect_both_cutoffs(self):
        rows = sample()
        for r in rows:
            r["collected"] = r["known"]
        revised = dict(quote(rows), known=DAY+"T22:00:00+08:00",
                       collected=DAY+"T23:20:00+08:00", adjusted=75)
        earlier = compare(rows)
        rows.append(revised)
        self.assertEqual(compare(rows, at=DAY+"T21:59:59+08:00"), earlier)
        self.assertEqual(compare(rows, strict=True), earlier)
        updated = compare(rows)
        self.assertLess(updated[1]["gross"], 0)
        self.assertEqual(compare(rows[::-1]), updated)

    def test_calendar_without_today_bar_never_falls_back(self):
        rows = sample()
        rows.remove(quote(rows))
        _, perf = compare(rows)
        self.assertIsNone(perf["start"])
        self.assertIsNone(perf["end"])
        self.assertEqual(perf["n"], 0)

    def test_date_filter_and_ambiguous_versions(self):
        rows = sample()
        yesterday = quote(rows, -2)["date"]
        previous = compare(rows, day=yesterday)
        quote(rows)["adjusted"] = 50
        self.assertEqual(compare(rows, day=yesterday), previous)
        view, *objs = point(rows)
        view["records"].append(next(r for r in view["records"] if r["kind"] == "bar"))
        with self.assertRaises(ValueError):
            evaluate(view, *objs, DAY, AT, 25)


class ForecastCalendarTests(unittest.TestCase):
    """交易所资料日要同时约束行情与预测，原有质量查询仍按北京时间。"""

    def dataset(self, market, revision, collected):
        rows = sample(market, n=21)
        for r in rows:
            if r["kind"] == "identity":
                r.update(date="2020-01-02", known="2020-01-02T12:00:00Z")
        base = dict(id="stock", source="虚构资料", currency=quotes.MARKETS[market][1], unit=1,
                    scope="consolidated", standard="US-GAAP" if market == "US" else "IFRS")
        for year, revenue, income in ((2024, 100, 10), (2025, 120, 15)):
            rows.append(dict(base, kind="statement", period="FY", date=f"{year}-12-31",
                             known=f"{year+1}-03-10T12:00:00Z", revenue=revenue, net_income=income,
                             cfo=20, capex=8, fcff=12, equity=90, ebitda=20, cash=12, debt=5,
                             minority=0, preferred=0, shares=50))
        estimate = dict(base, kind="estimate", date="2026-12-31", known="2026-04-01T12:00:00Z",
                        revenue=150, net_income=18, fcff=15)
        rows.extend([estimate, dict(estimate, known=revision, collected=collected, revenue=90, net_income=8)])
        for r in rows:
            r.setdefault("collected", r["known"])
        return dict(schema=1, records=rows)

    def report(self, data, at, strict=True):
        args = dict(demo=True, q="stock", benchmark="market", sector="sector", day=DAY, at=at, strict=strict)
        with patch.object(comparison, "select_version", return_value=(quality.digest(data), data, [], "")):
            report = comparison.run(None, args)
        self.assertEqual(report["performance"]["n"], 20)
        card = next(c for c in report["cards"] if c["key"] == "growth")
        forecasts = [e for e in report["evidence"] if e["kind"] == "estimate"]
        self.assertTrue(all(e["sha256"] in card["refs"] for e in forecasts))
        return card["stance"], len(forecasts)

    def test_us_after_close_revision_and_collection(self):
        known = DAY+"T16:45:00-04:00"
        collected = DAY+"T17:30:00-04:00"
        data = self.dataset("US", known, collected)
        self.assertEqual(self.report(data, DAY+"T16:44:59-04:00"), ("support", 1))
        self.assertEqual(self.report(data, known), ("support", 1))
        self.assertEqual(self.report(data, known, strict=False), ("oppose", 2))
        self.assertEqual(self.report(data, collected), ("oppose", 2))
        legacy = qe.snapshot(data, DAY, collected, strict=True)
        self.assertEqual([e["version"] for e in legacy["records"] if e["kind"] == "estimate"], [1])

    def test_kr_after_midnight_revision_is_next_local_day(self):
        known = "2026-06-13T00:10:00+09:00"
        data = self.dataset("KR", known, known)
        self.assertEqual(self.report(data, known), ("support", 1))
        legacy = qe.snapshot(data, DAY, known)
        self.assertEqual([e["version"] for e in legacy["records"] if e["kind"] == "estimate"], [2])

    def test_local_estimates_need_visible_market_identity(self):
        known = DAY+"T16:45:00-04:00"
        data = self.dataset("US", known, known)
        data["records"][0]["collected"] = DAY+"T18:00:00-04:00"
        snap = qe.snapshot(data, DAY, known, strict=True, local_estimates=True)
        self.assertFalse(any(e["kind"] == "estimate" for e in snap["history"]))


if __name__ == "__main__":
    unittest.main()
