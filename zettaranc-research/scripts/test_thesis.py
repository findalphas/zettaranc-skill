"""决策档案覆盖、时点截断与战法对照。"""
from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import unittest

from lookup import data, load
import thesis


class ThesisTests(unittest.TestCase):
    def test_complete_base_and_valid_links(self):
        result = thesis.research()
        self.assertEqual(result["coverage"]["notes"], len(load("sessions.json")))
        self.assertEqual(result["coverage"]["paragraphs"], 5258)
        self.assertGreaterEqual(len(result["decisions"]), 55)
        self.assertEqual(len(result["changes"]), sum(len(t["events"]) for t in load("views.json").values()))
        refs = result["decisions"] + result["changes"]
        for t in result["tactics"]:
            self.assertTrue(t["scope"] and t["failure"] and t["condition"])
            refs.extend(t["evidence"])
        for row in refs:
            path, anchor = row["link"].split("#")
            self.assertIn('id="' + anchor + '"', (data.parent / path).read_text("utf8"), row["ref"])
            self.assertTrue(row["cut"])
            if row.get("claim"):
                self.assertTrue(row["trigger"] and row["counter"])

    def test_strict_excludes_unpublished_and_local(self):
        result = thesis.research("", "20261215", strict=True)
        self.assertEqual(result["coverage"]["notes"], 85)
        rows = result["decisions"] + result["changes"] + [s for t in result["tactics"] for s in t["evidence"]]
        for item in rows:
            self.assertNotIn("纪要转述", item["kind"])
            self.assertNotIn("日期待核", item["kind"])
        ids = {x["id"] for x in result["changes"]}
        for item in result["changes"]:
            self.assertTrue(not item["prior"] or item["prior"] in ids)

    def test_date_page_not_publication(self):
        early = thesis.research("商业化阶段", date(2026, 8, 19), True, 500)
        late = thesis.research("商业化阶段", "20260820", True, 500)
        self.assertFalse(any(x["day"] == "20260819" for x in early["mentions"]))
        self.assertIn("20260819:W2", [x["ref"] for x in late["mentions"]])
        self.assertNotIn("20260819:W4", json.dumps(thesis.research("", "2026-08-19")))

    def test_dates_before_materials(self):
        early = thesis.research("", "2024-01-01")
        self.assertEqual(early["coverage"]["notes"], 0)
        for key in ("decisions", "changes", "tactics", "mentions"):
            self.assertFalse(early[key])

    def test_distinct_stages_and_counterexamples(self):
        b = thesis.research("Ｂ ２")
        self.assertEqual({r["id"] for r in b["tactics"]}, {"B2-01", "B2-20", "B2-NECK", "B2-BREAK", "B2-TURN"})
        self.assertIn("分歧", {r["relation"] for r in b["changes"]})
        self.assertIn("B3-PIT", [r["id"] for r in thesis.research("B3", "20260413")["tactics"]])
        self.assertNotIn("B3-01", [r["id"] for r in thesis.research("B3", "20260415")["tactics"]])
        self.assertIn("B3-01", [r["id"] for r in thesis.research("B3", "20260416")["tactics"]])

    def test_registry_not_rewritten(self):
        active = {r["id"]: r for r in thesis.research()["tactics"]}
        for t in load("rule-registry.json")["rules"]:
            r = active[t["id"]]
            for key in ("profile", "condition", "failure"):
                self.assertEqual(t[key], r[key])
            self.assertTrue(set(t["refs"]) <= set(r["refs"]))
            if "parent" in t:
                self.assertTrue(set(active[t["parent"]]["refs"]) <= set(r["refs"]))
                self.assertEqual("实验规则", r["layer"])

    def test_earlier_disagreement_does_not_import_later_source(self):
        result = thesis.research("B2", "20260108")
        self.assertIn("W362", [v["ref"] for v in result["changes"]])
        self.assertNotIn("W365", json.dumps(result))
        self.assertNotIn("B2-20", [v["id"] for v in result["tactics"]])

    def test_silence_and_issuer_are_not_actions(self):
        before = thesis.research("老许", "20260321")
        self.assertIsNone(before["coverage"]["after"])
        after = thesis.research("老许", "20260821")
        self.assertGreater(after["coverage"]["after"], 0)
        self.assertEqual(after["mentions"][-1]["status"], "退出转述")
        self.assertNotIn("清仓", after["summary"])
        self.assertEqual(thesis.research("阿里", "20250302")["mentions"][-1]["status"], "淘汰后重提")
        self.assertEqual(thesis.research("恒恒", "20250323")["mentions"][-1]["status"], "暂停观察")
        self.assertEqual(thesis.research("观察", "20260322", limit=1)["mentions"][-1]["status"], "字面提及")

    def test_same_question_two_cutoffs(self):
        old = thesis.research("曼城", "20251207")
        new = thesis.research("曼城", "20251214")
        self.assertEqual(old["decisions"][-1]["ref"], "20251207:L11")
        self.assertEqual(new["decisions"][-1]["ref"], "20251214:L4")
        self.assertNotIn("20251214:L4", json.dumps(old))
        self.assertTrue(any(t["topic"] == "铜与防守" and "未点明" in t["counter"]
                            for t in thesis.research("铜")["decisions"]))

    def test_limit_no_impact_and_cached_data_not_mutated(self):
        s = thesis.research("B1", limit=1)
        self.assertEqual(len(s["mentions"]), 1)
        self.assertEqual(s["coverage"], thesis.research("B1", limit=100)["coverage"])
        s["tactics"][0]["refs"].clear()
        self.assertTrue(thesis.research("B1")["tactics"][0]["refs"])

    def test_cli_and_text(self):
        cmd = [sys.executable, "-B", "-X", "utf8", str(Path(thesis.__file__)), "铜", "--as-of", "20260322", "--json"]
        result = json.loads(subprocess.check_output(cmd))
        self.assertIn("20260322:L16", thesis.render(result))
        self.assertNotIn("[x](", thesis.render(thesis.research("[x](a)")))

    def test_bad_arguments(self):
        for kw in (dict(as_of="20250229"), dict(as_of="2025-1-1"), dict(as_of="2025-01-01T00:00:00"),
                   dict(as_of=""), dict(strict=True), dict(strict="no"), dict(term="换\n行"),
                   dict(limit=0), dict(limit=True), dict(limit=10001), dict(term=1)):
            with self.assertRaises(ValueError):
                thesis.research(**kw)


if __name__ == "__main__":
    unittest.main()
