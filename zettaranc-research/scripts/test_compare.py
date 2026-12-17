"""同截面七视角的证据、边界、历史批次、独立复算与工作台契约。"""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from datetime import datetime
from fractions import Fraction
from io import StringIO
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import compare as c
from frozen import engine as old_engine
import journal_evidence
import quality


def keys(result):
    return {card["key"]: card for card in result["cards"]}


class CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = quality.parse(c.DEMO.read_bytes())
        cls.result = c.run(None, dict(demo=True))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def demo(self, **params):
        return c.run(self.root, dict(demo=True, **params))

    def save(self, data, stamp="2026-06-14T12:00:00+08:00"):
        with patch.object(quality, "datetime", wraps=datetime) as dt:
            dt.now.return_value = datetime.fromisoformat(stamp)
            token = quality.preview(self.root, data)["token"]
            return quality.save(self.root, data, token)["revision"]

    def personal(self, **params):
        args = dict(demo=False, q="CORE", benchmark="MARKET", sector="SECTOR", day=c.DAY, at=c.AT)
        return c.run(self.root, dict(args, **params))

    def test_one_context(self):
        r = self.result
        self.assertEqual(quality.digest(r["envelope"]), r["envelope_hash"])
        self.assertEqual(quality.digest(r["evidence"]), r["envelope"]["evidence_hash"])
        self.assertEqual(r["revision"], quality.digest(self.example))
        self.assertEqual(list(keys(r)), ["z", "growth", "cycle", "supply", "momentum", "reversion", "event"])
        self.assertEqual(r["counts"], dict(support=3, oppose=3, neutral=1, insufficient=0))
        self.assertFalse({"score", "rank", "trade", "winner"} & r.keys())
        for card in r["cards"]:
            self.assertEqual(card["envelope_hash"], r["envelope_hash"])
            self.assertEqual(card["family"], "proxy" if card["key"] == "z" else "external")
            for key in ("method", "suitable", "horizon", "facts", "counter", "invalidation", "refs"):
                self.assertTrue(card[key], key)
            self.assertLessEqual(set(card["refs"]), {e["sha256"] for e in r["evidence"]})

    def test_pairs(self):
        cards, pairs = keys(self.result), self.result["pairs"]
        self.assertEqual([(p["left"], p["right"]) for p in pairs], list(combinations(cards, 2)))
        self.assertEqual(len({p["check"] for p in pairs}), 21)
        self.assertEqual(len(self.result["conflicts"]), 9)
        for p in pairs:
            a, b = cards[p["left"]], cards[p["right"]]
            stances = {a["stance"], b["stance"]}
            expected = "unresolved" if "neutral" in stances else "conflict" if len(stances) > 1 else "agree"
            self.assertEqual(p["relation"], expected)
            self.assertEqual(p["shared"], len(set(a["refs"]) & set(b["refs"])))
            self.assertIn(a["horizon"], p["reason"])
            self.assertIn(b["horizon"], p["reason"])

    def test_missing_or_duplicate_method(self):
        cards = self.result["cards"]
        for batch in (cards[:-1], cards + cards[:1], cards[1:] + cards[-1:]):
            with self.assertRaises(ValueError):
                c.compare_methods.compare(batch, "fixed", self.result["evidence"])

    def test_incomplete_evidence(self):
        cards = self.result["cards"]
        for change in (dict(refs=["a"*64]), dict(refs=[]), dict(stance="buy"),
                       dict(counter=""), dict(invalidation=""), dict(summary="")):
            with self.assertRaises(ValueError):
                c.compare_methods.compare([dict(cards[0], **change)] + cards[1:], "fixed", self.result["evidence"])

    def test_proxy_anchors(self):
        self.assertTrue(self.result["reading"])
        for entry in self.result["reading"]:
            path = c.DEMO.parent / "notes" / (entry["note"] + ".md")
            self.assertIn(entry["anchor"], dict(c.lookup.entries(path)))
            self.assertLess(entry["note"], c.DAY.replace("-", ""))
        self.assertEqual(self.result["baseline"]["ids"][0], "ENV-01")

    def test_cutoffs(self):
        before = self.demo(at=c.DAY + "T16:00:00+08:00")
        strict = self.demo(strict=True)
        self.assertEqual(len(before["conflicts"]), 6)
        self.assertEqual(len(strict["conflicts"]), 8)
        self.assertEqual(keys(before)["event"]["stance"], "insufficient")
        self.assertFalse(any(e["kind"] == "event" for e in before["evidence"]))
        self.assertEqual(keys(strict)["supply"]["stance"], "support")
        self.assertEqual(keys(self.result)["supply"]["stance"], "oppose")
        self.assertFalse(strict["reading"])
        self.assertTrue(all(c.qe._instant(e["collected"]) <= c.qe._instant(c.AT) for e in strict["evidence"]))
        self.assertEqual(len({r["envelope_hash"] for r in (before, strict, self.result)}), 3)

    def test_pullback(self):
        r = self.demo(q="PULL")
        self.assertIn("B1", keys(r)["z"]["summary"])
        self.assertEqual(r["counts"]["insufficient"], 4)
        self.assertEqual(sum(p["relation"] == "missing" for p in r["pairs"]), 18)
        self.assertFalse(any(p["relation"] == "agree" for p in r["pairs"]))

    def test_products_isolated(self):
        for product, stance in (("HBM", "support"), ("NAND", "insufficient")):
            r = self.demo(product=product)
            self.assertEqual(keys(r)["supply"]["stance"], stance)
            self.assertEqual(r["performance"], self.result["performance"])
            self.assertTrue(all(e["product"] == product for e in r["evidence"] if e["kind"] == "supply"))
            for k, card in keys(r).items():
                if k != "supply":
                    self.assertEqual(card, dict(keys(self.result)[k], envelope_hash=r["envelope_hash"]))

    def test_history(self):
        p = self.result["performance"]
        self.assertEqual((p["start"], p["end"], p["n"]), ("2026-05-15", c.DAY, 20))
        self.assertAlmostEqual(p["net"], p["gross"] - .0025)
        self.assertAlmostEqual(p["excess"], p["net"] - p["benchmark"])
        self.assertAlmostEqual(p["excess"], .1072481887)
        r = self.demo(cost_bps=0)
        self.assertAlmostEqual(r["performance"]["excess"], p["excess"] + .0025)
        self.assertEqual(r["evidence_hash"], self.result["evidence_hash"])
        self.assertNotEqual(r["envelope_hash"], self.result["envelope_hash"])

    def test_budget_boundaries(self):
        for budget, over in ((524, True), (525, False), (526, False)):
            risk = c._risk(c._settings(dict(budget_bps=budget, stress_pct=5, cost_bps=25)))
            self.assertIs(risk["full_over"], over)
            self.assertEqual(risk["at_ceiling"], min(525, budget) / 10000)
            self.assertEqual(risk["ceiling"], min(1, budget / 525))
        risk = c._risk(c._settings(dict(budget_bps=200, stress_pct=15, cost_bps=500)))
        self.assertEqual(risk["ceiling"], .1)
        self.assertEqual(self.result["risk"]["ceiling"], 100 / 825)

    def test_parameters(self):
        for key, values in dict(cost_bps=[True, -1, 1.1, 1001], budget_bps=[False, 0, 10001, "1"],
                                stress_pct=[0, True, 101, float("nan"), float("inf"), "8"],
                                product=["other", None], weights=[{}]).items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.demo(**{key: value})

    def test_identity_and_time(self):
        for args in (dict(q="MARKET"), dict(q=""), dict(q="missing"), dict(benchmark="CORE"),
                     dict(benchmark=""), dict(benchmark="SECTOR"), dict(sector="PULL"), dict(sector=3),
                     dict(day="2026-02-29"), dict(at="2026-06-12T16:00:00"),
                     dict(at="2026-06-11T23:59:59+08:00"), dict(strict=1),
                     dict(revision="f"*64), dict(vintage=c.AT)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.demo(**args)

    def test_optional_sector(self):
        r = self.demo(sector="")
        self.assertIsNone(r["sector"])
        self.assertNotIn("SECTOR", {e["id"] for e in r["evidence"]})
        self.assertTrue(any("行业 ETF 未指定" in w for w in r["warnings"]))
        self.assertTrue(c.verify_report(self.root, r)["verified"])

    def test_unlisted_duplicate_and_cross_market(self):
        rows = [e for e in self.example["records"] if e["kind"] == "identity"]
        for issue in ("duplicate", "delisted", "other"):
            items = deepcopy(rows)
            stock = next(e for e in items if e["id"] == "CORE")
            if issue == "duplicate":
                items.append(dict(stock, id="OTHER"))
            elif issue == "delisted":
                stock["state"] = "delisted"
            else:
                stock.update(market="US", symbol="ZZ.US", currency="USD")
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                c._selection(dict(records=items), dict(demo=True, q="CORE"))

    def test_missing_quotes(self):
        data = [e for e in self.example["records"] if e["kind"] != "bar"]
        self.save(dict(schema=1, records=data))
        r = self.personal()
        self.assertTrue(r["performance"]["reason"])
        self.assertIsNone(r["performance"]["excess"])
        self.assertEqual(keys(r)["growth"]["stance"], "support")
        self.assertEqual(keys(r)["momentum"]["stance"], "insufficient")

    def test_replay_previous_import(self):
        with self.assertRaises(ValueError):
            self.personal()
        data = [e for e in self.example["records"] if e["id"] != "PULL"]
        first = self.save(dict(schema=1, records=data))
        original = self.personal()
        last = self.save(self.example, "2026-06-15T12:00:00+08:00")
        latest = self.personal()
        historical = self.personal(vintage="2026-06-14T23:00:00+08:00")
        self.assertEqual((historical["revision"], latest["revision"]), (first, last))
        self.assertEqual(original, self.personal(revision=first))
        self.assertEqual(original["evidence_hash"], latest["evidence_hash"])
        self.assertNotEqual(original["envelope_hash"], latest["envelope_hash"])
        self.assertTrue(c.verify_report(self.root, original)["verified"])
        with self.assertRaises(ValueError):
            self.personal(vintage=c.AT)

    def test_korean_midnight_journal(self):
        rows = [dict(e, market="KR", currency="KRW", symbol=f"{n+1:06}.KS")
                for n, e in enumerate(self.example["records"]) if e["kind"] == "identity"]
        self.save(dict(schema=1, records=rows))
        r = self.personal(at=c.DAY + "T00:30:00+09:00")
        item = dict(kind="report", report_text=quality.encoded(r).decode())
        end = "2026-06-15T12:00:00+08:00"
        frozen = journal_evidence.freeze(self.root, [item], end, False)
        self.assertEqual(frozen[0]["market"], "KR")
        self.assertEqual(journal_evidence.validate(frozen, end), frozen)
        with self.assertRaises(ValueError):
            journal_evidence.freeze(self.root, [item], c.AT, False)

    def test_tampering_after_rehash(self):
        for field in ("cards", "pairs", "evidence", "risk"):
            wrong = deepcopy(self.result)
            if field == "risk":
                wrong[field]["ceiling"] = .5
            else:
                wrong[field].pop()
            del wrong["markdown"], wrong["fingerprint"]
            wrong["fingerprint"] = quality.digest(wrong)
            with self.assertRaises(ValueError):
                c.verify_report(self.root, wrong)

    def test_actions(self):
        out = c.handle("compare.run", dict(demo=True), self.root)
        self.assertEqual(out.pop("json_text").encode(), quality.encoded(self.result))
        self.assertEqual(c.handle("compare.list", dict(demo=True), self.root)["revision"], out["revision"])
        raw = quality.encoded(out).decode()
        for demo, value in ((False, raw), (True, '{"x":1,"x":2}'), (True, "{")):
            with self.assertRaises(ValueError):
                c.handle("compare.verify", dict(demo=demo, report_text=value), self.root)
        self.assertTrue(c.handle("compare.verify", dict(demo=True, report_text=raw), self.root)["verified"])
        self.assertFalse(list(self.root.iterdir()))

    def test_cli(self):
        path = self.root / "export.json"
        args = ["--demo", "--q", "CORE", "--benchmark", "MARKET", "--sector", "SECTOR",
                "--product", "HBM", "--cost-bps", "12", "--budget-bps", "50", "--stress-pct", "7.5"]
        with redirect_stdout(StringIO()) as stream, redirect_stderr(StringIO()):
            c.main(args + ["--out", str(path)])
            data = quality.encoded(self.demo(product="HBM", cost_bps=12, budget_bps=50, stress_pct=7.5))
            self.assertEqual(path.read_bytes(), data)
            c.main(["--verify", str(path)])
            self.assertIn('"verified":true', stream.getvalue())
            for case in (args + ["--out", str(path)], ["--verify", str(path), "--demo"]):
                with self.assertRaises(SystemExit):
                    c.main(case)
            self.assertEqual(path.read_bytes(), data)

    def test_frozen_public_examples(self):
        for name, options in (("latest", {}), ("before", dict(at=c.DAY+"T16:00:00+08:00")),
                              ("pullback", dict(q="PULL")), ("strict", dict(strict=True))):
            # 历史演示的百分比采用原二进制公式，原件及其中的结果指纹逐字节核对。
            with patch.object(c.compare_technical, "engine", old_engine):
                original = self.demo(**options)
            del original["fingerprint"], original["markdown"]
            expected = deepcopy(original)
            original["version"] = original["baseline"]["version"] = original["envelope"]["version"] = "2.12.0"
            original["envelope_hash"] = quality.digest(original["envelope"])
            for card in original["cards"]:
                card["envelope_hash"] = original["envelope_hash"]
            original["fingerprint"] = quality.digest(original)
            path = c.DEMO.parents[2] / "examples/reports/compare" / (name + ".md")
            self.assertEqual(path.read_bytes(), c.render(original).encode())

            # 现行口径独立按十进制报价复核行业超额，其余字段和文字应保持一致。
            def return20(code):
                prices = [Fraction(str(row["adjusted"])) for row in expected["evidence"]
                          if row["kind"] == "bar" and row["id"] == code]
                return float((prices[-1] / prices[-21] - 1) * 100)

            excess = (return20("SECTOR") - return20("MARKET")) / 100
            self.assertNotEqual(keys(expected)["z"]["metrics"]["sector_excess"], excess)
            keys(expected)["z"]["metrics"]["sector_excess"] = excess
            expected["fingerprint"] = quality.digest(expected)
            current = self.demo(**options)
            self.assertEqual(current["fingerprint"], expected["fingerprint"])
            self.assertEqual(current["markdown"], c.render(expected))


if __name__ == "__main__":
    unittest.main()
