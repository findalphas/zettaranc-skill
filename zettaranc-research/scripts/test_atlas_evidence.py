"""离线核对图谱出处、日期截断与增量，不访问个人目录。"""
from collections import Counter
from pathlib import Path
import unittest

from atlas_evidence import compile_evidence
from lookup import data, entries, load
from note_ledger import PROFILE, enrich


def sample(**fields):
    row = enrich(dict(dict(date="20260322", published="20260324", title="量能备忘",
                           author="整理者", kind="web", source="https://example.org/notes",
                           lines=[[1, "前一段"], [4, "后一段"]], changes=[]), **fields))
    row["path"] = Path("private-directory") / ("a" * 24) / (row["key"] + ".md")
    return row


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes, cls.edges = compile_evidence()

    def test_every_entry_and_link(self):
        sessions = load("sessions.json")
        self.assertEqual(Counter(row["kind"] for row in self.nodes.values()),
                         dict(paragraph=5286, session=146, source=647))
        self.assertEqual(len(set(self.edges)), len(self.edges))
        for key, _, target in self.edges:
            self.assertIn(key, self.nodes)
            self.assertIn(target, self.nodes)
        for day, session in sessions.items():
            node = self.nodes[day]
            self.assertEqual(node["sources"], session["ids"])
            path = data.parent / node["link"]
            self.assertTrue(path.is_file())
            for anchor, text in entries(path):
                article = self.nodes[day + ":" + anchor]
                self.assertEqual(article["detail"], text)
                self.assertEqual(article["link"], node["link"] + "#" + anchor)

    def test_context_follows_actual_anchors(self):
        self.assertEqual(self.nodes["20250105:L1"]["next"], "20250105:L3")
        for key, row in self.nodes.items():
            if row["kind"] != "paragraph":
                continue
            for direction, back in (("prev", "next"), ("next", "prev")):
                if row[direction]:
                    other = self.nodes[row[direction]]
                    self.assertEqual(other[back], key)
                    self.assertEqual(other["session"], row["session"])

    def test_source_and_session_are_separate(self):
        refs = {(d, key) for d, rel, key in self.edges if rel != "所属日期页"}
        self.assertEqual(refs, {(d, s["key"]) for s in load("sources.json") for d in s["dates"]})
        self.assertIn(("20260415", "摘要依据", "W274"), self.edges)
        self.assertIn(("20260322", "同场参照", "S23"), self.edges)
        self.assertEqual(self.nodes["20260322"]["source"], PROFILE)
        self.assertIn("主页", self.nodes["20260322"]["detail"])
        self.assertEqual(self.nodes["W362"]["day"], "")
        self.assertIn("sina.cn", self.nodes["S23"]["link"])
        self.assertIn("bilibili.com", self.nodes["B01"]["link"])
        self.assertNotIn("20260415:W2", {d for d, _ in refs})

    def test_late_cross_reference_is_not_backdated(self):
        start, _ = compile_evidence("20260322")
        self.assertIn("20260322:L16", start)
        self.assertEqual(start["20260322"]["sources"], [])
        next_day, _ = compile_evidence("20260323")
        self.assertEqual(set(next_day["20260322"]["sources"]), {"S26", "W265"})
        self.assertNotIn("S23", next_day)
        self.assertNotIn("W550", next_day)
        strict, _ = compile_evidence("20260323", True)
        self.assertNotIn("20260322:L16", strict)
        self.assertIn("W265", strict)

    def test_summary_needs_latest_source(self):
        early, _ = compile_evidence("20260415", True)
        self.assertNotIn("20260415:W2", early)
        self.assertNotIn("W274", early)
        exact, _ = compile_evidence("20260416", True)
        self.assertEqual(exact["20260415:W2"]["cut"], "20260416")
        self.assertEqual(exact["20260415:W2"]["day"], "20260415")
        self.assertEqual(exact["W274"]["cut"], "20260416")

    def test_compilation_index_does_not_count_as_distinct_sources(self):
        self.assertEqual(sum(t == "W224" and rel == "汇编索引" for _, rel, t in self.edges), 50)
        self.assertNotIn("20250423", compile_evidence("20260210")[0])
        self.assertEqual(compile_evidence("20260211")[0]["20250423"]["sources"], ["W224"])

    def test_undated_and_uncertain_evidence(self):
        self.assertEqual(self.nodes["词3"]["link"], "data/terms.md#L3")
        self.assertIn("日期待核", self.nodes["20250906"]["origin"])
        bounded, _ = compile_evidence("20261231")
        self.assertNotIn("词3", bounded)
        self.assertNotIn("20250906", bounded)
        self.assertIn("W573", bounded)
        self.assertNotIn("词3", compile_evidence(strict=True)[0])

    def test_all_time_boundaries(self):
        self.assertEqual(compile_evidence("19000101"), ({}, []))
        for strict in (True, False):
            nodes, edges = compile_evidence("20260322", strict)
            for item in nodes.values():
                self.assertTrue(item["cut"] and max(item["day"], item["cut"]) <= "20260322")
                self.assertTrue(set(item.get("sources", ())).issubset(nodes))
            self.assertTrue(all(source in nodes and target in nodes for source, _, target in edges))

    def test_invalid_dates_fail_closed(self):
        for bad in ("", "2025011", "20260229", "2025-01-01", 20260322):
            with self.assertRaises(ValueError):
                compile_evidence(bad)

    def test_incremental_version_visibility_and_links(self):
        row = sample()
        key = row["key"]
        self.assertNotIn(key, compile_evidence("20260323", True, [row])[0])
        nodes, edges = compile_evidence("20260324", True, [row])
        para = nodes[key + ":W4"]
        self.assertEqual(para["prev"], key + ":W1")
        self.assertEqual(para["link"], "../local/updates/" + "a"*24 + "/" + key + ".md#W4")
        self.assertIn((para["id"], "所属日期页", key), edges)
        self.assertEqual(nodes[key]["source"], row["source"])
        self.assertNotIn(key, compile_evidence(extra=[dict(row, disabled=True)])[0])
        self.assertNotIn(key, compile_evidence()[0])

    def test_unpublished_and_confirmed_local_notes(self):
        unknown = sample(kind="local", published=None, source=PROFILE)
        confirmed = sample(kind="local", source=PROFILE)
        extra = [unknown, confirmed]
        all_nodes, _ = compile_evidence(extra=extra)
        self.assertIn("待核", all_nodes[unknown["key"]]["detail"])
        self.assertNotIn(unknown["key"], compile_evidence("20261215", extra=extra)[0])
        strict, _ = compile_evidence("20261215", True, extra)
        self.assertNotIn(unknown["key"], strict)
        self.assertIn(confirmed["key"] + ":L1", strict)

    def test_incremental_identity_checks(self):
        row = sample()
        with self.assertRaises(ValueError):
            compile_evidence(extra=[row, row])
        with self.assertRaises(ValueError):
            compile_evidence(extra=[dict(row, path=Path("other/private.md"))])


if __name__ == "__main__":
    unittest.main()
