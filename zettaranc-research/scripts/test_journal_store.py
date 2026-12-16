"""仅在临时本机项目测试日志链、锁、路径与备份。"""
from contextlib import redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import journal_store as store
from quality import digest, encoded

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import local_backup


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.root = self.home / "临时 项目"
        self.root.mkdir()
        self.uid = "CASE-7"
        self.path = self.root / "local/journal" / (self.uid + ".json")

    def write(self, previous="", kind="decision", **fields):
        return store.append(self.root, self.uid, previous, kind, fields)

    def seed(self):
        first = self.write(判断="等待确认")[0]
        return self.write(first["sha256"], "review", 结果="失效")

    def test_empty_reads_no_side_effects(self):
        self.assertEqual(store.ids(self.root), [])
        self.assertEqual(store.read(self.root, self.uid), [])
        self.assertFalse(list(self.root.iterdir()))

    def test_identifier_and_paths(self):
        for uid in ("", "7ONE", "Ab", "A_", "A.1", "A" * 41, "日志", "A\n", "A ", None,
                    "../A", "A/B", "A\\B", "A:Z", "CON", "AUX", "PRN", "NUL", "LPT1", "COM9"):
            with self.subTest(uid=uid), self.assertRaises(ValueError):
                store.append(self.root, uid, "", "decision", {})
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(store.check_id("A" * 40), "A" * 40)

    def test_chain_identity_and_copy(self):
        data = {"环境": "收缩", "证据": ["对照记录"]}
        original = deepcopy(data)
        first = store.append(self.root, self.uid, "", "decision", data)[0]
        data["证据"].clear()
        self.assertEqual(first["payload"], original)
        second = self.write(first["sha256"], "review", 结果="未触发")
        full = self.write(second[-1]["sha256"], "proposal", 提案="仅供试验")
        self.assertEqual(full[0], first)
        self.assertEqual(full[:-1], second)
        self.assertEqual(store.read(self.root, self.uid), full)
        self.assertEqual(store.validate(self.uid, full), full)
        for i, row in enumerate(full):
            self.assertEqual(row["seq"], i + 1)
            self.assertEqual(row["previous"], full[i-1]["sha256"] if i else "")
            self.assertEqual(row["sha256"], digest({k: v for k, v in row.items() if k != "sha256"}))
            self.assertEqual(datetime.fromisoformat(row["recorded"]).tzinfo, timezone.utc)
        store.append(self.root, "B1", "", "decision", {})
        self.assertEqual(store.ids(self.root), ["B1", self.uid])

    def test_invalid_first_or_repeated_decision(self):
        for kind in ("review", "proposal", "delete", "update"):
            with self.assertRaises(ValueError):
                self.write("", kind)
        self.assertFalse(self.path.exists())
        head = self.write()[0]["sha256"]
        for kind in ("decision", "revise", "activate"):
            with self.assertRaises(ValueError):
                self.write(head, kind)
        self.assertEqual(len(store.read(self.root, self.uid)), 1)

    def test_stale_or_swapped_head(self):
        events = self.seed()
        before = self.path.read_bytes()
        for prior in ("", events[0]["sha256"], events[1]["sha256"].upper(), None):
            with self.assertRaises(ValueError):
                self.write(prior, "review")
        with self.assertRaises(ValueError):
            store.append(self.root, "ELSE", events[-1]["sha256"], "review", {})
        self.assertEqual(self.path.read_bytes(), before)

    def test_canonical_times(self):
        a = store.event(self.uid, 1, "decision", "2026-06-12T21:00:00+08:00", {}, "")
        b = store.event(self.uid, 2, "review", "2026-06-12T13:00:00.000001Z", {}, a["sha256"])
        self.assertEqual(store.validate(self.uid, [a, b]), [a, b])
        for stamp in ("2026-06-12T13:00:00Z", "2026-06-12T21:59:59+09:00"):
            late = store.event(self.uid, 2, "review", stamp, {}, a["sha256"])
            with self.assertRaises(ValueError):
                store.validate(self.uid, [a, late])
        for stamp in ("2026-06-13", "2026-06-13T18:00", "2026-02-29T21:00+08:00"):
            with self.assertRaises(ValueError):
                store.event(self.uid, 1, "decision", stamp, {}, "")

    def test_local_clock_reversal(self):
        first = self.write()[0]
        with patch.object(store, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime.fromisoformat(first["recorded"])
            with self.assertRaisesRegex(ValueError, "时刻"):
                self.write(first["sha256"], "review")
        self.assertEqual(store.read(self.root, self.uid), [first])

    def test_item_must_not_be_later_than_receipt(self):
        with patch.object(store, "datetime", wraps=datetime) as clock:
            prior = ""
            for day, (kind, field) in enumerate((("decision", "decided"), ("review", "reviewed"),
                                                  ("proposal", "proposed")), 1):
                clock.now.return_value = datetime(2026, 6, day, 13, tzinfo=timezone.utc)
                stamp = f"2026-06-0{day}T21:00:00"
                with self.assertRaisesRegex(ValueError, "晚于登记"):
                    self.write(prior, kind, **{field: stamp + ".000001+08:00"})
                self.assertEqual(len(store.read(self.root, self.uid)), day - 1)
                events = self.write(prior, kind, **{field: stamp + "+08:00"})
                prior = events[-1]["sha256"]

    def test_structural_integrity(self):
        events = self.seed()
        for change in ({"id": "OTHER"}, {"seq": True}, {"kind": "review"}, {"previous": "a" * 64},
                       {"recorded": events[-1]["recorded"]}, {"payload": {}}, {"sha256": "0" * 64},
                       {"extra": True}):
            modified = [dict(events[0], **change), events[1]]
            with self.assertRaises(ValueError):
                store.validate(self.uid, modified)
        for chain in ([], [None], [events[1]], list(reversed(events)), events + [events[1]]):
            with self.assertRaises(ValueError):
                store.validate(self.uid, chain)

    def test_tamper_truncation_and_noncanonical_json(self):
        events = self.seed()
        original = self.path.read_bytes()
        content = json.loads(original)
        for altered in (original[:-1], original + b" ", b"{", b"null", b"[]",
                        b'{"schema":1,' + original[1:], b"\xff",
                        encoded(dict(content, count=1)), encoded(dict(content, head=events[0]["sha256"])),
                        encoded(dict(content, events=events[:1])), b"0" * (store.MAX_BYTES + 1)):
            self.path.write_bytes(altered)
            with self.assertRaises(ValueError):
                store.read(self.root, self.uid)
            with self.assertRaises(ValueError):
                self.write(events[-1]["sha256"], "review")
            self.assertEqual(self.path.read_bytes(), altered)

    def test_malformed_payload(self):
        for data in (None, True, [], {1: 3}, {"x": float("nan")}, {"x": float("inf")},
                     {"x": (1, 2)}, {"x": object()}, {"x": "\ud800"}):
            with self.assertRaises(ValueError):
                store.append(self.root, self.uid, "", "decision", data)
        self.assertFalse(self.path.exists())

    def test_limits_on_payload_and_whole_file(self):
        sample = "x" * (store.MAX_PAYLOAD - len(encoded(dict(text=""))))
        with self.assertRaisesRegex(ValueError, "256 KiB"):
            self.write(text=sample + "字")
        head = self.write(text=sample)[-1]["sha256"]
        for _ in range(6):
            head = self.write(head, "review", text=sample)[-1]["sha256"]
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            self.write(head, "review", text=sample)
        self.assertEqual(self.path.read_bytes(), before)

    def test_count_limit(self):
        events = []
        for i in range(1, 101):
            at = f"2026-06-12T00:{i // 60:02d}:{i % 60:02d}Z"
            events.append(store.event(self.uid, i, "decision" if i == 1 else "review", at, {},
                                      events[-1]["sha256"] if events else ""))
        self.assertEqual(len(store.validate(self.uid, events)), 100)
        with self.assertRaisesRegex(ValueError, "100"):
            store.validate(self.uid, events + [events[-1]])

    def test_ignore_regular_desktop_files_only(self):
        self.write()
        for name in (".DS_Store", "Desktop.ini", "Thumbs.db"):
            (self.path.parent / name).write_bytes(b"metadata")
        self.assertEqual(store.ids(self.root), [self.uid])
        extra = self.path.parent / "unknown.tmp"
        extra.write_bytes(b"")
        with self.assertRaises(ValueError):
            store.ids(self.root)
        extra.unlink()
        shortcut = self.path.parent / "Thumbs.db"
        shortcut.unlink()
        os.link(self.path.parent / "Desktop.ini", shortcut)
        with self.assertRaises(ValueError):
            store.ids(self.root)

    def test_regular_directory_and_filename(self):
        self.path.parent.mkdir(parents=True)
        self.path.mkdir()
        with self.assertRaises(ValueError):
            self.write()
        self.path.rmdir()
        (self.path.parent / "unrecognized.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            store.ids(self.root)

    def test_refuse_linked_directory(self):
        target = self.home / "外部"
        target.mkdir()
        local = self.root / "local"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(target), str(local))
        else:
            local.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            store.ids(self.root)
        with self.assertRaises(ValueError):
            self.write()
        self.assertFalse(list(target.iterdir()))

    def test_refuse_hardlinks(self):
        events = self.seed()
        prior = self.path.read_bytes()
        alias = self.home / "copy"
        os.link(self.path, alias)
        with self.assertRaises(ValueError):
            store.read(self.root, self.uid)
        with self.assertRaises(ValueError):
            self.write(events[-1]["sha256"], "review")
        self.assertEqual(alias.read_bytes(), prior)
        alias.unlink()
        os.link(self.root / "private/journal/append.lock", alias)
        with self.assertRaises(ValueError):
            self.write(events[-1]["sha256"], "review")
        self.assertEqual(self.path.read_bytes(), prior)

    def test_real_process_lock(self):
        script = """import journal_store as store, sys
try:
    store.append(sys.argv[1], 'CASE-7', '', 'decision', {})
except ValueError as error:
    sys.exit(0 if '另一进程' in str(error) else 2)
sys.exit(1)
"""
        with store._guard(self.root):
            proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script, str(self.root)],
                                  cwd=Path(__file__).resolve().parent, timeout=20)
            self.assertEqual(proc.returncode, 0)
        self.assertFalse(self.path.exists())
        self.assertEqual(len(self.write()), 1)

    def test_interruption_keeps_original_and_unlocks(self):
        e = self.seed()
        original = self.path.read_bytes()
        for name in ("fsync", "replace"):
            with patch.object(store.os, name, side_effect=OSError("模拟中断")), self.assertRaises(OSError):
                self.write(e[-1]["sha256"], "review")
            self.assertEqual(self.path.read_bytes(), original)
            self.assertEqual([x.name for x in (self.root / "private/journal").iterdir()], ["append.lock"])
        self.assertEqual(len(self.write(e[-1]["sha256"], "review")), 3)

    def test_backup_and_restore(self):
        e = self.seed()
        backup = local_backup.backup(root=self.root)
        self.assertEqual(set(local_backup._checked(backup)), {"journal", "journal/CASE-7.json"})
        restored = self.home / "恢复"
        restored.mkdir()
        with redirect_stdout(StringIO()):
            local_backup.recover(backup, root=self.root, dest=restored / "local", apply=True)
        self.assertEqual(store.read(restored, self.uid), e)
        self.assertEqual(len(store.append(restored, self.uid, e[-1]["sha256"], "proposal", {})), 3)
        self.assertEqual(store.read(self.root, self.uid), e)


if __name__ == "__main__":
    unittest.main()
