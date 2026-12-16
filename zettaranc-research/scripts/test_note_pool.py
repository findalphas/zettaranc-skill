"""资料截断、字面沉默和回顾性调整的离线复核。"""
import json
import subprocess
import sys
import unittest
from datetime import date

from lookup import data, norm
import note_pool
import thesis


def query(name, day=None, strict=False):
    return next(x for x in note_pool.research(name, day, strict)["rows"] if x["name"] == name)


class NotePoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = note_pool.research()

    def test_all_reviewed_subjects_link_to_actual_source(self):
        subjects = {(item["subject"], item["ref"]) for item in thesis.research()["decisions"]
                    if item.get("subject")}
        covered = set()
        for row in self.full["rows"]:
            self.assertEqual(row["holding"], "未知")
            self.assertEqual(row["state"], row["events"][-1]["state"])
            self.assertTrue(row["mention"] and row["occurrences"])
            for e in row["events"]:
                covered.add((row["name"], e["ref"]))
                self.assertTrue(e["claim"] and e["counter"] and e["cut"])
                self.assertIn(norm(row["name"]), norm(e["excerpt"]))
                rel, anchor = e["link"].split("#")
                self.assertIn('id="'+anchor+'"', (data.parent/rel).read_text("utf8"))
        self.assertFalse(subjects-covered)
        self.assertGreaterEqual(self.full["reviewed"], 50)
        self.assertGreaterEqual(self.full["events"], 73)
        self.assertEqual(self.full["events"], sum(len(r["events"]) for r in self.full["rows"]))

    def test_retroactive_elimination_not_backdated(self):
        before = query("阿里", "20250301")
        self.assertNotIn("淘汰", json.dumps(before, ensure_ascii=False))
        after = query("阿里", "20250302")
        rejection, later = after["events"][-2:]
        self.assertEqual([e["state"] for e in (rejection, later)], ["淘汰", "重提"])
        self.assertEqual(rejection["cut"], later["cut"])
        self.assertEqual(rejection["ref"], later["ref"])
        self.assertIn("日期未知", rejection["claim"])
        self.assertEqual(query("阿里")["state"], "重提")

    def test_pause_and_later_example_are_distinct(self):
        self.assertEqual(query("恒恒", date(2025, 3, 22))["state"], "组合讨论")
        paused = query("恒恒", "2025-03-23")
        self.assertEqual(paused["state"], "暂缓")
        self.assertNotIn("20250817", json.dumps(paused))
        later = query("恒恒", "20250817")
        self.assertEqual(later["state"], "阶段讨论")
        self.assertIn("不能证明恢复配置", later["counter"])

    def test_condition_is_not_execution(self):
        planned = query("曼城", "2025-12-07")
        self.assertEqual(planned["state"], "条件讨论")
        revised = query("曼城", "20251214")
        self.assertEqual(revised["state"], "暂缓")
        self.assertEqual(revised["holding"], "未知")
        self.assertEqual(query("阿免", "20250420")["state"], "明确关注")

    def test_last_mention_and_fate_are_independent(self):
        before = note_pool.research("老许", "20260321")
        self.assertEqual(before["rows"], [])
        at = query("老许", "20260322")
        later = query("老许", "20260820")
        self.assertEqual(at["after"], 0)
        self.assertNotIn("未再提及", at["mention"])
        self.assertGreater(later["after"], 0)
        self.assertEqual(later["state"], "退出转述")
        self.assertIn("未再提及", later["mention"])
        self.assertEqual(query("厚朴")["state"], "未知")
        self.assertEqual(query("晶科")["state"], "保留转述")
        self.assertEqual(query("厚朴")["ref"], query("晶科")["ref"])
        silent = note_pool.research("未再提及")
        self.assertIn("老许", [x["name"] for x in silent["rows"]])
        self.assertTrue(all(row["after"] for row in silent["rows"]))

    def test_strict_cut_uses_publication_date(self):
        early = note_pool.research("", "20260819", True)
        self.assertNotIn("20260819:W2", json.dumps(early))
        p = query("机器人", "20260820", True)
        self.assertEqual(p["ref"], "20260819:W2")
        self.assertEqual(p["cut"], "20260820")
        self.assertEqual(len(p["events"]), 1)
        self.assertTrue(all(row["kind"] == "编辑摘要" for row in early["rows"]))
        self.assertFalse(note_pool.research("老许", "20260820", True)["rows"])
        self.assertEqual(note_pool.research("", "20240101")["pages"], 0)

    def test_term_filter_is_applied_after_visibility(self):
        before = note_pool.research("重提", "20250301")
        self.assertNotIn("20250302:L24", json.dumps(before))
        after = note_pool.research("淘汰", "20250302")
        self.assertIn("阿里", [r["name"] for r in after["rows"]])
        self.assertIn("20250302:L24", note_pool.render(after))
        self.assertEqual(query("存储")["ref"], "20260308:L12")
        self.assertEqual(note_pool.research("ＯＰＥＮ　ＣＬＡＷ")["rows"][0]["name"], "OpenClaw")
        self.assertEqual(query("煤炭ETF")["state"], "回收意向")

    def test_text_only_match_does_not_create_a_new_fact(self):
        out = note_pool.research("换机潮")
        self.assertTrue(out["literal"])
        self.assertEqual(out["reviewed"], 0)
        self.assertEqual(out["events"], 0)
        self.assertEqual(out["rows"][0]["state"], "未知")
        self.assertEqual(note_pool.research("不存在的对象542360")["rows"], [])
        self.assertIn("#L17", note_pool.render(note_pool.research("老许")))

    def test_docs_match_published_snapshot(self):
        snapshot = note_pool.research("", "20260820")
        self.assertEqual((snapshot["pages"], snapshot["reviewed"], snapshot["events"]), (145, 50, 73))
        text = (data.parents[1]/"docs"/"note-pool.md").read_text("utf8")
        for x in snapshot["rows"]:
            expected = (f"|{x['name']}|{x['state']}|{x['cut']}|[{x['ref']}]"
                        f"(../zettaranc-research/{x['link']})|{x['after']}|")
            self.assertIn(expected, text)

    def test_inputs_and_cli(self):
        for args in ((None,), ("x"*81,), ("A\nB",), ("", None, True), ("", "20260230"), ("", "20260322", 1)):
            with self.assertRaises(ValueError):
                note_pool.research(*args)
        cmd = [sys.executable, "-B", "-X", "utf8", note_pool.__file__, "阿免",
               "--as-of", "2025-04-20", "--json"]
        output = json.loads(subprocess.check_output(cmd))
        self.assertEqual(output["rows"][0]["ref"], "20250420:L20")
        self.assertNotIn("20251123", json.dumps(output))


if __name__ == "__main__":
    unittest.main()
