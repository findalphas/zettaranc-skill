"""离线检查截断、行情缺项、序列状态和研究评分。"""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import unittest

import casebook
from engine import load_bars
from scan import inspect_series, score


SOURCE = Path(casebook.__file__).resolve().parents[1] / "data" / "synthetic.csv"


def parts(row):
    return {part["key"]: part for part in score(row)["parts"]}


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.meta = dict(symbol="SIM.US", region="US", basis="raw", kind="EQUITY")
        self.bars = {k: load_bars(SOURCE, date.max) for k in ("stock", "market")}

    def scan(self, day="2026-06-09"):
        return inspect_series(self.meta, self.bars, day)

    def test_cut_and_state(self):
        snapshot = deepcopy(self.bars)
        actual = self.scan()
        self.assertEqual(self.bars["stock"][111]["active"], actual["signal"])
        for part in self.bars:
            self.assertEqual(self.bars[part][112:], snapshot[part][112:])
        snapshot["stock"][112]["c"] += 100
        self.assertEqual(inspect_series(self.meta, snapshot, "2026-06-09"), actual)
        self.assertEqual(casebook.distance(actual, casebook.state(self.bars["stock"][111]))[0], 0)
        json.dumps(actual, allow_nan=False)

    def test_today_vs_carried_and_terminated(self):
        b1 = self.scan("2026-06-08")
        self.assertTrue(b1["is_new"])
        self.assertEqual(b1["signal"]["step"], 1)
        self.assertEqual(self.scan()["signal"]["step"], 2)
        self.assertEqual(self.scan("2026-06-10")["signal"]["step"], 3)
        lost = self.scan("2026-06-11")
        self.assertTrue(lost["invalidated"])
        self.assertFalse(lost["expired"])
        self.assertIsNone(lost["signal"])
        self.bars["stock"][111]["v"] = 49
        carried = self.scan()
        self.assertFalse(carried["is_new"])
        self.assertEqual(carried["signal"], b1["signal"])
        self.assertEqual(parts(carried)["signal"]["points"], 10)

    def test_warmup_and_stale(self):
        with self.assertRaises(ValueError):
            self.scan(self.bars["stock"][89]["date"])
        self.bars["market"] = self.bars["market"][-60:]
        with self.assertRaises(ValueError):
            self.scan("2026-06-12")
        self.bars["market"] = deepcopy(self.bars["stock"][:-1])
        with self.assertRaises(ValueError):
            self.scan("2026-06-12")

    def test_gap_and_common_gap(self):
        del self.bars["stock"][109]
        with self.assertRaises(ValueError):
            self.scan()
        del self.bars["market"][109]
        with self.assertRaises(ValueError):
            self.scan()

    def test_sector_coverage(self):
        without = self.scan()
        self.assertIsNone(without["sector"])
        self.assertIsNone(parts(without)["sector"]["points"])
        self.bars["sector"] = deepcopy(self.bars["market"])
        self.bars["market"][111]["breadth"] = 62
        with_sector = self.scan()
        self.assertEqual(with_sector["sector"]["excess"], 0)
        self.assertEqual(score(with_sector)["coverage"] - score(without)["coverage"], 20)
        del self.bars["sector"][111]
        with self.assertRaises(ValueError):
            self.scan()

    def test_weights_and_unknowns(self):
        out = score(self.scan())
        self.assertEqual(len(out["parts"]), 8)
        self.assertEqual(sum(p["weight"] for p in out["parts"]), 100)
        self.assertEqual(out["coverage"], 70)
        self.assertEqual(sum(p["points"] or 0 for p in out["parts"]), out["value"])
        self.assertLessEqual(out["value"], out["coverage"])
        self.assertTrue(out["provisional"])
        self.assertTrue(all(p["evidence"] for p in out["parts"]))

    def test_history_requires_matched_evidence(self):
        row = self.scan()
        row["cases"] = dict(nearest=[dict(outcome=dict(window="完整", through=row["date"]))])
        self.assertIsNone(parts(row)["history"]["points"])
        row["study"] = dict(signal="B2", group="US/EQUITY/raw", n=50, label="已验证")
        self.assertEqual(parts(row)["history"]["points"], 10)
        row["study"]["label"] = "验证失败"
        self.assertEqual(parts(row)["history"]["points"], 0)
        row["study"]["label"] = "证据不足"
        self.assertIsNone(parts(row)["history"]["points"])
        row["study"].update(label="已验证", group="US/ETF/raw")
        self.assertIsNone(parts(row)["history"]["points"])
        row["study"].update(group="US/EQUITY/raw", signal="B1")
        self.assertIsNone(parts(row)["history"]["points"])

    def test_no_invented_reward(self):
        row = self.scan()
        row["cap"] = row["close"]
        self.assertIsNone(parts(row)["reward"]["points"])
        row["cap"] = row["close"] + 2
        row["signal"]["line"] = row["close"]
        self.assertIsNone(parts(row)["reward"]["points"])
        lost = self.scan("2026-06-11")
        self.assertIsNone(parts(lost)["reward"]["points"])
        self.assertEqual(parts(lost)["counter"]["points"], 0)

    def test_shock_and_counter(self):
        self.bars["market"][111].update(o=9, h=9, l=9, c=9, breadth=70)
        row = self.scan()
        self.assertEqual(row["market"]["environment"], "防守")
        self.assertEqual(parts(row)["market"]["points"], 0)
        self.assertTrue(row["counter"])
        self.assertTrue(row["evidence"])
        self.assertIn("防守", row["plan"])


if __name__ == "__main__":
    unittest.main()
