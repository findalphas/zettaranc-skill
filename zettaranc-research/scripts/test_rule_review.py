"""离线复核 B2 门槛、共同前态、配对退出、日期及交易缺口。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import rule_review as rr
import study


class RuleReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = rr.evaluate("20261030")
        with TemporaryDirectory() as temp:
            lock, datasets = study.prepare(study.demo_inputs(Path(temp)))
            cls.meta, cls.bars, _ = datasets[0]
            cls.plan = lock["plan"]

    def replay(self, bars=None, flags=None):
        rows = rr._replay(self.meta, bars or self.bars, flags or {}, self.plan, [20])
        return next(r for r in rows if r["date"] == "2025-01-24")

    def test_shared_cohort_and_cash(self):
        ten, twenty = self.sample["comparisons"]
        self.assertEqual((ten["n"], ten["changed"]), (13, 0))
        self.assertEqual((twenty["n"], twenty["changed"]), (13, 1))
        self.assertEqual(twenty["base"]["n"], 1)
        self.assertEqual(twenty["candidate"]["cash"], 13)
        self.assertIsNone(twenty["candidate"]["net"])
        self.assertAlmostEqual(twenty["delta"], -twenty["base"]["net"]/13)
        self.assertEqual(twenty["label"], "证据不足")
        self.assertEqual(twenty["excluded"], {"overlap": 2, "purged": 1})

    def test_confirmation_can_be_delayed_not_just_rejected(self):
        bars = deepcopy(self.bars)
        stock = {r["date"]:r for r in bars["stock"]}
        stock["2025-01-27"].update(v=55.)
        # 恰好增量 20%，第二天仍满足 B2 的其他条件。
        stock["2025-01-28"].update(v=66., c=11.6, h=11.62)
        event = self.replay(bars)
        left, right = event["base"], event["variants"]["20"]
        self.assertEqual((left["ratio"], right["ratio"]), (1.1, 1.2))
        self.assertEqual((left["entry"], right["entry"]), ("2025-01-28", "2025-01-29"))
        self.assertEqual(left["exit"], right["exit"])
        self.assertEqual(left["exit"], event["planned"])

    def test_invalidation_is_not_sale(self):
        bars = deepcopy(self.bars)
        row = next(r for r in bars["stock"] if r["date"] == "2025-01-28")
        row.update(l=10.5, c=10.6)
        trade = self.replay(bars)["base"]
        self.assertEqual((trade["next_stage"], trade["stage_day"]), ("invalidated", row["date"]))
        self.assertEqual(trade["exit"], trade["planned"])
        self.assertEqual(self.replay()["base"]["next_stage"], "advanced")

    def test_round_trip_costs(self):
        x = self.replay()["base"]
        expected = x["exit_price"] * .9995 * .9997 / (x["price"] * 1.0005 * 1.0003)
        self.assertAlmostEqual(x["net"], 100*(expected-1))
        self.assertLess(x["net"], x["gross"])

    def test_market_calendar_gap(self):
        bars = deepcopy(self.bars)
        bars["market"] = [r for r in bars["market"] if r["date"] != "2025-01-27"]
        self.assertEqual(self.replay(bars)["status"], "no_calendar")

    def test_no_false_cash_on_blocked_entry(self):
        event = self.replay(flags={"2025-01-28":"limit_up"})
        result = rr._compare([event], event["group"], 20, self.plan, 1)
        self.assertEqual(result["n"], 0)
        self.assertEqual(result["excluded"], {"buy_limit_up/buy_limit_up":1})
        self.assertIsNone(result["delta"])

    def test_market_timing_and_cutoff(self):
        early = rr.evaluate("20260624")
        self.assertTrue(all(m["last"]["stock"] <= "2026-06-24" for m in early["inputs"]))
        row = next(x for x in early["events"] if x["date"] == "2026-06-12")
        self.assertEqual(row["status"], "purged")
        self.assertNotIn("base", row)
        self.assertEqual(early["comparisons"][1]["base"]["n"], 0)
        with self.assertRaisesRegex(ValueError, "快照"):
            rr.evaluate("20261030", strict=True)

    def test_custom_manifest_counterexamples_and_strict_flags(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            manifest = study.demo_inputs(folder)
            normal = rr.evaluate("20261213", manifest=manifest, thresholds=[20])
            stats = normal["comparisons"][0]
            self.assertLess(stats["worst"]["delta"], 0)
            self.assertGreater(stats["best"]["delta"], 0)
            self.assertEqual(stats["label"], "证据不足")
            self.assertNotIn(temp, str(normal))
            with self.assertRaisesRegex(ValueError, "状态"):
                rr.evaluate("20261213", manifest=manifest, strict=True)
            flags = "date,halt,limit_up,limit_down\n"
            flags += "".join(r["date"]+",0,0,0\n" for r in self.bars["market"])
            (folder/"flags.csv").write_bytes(flags.encode())
            entries = json.loads(manifest.read_bytes())
            self.assertEqual(normal["manifest_sha256"], rr.sha(manifest.read_bytes()))
            # 清单若在测试期结束后才记录退市，应只改变审计指纹，不能带出未来事件。
            manifest.write_bytes(rr.encoded([dict(x, delisted="2026-12-12") for x in entries]))
            future = rr.evaluate("20261213", manifest=manifest, thresholds=[20])
            self.assertTrue(all(x["delisted"] is None for x in future["inputs"]))
            self.assertEqual(future["events"], normal["events"])
            self.assertNotEqual(future["fingerprint"], normal["fingerprint"])
            manifest.write_bytes(rr.encoded([dict(x, sessions="flags.csv") for x in entries]))
            strict = rr.evaluate("20261213", manifest=manifest, thresholds=[20], strict=True)
            self.assertEqual(strict["comparisons"][0]["base"]["assumed"], 0)
            self.assertEqual(stats["n"], strict["comparisons"][0]["n"])
            self.assertNotEqual(strict["fingerprint"], normal["fingerprint"])

    def test_identity_is_reproducible(self):
        duplicate = rr.evaluate("20261030")
        self.assertEqual(self.sample["fingerprint"], duplicate.pop("fingerprint"))
        self.assertEqual(self.sample["fingerprint"], rr.sha(rr.encoded(duplicate)))
        text = rr.render(self.sample)
        self.assertIn("证据不足", text)
        self.assertIn("2026-06-15", text)
        self.assertIn("反面案例", text)

    def test_manifest_checks_metadata_through_earlier_of_plan_and_request(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = study.demo_inputs(root)
            path = root/"SIM0.csv"
            initial = rr.evaluate("20260610", manifest=manifest)
            lines = path.read_text("utf8").splitlines()
            raw = [lines[0]+",basis"] + [row+(",split" if row.startswith("2026-06-11,") else ",raw")
                                        for row in lines[1:]]
            path.write_text("\n".join(raw), "utf8")
            updated = rr.evaluate("20260610", manifest=manifest)
            self.assertEqual(initial["events"], updated["events"])
            self.assertNotEqual(initial["fingerprint"], updated["fingerprint"])
            with self.assertRaisesRegex(ValueError, "口径"):
                rr.evaluate("20260611", manifest=manifest)
            with self.assertRaisesRegex(ValueError, "口径"):
                study.prepare(manifest)
            plan = root/"short.json"
            plan.write_bytes(rr.encoded(dict(self.plan, end="2026-06-10")))
            lock, _ = study.prepare(manifest, plan)
            self.assertGreater(lock["items"]["SIM0"]["last"], "2026-06-10")
            limited = rr.evaluate("20260611", manifest=manifest, plan=plan)
            self.assertEqual(initial["events"], limited["events"])

    def test_reject_invalid_inputs(self):
        for thresholds in ([], [20,20], [20.5], [True], [0], [-1], [1001]):
            with self.assertRaises(ValueError):
                rr.evaluate("20261030", thresholds)
        for day in ("2026-10-30", "20260229", "20231001"):
            with self.assertRaises(ValueError):
                rr.evaluate(day)


if __name__ == "__main__":
    unittest.main()
