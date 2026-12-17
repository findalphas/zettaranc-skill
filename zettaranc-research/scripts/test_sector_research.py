"""随版产业披露复算、时点及边界。测试不联网。"""
import json
from pathlib import Path
import tempfile
import unittest

import sector_research as s


ROOT = Path(__file__).resolve().parents[2]
DAY = "2026-12-17"


def get(**kw):
    return s.report(ROOT, DAY, **kw)


def stress(sector="compute", **kw):
    return s._scenario(sector, kw)


class DisclosureTests(unittest.TestCase):
    def test_coverage_and_counterevidence(self):
        data = s._catalog(ROOT)
        self.assertEqual(len(data["topics"]), 6)
        self.assertGreaterEqual(len(data["rows"]), 42)
        self.assertGreaterEqual(len({x for r in data["rows"] for x in r["codes"]}), 19)
        self.assertGreaterEqual(sum(len(r["table"]) for r in data["rows"]), 113)
        for key in s.DRIVERS:
            r = get(sector=key, strict=True)
            self.assertTrue(r["counterexamples"], key)
            self.assertEqual(len(r["facts"]), len(r["sources"]))
            self.assertTrue(any(x["period"] < "2025" for x in r["sources"]))
            self.assertTrue(any(x["period"] > "2026-06" for x in r["sources"]))
            for i, ref in enumerate(r["sources"], 1):
                self.assertIn(f"〔{i}〕", r["facts"][i-1])
                self.assertIn(ref["sha256"], r["markdown"])
                self.assertIn(ref["url"], r["markdown"])
                self.assertEqual(ref["hash_scope"], "人工核对字段摘要")

    def test_publication_vs_observation(self):
        before = s.record(ROOT, "NVDA.US", "2026-11-17")
        after = s.record(ROOT, "NVDA.US", "2026-12-09")
        self.assertIn("nvQ", [x["key"] for x in before["sources"]])
        self.assertNotIn("nvsec", [x["key"] for x in before["sources"]])
        self.assertIn("nvsec", [x["key"] for x in after["sources"]])
        self.assertIn("390 十亿美元", after["facts"][0])
        self.assertIn("预付资产 8 十亿美元", after["facts"][0])
        self.assertEqual(s.record(ROOT, "NVDA", "2026-12-16", strict=True)["sources"], [])
        self.assertTrue(s.record(ROOT, "NVDA", DAY, strict=True)["sources"])

    def test_strict_publication_boundary(self):
        row = dict(published="2025-01-15", collected="2025-01-15T00:30:00+08:00")
        self.assertTrue(s._visible(row, "2025-01-15", False))
        self.assertFalse(s._visible(row, "2025-01-15", True))
        self.assertTrue(s._visible(row, "2025-01-16", True))

    def test_aliases_and_scope(self):
        for name in ["2330.TW", "台积电", "TSM.US", "$TSM"]:
            self.assertEqual(s.record(ROOT, name, DAY)["symbol"], "TSM")
        self.assertEqual(get(q="4062.JP")["symbol"], "4062.T")
        self.assertEqual(get(q="GOOGL.US")["symbol"], "GOOG")
        self.assertIsNone(s.record(ROOT, "TSM.L", DAY))
        self.assertIsNone(s.record(ROOT, "MU.US", DAY))
        self.assertIsNone(s.record(ROOT, None, DAY))
        self.assertNotIn("cohrpre", [x["key"] for x in get(q="LITE")["sources"]])
        self.assertTrue({"litepre", "cohrpre"} <= {x["key"] for x in get(q="NVDA")["sources"]})

    def test_unavailable_and_stale(self):
        self.assertFalse(s.report(ROOT, "2019-01-01", q="光通信")["observations"])
        self.assertIn("过期", s.report(ROOT, "2030-01-01", q="AMD")["status"])
        self.assertIsNone(get(q="MSFT")["age"])
        self.assertIn("仅有事件", get(q="MSFT")["status"])

    def test_disclosed_financing_types(self):
        terms = {r["key"]: r for r in get(sector="optics")["observations"]}
        self.assertIn("6,621,166", terms["aaoi1"]["derived"])
        self.assertEqual("可转换优先股", terms["liteeq"]["kind"])
        self.assertEqual("普通股", terms["cohreq"]["kind"])
        self.assertEqual("采购承诺", terms["cohrpre"]["kind"])
        self.assertIn("550.00", next(o["derived"] for o in get(q="AXTI")["observations"]
                                     if o["key"] == "axcap"))

    def test_signs_and_rates(self):
        self.assertIn("-1.30 个百分点", get(q="TSM")["counterexamples"][0])
        m = s._metric("利润", "元", -3, 4)
        self.assertIsNone(m["growth"])
        self.assertEqual(m["delta"], 7)
        self.assertIsNone(s._metric("净收入", "元", 0, 10)["growth"])
        self.assertEqual(s._metric("销量", "台", 10, 0)["growth"], -100)

    def test_corruption(self):
        original = s._catalog(ROOT)
        original["rows"][0]["table"][0][3] += 1
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "zettaranc-research/data/sectors.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps(original), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                s._catalog(tmp)


