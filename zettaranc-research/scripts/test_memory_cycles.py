"""存储专题的产品、时点、持仓及历史跨周期核验。只用虚构输入和随版数据。"""
from decimal import Decimal
import unittest
from unittest.mock import patch

import memory_research as m
import memory_cycles as review


DAY = "2026-12-16"
OLD = (m.TEMPLATE
       + "2019-10-31,2019-11-01,DDR4 8Gb,USD,20,24,30,40,60,95\n"
       + "2019-11-30,2019-12-01,DDR4 8Gb,USD,18,20,40,30,60,95\n")


def sample(q="DRAM", day=DAY, **kwargs):
    return m.report(m.ROOT, q, day, demo=True, **kwargs)


class MemoryTests(unittest.TestCase):
    def test_old_file_ambiguous_product(self):
        for q in ("HBM", "NAND"):
            with self.assertRaisesRegex(ValueError, "冲突"):
                m.report(m.ROOT, q, DAY, custom=OLD)

    def test_product_header(self):
        data = m.MONTHLY_TEMPLATE + "".join("DRAM," + s + "\n" for s in OLD.splitlines()[1:])
        result = m.custom_rows(data, DAY, False, "DRAM")
        self.assertEqual([v["product"] for v in result], ["DRAM", "DRAM"])
        for raw in (data.replace("DRAM,", "NAND,", 1), data.replace("DDR4", "HBM3e"),
                    data.replace("DRAM,", ","), data.replace("DDR4", "ＮＡＮＤ")):
            with self.assertRaises(ValueError):
                m.custom_rows(raw, DAY, False, "DRAM")

    def test_undeclared_old_template_is_not_confirmed(self):
        r = m.custom_rows(OLD.replace("DDR4 8Gb", "X"), DAY, False, "HBM")
        self.assertEqual(r[-1]["binding"], "旧模板手选")

    def test_stale_months_are_historical_only(self):
        with patch.object(m.feed, "merge", side_effect=lambda root, db, day, strict: (db, {}, [])):
            r = m.report(m.ROOT, "DRAM", DAY, custom=OLD)
            c = r["cycle"]
            self.assertTrue(c["stale"])
            self.assertEqual((c["phase"], c["historical_phase"]), ("供需未定", "降价去库"))
            self.assertIn("过期", c["note"])
            self.assertEqual(c["lead"][0]["windows"][0]["start"], "2019-11")
            with self.assertRaisesRegex(ValueError, "没有已发布"):
                m.report(m.ROOT, "DRAM", "2019-11-01", custom=OLD)

    def test_age_boundary(self):
        rows = m.custom_rows(OLD, DAY, False, "DRAM")
        for day, phase in (("2020-01-31", "降价去库"), ("2020-02-01", "供需未定")):
            self.assertEqual(m.cycle([], rows, day, "DRAM")["phase"], phase)

    def test_full_august_mapping(self):
        date = "2026-08-31"
        parts = sample("DRAM.US", date)["fund"][-1]["components"]
        self.assertEqual(len(parts), 13)
        values = {k: -20 for k in parts}
        all_rows = sample("DRAM.US", date, stress=values)["fund"][-1]
        self.assertAlmostEqual(all_rows["coverage"], 100)
        self.assertAlmostEqual(all_rows["contribution"], -20.008)
        self.assertAlmostEqual(all_rows["mapped"], 100.04)
        for k in ("2337.TW", "8299.TWO"):
            values.pop(k)
        fewer = sample("DRAM.US", date, stress=values)["fund"][-1]
        self.assertAlmostEqual(fewer["contribution"], -19.788)
        self.assertEqual(fewer["omitted"], ["2337.TW", "8299.TWO"])

    def test_unmatched_and_zero(self):
        r = sample("DRAM.US", stress={"2337.TW": -10, "MU.US": 0})
        last = r["fund"][-1]
        self.assertEqual(last["unmatched"], ["2337.TW"])
        self.assertEqual(last["contribution"], 0)
        self.assertTrue(any("2337.TW" in x for x in r["risks"]))
        self.assertIsNone(sample("DRAM.US", stress={"2337.TW": -10})["fund"][-1]["contribution"])

    def test_signed_net_and_absolute_coverage(self):
        data = dict(period="2026-12-06", components={"A":dict(combined=-10), "B":dict(combined=60)},
                    mapped=50, selected=50, count=2)
        x = review.holding(data, {"A": -20}, DAY, 1)
        self.assertTrue(x["stale"])
        self.assertEqual(x["contribution"], 2)
        self.assertAlmostEqual(x["coverage"], 100 / 7)
        self.assertEqual(x["affected"], -10)

    def test_record_no_history_backfill(self):
        r = m.record(m.ROOT, "DRAM.US", DAY, demo=True)
        self.assertEqual(r["fund"]["mapped"], 99.87)
        self.assertFalse(r["fund"]["eligible"])
        self.assertEqual(m.summary(m.ROOT, "DRAM.US", DAY, demo=True)["fingerprint"], r["fingerprint"])
        strict = m.record(m.ROOT, "DRAM.US", DAY, strict=True, demo=True)
        self.assertIsNone(strict["fund"])
        self.assertFalse(strict["sources"])
        self.assertFalse(strict["historical"])

    def test_history_frequency_separation(self):
        for product, counts, lags in (("DRAM", [14, 20, 24], [22, 21, 20, 19]),
                                      ("NAND", [13, 20, 24], []), ("HBM", [], [])):
            r = sample(product)
            self.assertEqual([x["observed"] for x in r["historical"]["groups"]], counts)
            self.assertEqual([len(x["windows"]) for x in r["cycle"]["lead"]], lags)
            for event in r["historical"]["episodes"]:
                self.assertEqual(event["product"], product)
            self.assertFalse(any("HBM" == product for _ in r["historical"]["annual"]))

    def test_historical_streak(self):
        hist = sample()["historical"]
        x = next(v for v in hist["spans"] if v["first"] == "2010Q3")
        def compound(values):
            factor = Decimal(1)
            for v in values:
                factor *= (Decimal(100) + v) / 100
            return float(100 * (factor - 1))
        self.assertEqual((x["last"], x["quarters"]), ("2012Q1", 7))
        self.assertAlmostEqual(x["price"], compound([-9,-28,-13,-1,-29,-19,-10]))
        self.assertAlmostEqual(x["bits"], compound([2,18,15,0,9,30,9]))
        self.assertAlmostEqual(x["effect"], -37.55601933)
        self.assertEqual(len(x["citations"]), 7)

    def test_breaks_on_missing_quarter_or_units(self):
        seq = [dict(period=d, price=-10, bits=b, cite=i) for i, (d,b) in enumerate(
            (("2007-12-31", 5), ("2008-06-30", 10), ("2008-09-30", None), ("2008-12-31", 1)))]
        self.assertEqual([x["quarters"] for x in review.streaks(seq)], [1,1,1])

    def test_annual_evidence(self):
        result = sample()
        annual = result["historical"]["annual"]
        self.assertEqual([r["year"] for r in annual], list(range(2011,2027)))
        x = next(r for r in annual if r["year"] == 2023)
        self.assertEqual((x["revenue"], x["inventory"], x["gross"]), (-51,8387,-1416))
        self.assertEqual(x["asp"], "降四成多（高段）")
        self.assertAlmostEqual(x["inventory_yoy"],100 * (8387 / 6663 - 1))
        for r in annual:
            for field in ("cite", "sec"):
                ref = result["sources"][r[field]-1]
                self.assertEqual(ref["period"],r["period"])
                self.assertEqual(len(ref["sha256"]), 64)
        nand = sample("NAND")["historical"]["annual"]
        self.assertEqual((nand[7]["scope"],nand[8]["scope"]),("Trade NAND","NAND"))
        self.assertEqual(nand[7]["revenue"],26)

    def test_release_boundaries(self):
        for day, last in (("2023-10-06",2022), ("2023-10-07",2023)):
            result = sample(day=day)
            self.assertEqual(result["historical"]["annual"][-1]["year"], last)
            self.assertTrue(all(s["published"] < day for s in result["sources"] if s["published"]))
        for day, n in (("2019-08-01",0), ("2019-08-02",1)):
            self.assertEqual(len(sample(day=day)["historical"]["episodes"]),n)

    def test_frozen_payloads_and_anchors(self):
        data = m.feed.unpack(m.ROOT/"zettaranc-research"/"data"/"memory-cycles.json")
        for section in ("micron","hynix","events"):
            rows = data[section]
            self.assertEqual([r["period"] for r in rows], sorted({r["period"] for r in rows}))
            for r in rows:
                source = r["ref"]
                self.assertLessEqual(r["period"], source["published"])
                self.assertLessEqual(source["published"],source["collected"][:10])
                if source.get("manual"):
                    fields = {k: r[k] for k in ("period","year","DRAM","NAND")}
                    self.assertEqual(m.feed.digest(m.feed.serial(fields)),source["sha256"])


if __name__ == "__main__":
    unittest.main()
