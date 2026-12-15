"""离线验证本地版本、依赖和归档完整性。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lookup import data
from note_ledger import records
from note_versions import change, status
from test_updates import sample
from update import apply, plan
from views import select


class VersionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "local" / "updates"
        self.inbox = self.home / "candidate.note.json"

    def load_note(self, value):
        self.inbox.write_text(json.dumps(value, ensure_ascii=False), "utf8")
        return apply(plan(self.inbox, root=self.root), root=self.root)["batch"]

    def modify(self, action, batch, replacement=None, reason="回归测试", apply=True):
        return change(action, batch, reason, replacement=replacement, root=self.root, apply=apply)

    def snapshot(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_read_only_and_preview(self):
        self.assertEqual(status(self.root), {"batches": [], "events": []})
        with self.assertRaises(ValueError):
            self.modify("disable", "20260322")
        self.assertFalse(self.root.exists())
        batch = self.load_note(sample())
        before = self.snapshot()
        result = self.modify("disable", batch, apply=False)
        self.assertFalse(result["written"])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(len(records(self.root)), 1)

    def test_restore_preserves_original_and_chain(self):
        batch = self.load_note(sample())
        file = records(self.root)[0]["path"]
        before = file.read_bytes()
        mark = self.modify("disable", batch)
        self.assertEqual(records(self.root), [])
        self.assertEqual(records(self.root, include_disabled=True)[0]["path"], file)
        self.assertTrue(file.exists())
        undo = self.modify("restore", batch)
        self.assertEqual(file.read_bytes(), before)
        self.assertEqual(undo["previous"], mark["id"])
        self.assertEqual(len(status(self.root)["events"]), 2)
        self.assertTrue(status(self.root)["batches"][0]["active"])
        self.assertEqual(len(records(self.root)), 1)

    def test_correction(self):
        old = self.load_note(sample())
        new = self.load_note(sample(text="原文修订\n\n更新说明", published="20260825"))
        self.modify("correct", old, replacement=new)
        state = {b["batch"]: b for b in status(self.root)["batches"]}
        self.assertEqual(state[old]["replacement"], new)
        self.assertFalse(state[old]["active"])
        self.assertTrue(state[new]["active"])
        active = records(self.root)
        self.assertEqual([r["path"].parent.name for r in active], [new])
        self.assertNotIn(state[old]["versions"][0], str(select(extra=active)))
        with self.assertRaises(ValueError):
            self.modify("disable", new)
        self.modify("restore", old)
        self.modify("disable", new)
        self.assertEqual(records(self.root)[0]["path"].parent.name, old)

    def test_dependency_safety(self):
        parent = self.load_note(sample())
        ref = records(self.root)[0]["key"] + ".1"
        child = self.load_note(sample(text="依赖前项\n\n说明", changes=[
            dict(sample()["changes"][0], prior=ref, relation="修正")]))
        for action, replacement in (("disable", None), ("correct", child)):
            with self.assertRaisesRegex(ValueError, "依赖"):
                self.modify(action, parent, replacement)
        self.assertEqual(status(self.root)["events"], [])
        self.modify("disable", child)
        self.modify("disable", parent)
        with self.assertRaisesRegex(ValueError, "依赖"):
            self.modify("restore", child)
        self.assertEqual(records(self.root), [])
        self.modify("restore", parent)
        self.modify("restore", child)
        self.assertEqual(len(records(self.root)), 2)

    def test_reimport_keeps_disabled(self):
        batch = self.load_note(sample())
        self.modify("disable", batch)
        preview = plan(self.inbox, root=self.root)
        self.assertEqual(preview[0]["items"][0]["disabled_batch"], batch)
        self.assertFalse(apply(preview, root=self.root)["written"])
        self.assertEqual(records(self.root), [])

    def test_invalid_action_or_reason(self):
        batch = self.load_note(sample())
        for args in [("disable", "20260322"), ("correct", batch, batch),
                     ("correct", batch, "a" * 24), ("restore", batch),
                     ("disable", batch, batch), ("disable", batch, None, "   ")]:
            with self.assertRaises(ValueError):
                self.modify(*args)
        self.assertEqual(status(self.root)["events"], [])

    def test_reject_corrupt_log_and_disabled_source(self):
        batch = self.load_note(sample())
        file = records(self.root)[0]["path"]
        self.modify("disable", batch)
        journal = self.root / "_versions" / "history.json"
        saved = journal.read_bytes()
        journal.write_bytes(saved.replace(b"disable", b"restore"))
        with self.assertRaisesRegex(ValueError, "指纹"):
            records(self.root)
        journal.write_bytes(saved)
        file.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "正文"):
            status(self.root)

    def test_no_concurrent_writes_or_partial_save(self):
        batch = self.load_note(sample())
        lock = self.root.parent / ".import-lock"
        lock.mkdir()
        with self.assertRaises(ValueError):
            self.modify("disable", batch)
        self.assertTrue(lock.exists())
        lock.rmdir()
        self.modify("disable", batch)
        before = self.snapshot()
        with patch("pathlib.Path.replace", side_effect=OSError("模拟磁盘中断")):
            with self.assertRaises(OSError):
                self.modify("restore", batch)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(lock.exists())
        self.assertEqual(records(self.root), [])

    def test_cli_visibility(self):
        batch = self.load_note(sample())
        uid = records(self.root)[0]["key"]
        skill = self.home / "skill"
        shutil.copytree(data.parent, skill, ignore=shutil.ignore_patterns("__pycache__", "assets"))

        def run(script, *args, code=0):
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "scripts/" + script + ".py", *args],
                                  cwd=skill, capture_output=True, encoding="utf8")
            self.assertEqual(proc.returncode, code, proc.stderr)
            return proc.stdout

        args = ("disable", batch, "--reason", "样例")
        self.assertIn("未写入", run("note_versions", *args))
        self.assertIn(uid, run("lookup", "--at", uid + ":W3"))
        run("note_versions", *args, "--apply")
        run("lookup", "--at", uid + ":W3", code=2)
        self.assertNotIn(uid, run("views", "铜"))
        self.assertNotIn(uid, run("update", "--list"))
        self.assertNotIn(uid, run("note_history", "观察测试锚点", "--end", "20260824"))
        self.assertFalse(json.loads(run("note_versions", "list", "--json"))["batches"][0]["active"])
        run("note_versions", "restore", batch, "--reason", "复核", "--apply")
        self.assertIn(uid, run("lookup", "--at", uid + ":W3"))


if __name__ == "__main__":
    unittest.main()