class SimulationTests(unittest.TestCase):
    def test_baseline(self):
        for sector in s.DRIVERS:
            model = stress(sector, price=0, shares=0, premium=0)
            self.assertLessEqual(model["units"], model["demand"])
            self.assertLessEqual(model["units"], model["supply"])
        model = stress(capacity=0, servers=0, price=0, shares=0)
        self.assertEqual(model["revenue"], 100)
        self.assertEqual(model["relative"], 0)
        self.assertEqual(model["price_floor"], 0)

    def test_operating_and_dilution(self):
        r = stress()
        self.assertEqual(r["revenue"], 90)
        self.assertEqual(r["operating"], 10)
        self.assertAlmostEqual(r["relative"], (10/1.1/20-1)*100)
        self.assertAlmostEqual(r["price_floor"], 2)
        self.assertAlmostEqual(stress(price=2)["relative"], 0)
        self.assertAlmostEqual(stress(price=0, shares=0, premium=100)["relative"], -50)

    def test_driver_formulas(self):
        self.assertAlmostEqual(stress(chips1=4)["units"], -45)
        self.assertAlmostEqual(stress("optics", optical1=25)["units"], -40)
        self.assertAlmostEqual(stress("tools", accept1=40)["units"], -45)
        self.assertAlmostEqual(stress("package", size=60)["units"], -25)
        self.assertAlmostEqual(stress("foundry", util1=42.5)["units"], -50)
        self.assertAlmostEqual(stress("power", pue1=2.6)["units"], -50)

    def test_anchor_and_gate(self):
        result = get(q="NVDA.US", anchor="nvQ")
        self.assertEqual(result["simulation"]["inputs"]["gross"], 74.8)
        self.assertIn("借用", result["markdown"])
        with self.assertRaises(ValueError):
            s.report(ROOT, "2026-11-16", q="NVDA", anchor="nvQ")
        with self.assertRaises(ValueError):
            get(q="AMKR", anchor="nvQ")
        with self.assertRaises(ValueError):
            get(q="NVDA", anchor="nvQ", inputs={"gross": 51})

    def test_no_sale_or_loss(self):
        self.assertIsNone(stress(servers=-100)["price_floor"])
        self.assertIsNone(stress(gross=10)["relative"])
        self.assertIsNone(stress(price=-100)["relative"])
        self.assertEqual(stress(servers=-100)["operating"], -20)

    def test_invalid(self):
        for args in ({"gross": True}, {"price": float("nan")}, {"shares": -100}, {"chips0": 0},
                     {"chips1": 999}, {"price": "0"}, {"pue0": 2}, {"cost": float("inf")}):
            with self.assertRaises(ValueError):
                stress(**args)
        with self.assertRaises(ValueError):
            get(sector="power", q="AMKR")
        for args in ({"strict": "false"}, {"inputs": []}, {"sector": "hello"}, {"q": "not-a-symbol"}):
            with self.assertRaises(ValueError):
                get(**args)

    def test_dispatch_integrity(self):
        a = s.dispatch(ROOT, "sectors216.report", {"day": DAY, "demo": True})
        b = s.dispatch(ROOT, "sectors216", {"day": DAY, "demo": False})
        self.assertEqual(a, b)
        self.assertNotEqual(a["fingerprint"], get(inputs=dict(price=-30))["fingerprint"])
        self.assertEqual(a["fingerprint"], s.digest(s.serial({k: v for k, v in a.items()
                                                                if k not in ("fingerprint", "markdown")})))
        with self.assertRaises(ValueError):
            s.dispatch(ROOT, "sectors216.post", {})


if __name__ == "__main__":
    unittest.main()
