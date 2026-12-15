"""离线核对词条编号、语境、证据跳转与检索优先级。"""
from collections import Counter
from hashlib import sha256
import unittest

import atlas_terms as terms
from lookup import load


class AtlasTermsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = terms.cards()
        cls.by_id = {r["id"]: r for r in cls.rows}

    def test_original_numbering_and_spellings(self):
        # 冻结前 290 个编号与主称呼的对应顺序。向后追加新词不改变旧链接。
        first = self.rows[:290]
        key = "\n".join(r["names"][0] for r in first).encode()
        self.assertEqual(sha256(key).hexdigest(),
                         "44c03649c352588b4e2fef01fea7e3f5ad8a28ba64b6d13906a3ba3785a26a4e")
        self.assertEqual(sum(len(r["names"]) for r in first), 491)
        original = load("aliases.json")
        self.assertEqual(len(original), len(self.by_id))
        for i, row in enumerate(original, 1):
            current = self.by_id[f"T{i:03d}"]
            for field in ("names", "group", "level", "meaning", "note"):
                self.assertEqual(row[field], current[field])

    def test_coordinate_categories(self):
        first = self.rows[:290]
        refs = [s for row in first for s in row["refs"]]
        self.assertEqual(len(refs), 324)
        self.assertEqual(sum(":L" in r for r in refs), 297)
        self.assertEqual(sum(r.startswith("词") for r in refs), 24)
        self.assertEqual(self.by_id["T005"]["refs"], ["词3", "20250124:L193", "20250316:L162"])
        self.assertEqual(Counter(s for row in first for s in row["external"]), {"S":39, "K":20, "W":2})
        self.assertEqual(self.by_id["T068"]["refs"], [])
        self.assertTrue(all(row["refs"] or row["external"] for row in self.rows))
        self.assertTrue(all(url.startswith("https://") for url in terms.EXTERNAL.values()))

    def test_legacy_abbreviation_points_to_actual_material(self):
        source = next(s for s in load("sources.json") if s["key"] == "W291")
        self.assertIn("五栋楼", source["title"])
        self.assertEqual(source["dates"], ["20260730"])
        self.assertEqual(source["date"], "20260802")
        for ident in ("T088", "T280", "T281"):
            self.assertIn("W291", self.by_id[ident]["refs"])

    def test_reject_missing_anchors(self):
        for ref in ("词8", "20260322:W33", "20260101:0", "20260415:2", "W7", "S00"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                terms._split_refs([ref], set())
        self.assertEqual(terms._split_refs(["20260415:W2", "K"], set()),
                         (["20260415:W2"], ["K"]))

    def test_market_and_ticker_lookup(self):
        for q in ("700", "0700", "00700", "700.hk", "HK:700", "hk00700", "０７００．ＨＫ"):
            self.assertEqual(terms.search(q), ["T010"], q)
        self.assertEqual(terms.search("5"), ["T217"])
        self.assertEqual(terms.search("981.HK"), ["T005"])
        self.assertEqual(terms.search("688981.SH"), ["T005"])
        self.assertEqual(terms.search("SZ:000063"), ["T211"])
        self.assertEqual(terms.search("NVDA.US"), ["T046"])
        self.assertEqual(terms.search("US:LI"), ["T026"])
        for q in ("00700.SZ", "688981.HK", "HK:688981", "688981.SZ", "000063.SH", "US:AI", "KDJ.US"):
            self.assertFalse(terms.search(q), q)

    def test_example_codes_are_not_synonyms(self):
        self.assertEqual(terms.search("300059"), ["T196", "T242", "T017"])
        self.assertEqual(terms.search("PDD"), ["T041", "T241"])
        self.assertEqual(self.by_id["T198"]["codes"], ["600900", "000783"])
        self.assertEqual(self.by_id["T137"]["codes"], [])
        self.assertEqual(self.by_id["T186"]["codes"], [])
        self.assertEqual(self.by_id["T180"]["codes"], [])
        self.assertEqual(terms.search("451"), ["T180"])
        self.assertEqual(terms.search("20"), ["T144"])
        self.assertFalse(terms.search("68898"))

    def test_query_order_and_width(self):
        for query in ("Ｔ００５", "一皇", "ＺＸＧＪ", " zx gj ", "中芯国际", "688981"):
            self.assertEqual(terms.search(query)[0], "T005", query)
        self.assertEqual(terms.search("Ｂ２"), ["T139", "T179"])
        self.assertEqual(terms.search("MagicTime"), ["T117"])
        self.assertEqual(terms.search("制造与设计"), ["T004"])
        self.assertEqual(terms.search(" 　"), [])

    def test_disambiguate_without_merging(self):
        self.assertEqual(terms.search("东子"), ["T040", "T242"])
        self.assertEqual(terms.search("滴滴"), ["T148"])
        self.assertEqual(terms.search("迪迪")[0], "T022")
        self.assertEqual(terms.search("小微"), ["T045"])
        self.assertEqual(terms.search("小薇"), ["T068"])
        for word, hint in (("队长","市场"), ("百岁山","资金"), ("某铜","不能直接指认"),
                           ("小微","微博"), ("单针下二十","指标"), ("嘀嘀","出行")):
            self.assertIn(hint, self.by_id[terms.search(word)[0]]["warning"])
        self.assertIn("T068", self.by_id["T045"]["related"])
        self.assertIn("T148", self.by_id["T022"]["related"])

    def test_integrity_and_exact_lookup_of_all_spellings(self):
        for row in self.rows:
            ident = row["id"]
            self.assertEqual(terms.search(ident), [ident])
            for word in row["names"] + row["codes"]:
                self.assertIn(ident, terms.search(word), word)
            if row["level"] in "歧疑外":
                self.assertTrue(row["warning"], ident)
            for target in row["related"]:
                self.assertNotEqual(ident, target)
                self.assertIn(ident, self.by_id[target]["related"])

    def test_result_isolation(self):
        changed = terms.cards()
        for field in ("names", "codes", "refs", "external", "related"):
            changed[4][field].append("临时修改")
        self.assertEqual(terms.cards(), self.rows)
        self.assertFalse(terms.search("临时修改"))


if __name__ == "__main__":
    unittest.main()
