"""模拟小型外部资料库，覆盖迁移与灾后恢复。不读取机器上的真实配置。"""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import source_archive as vault
from tools.test_archive_integrity import seed, IMAGE, _sign_media


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "project"
        self.root.mkdir()
        self.legacy = self.root / "local"
        self.external = self.base / "zettaranc-archive"
        self.backups = self.base / "zettaranc-archive-backups"
        self.config = self.root / "private/archive.json"

    def api(self, action, **obj):
        obj.setdefault("demo", False)
        return vault.handle("vault." + action, obj, self.root)

    def test_unconfigured_does_not_write(self):
        self.assertEqual(self.api("status")["state"], "missing")
        self.assertEqual(list(self.base.iterdir()), [self.root])
        self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaises(ValueError):
            self.api("verify")

    def test_legacy_preview_preserves_other_files(self):
        seed(self.legacy)
        (self.legacy / "notes").write_bytes(b"private")
        self.assertEqual(self.api("status")["state"], "legacy")
        preview = vault.migrate(self.root)
        self.assertFalse(preview["applied"])
        self.assertFalse(self.external.exists() or self.backups.exists())
        state = vault.migrate(self.root, apply=True)
        self.assertEqual(state["files"], 5)
        self.assertTrue(state["created"])
        self.assertEqual(state["name"], state["latest"])
        self.assertEqual(state["digest"], preview["digest"])
        self.assertEqual(self.api("verify")["digest"], self.api("checkbackup")["digest"])
        self.assertEqual((self.legacy / "notes").read_bytes(), b"private")
        self.assertFalse((self.external / "notes").exists())
        self.assertFalse(vault.migrate(self.root, apply=True)["created"])

    def test_conflicting_versions_stop_before_backup(self):
        seed(self.legacy)
        seed(self.external, sealed=True)
        (self.legacy / "source-media" / IMAGE).write_bytes(b"replacement")
        _sign_media(self.legacy / "source-media")
        with self.assertRaises(ValueError):
            vault.migrate(self.root, apply=True)
        self.assertFalse(self.backups.exists())
        self.assertEqual(self.api("verify")["images"], 1)

    def test_partial_migration_does_not_overwrite(self):
        seed(self.legacy)
        self.external.mkdir()
        (self.external / "important").write_bytes(b"untouched")
        self.assertEqual(self.api("status")["state"], "invalid")
        with self.assertRaises(ValueError):
            vault.migrate(self.root, apply=True)
        self.assertEqual((self.external / "important").read_bytes(), b"untouched")

    def test_damaged_backup_is_never_replaced(self):
        seed(self.external, sealed=True)
        result = vault.backup(self.root)
        self.assertFalse(vault.backup(self.root)["created"])
        self.assertEqual(len(list(self.backups.iterdir())), 1)
        corrupt = self.backups / result["name"] / "source-media" / IMAGE
        corrupt.write_bytes(b"corrupt")
        for check in (vault.backup, vault.checkbackup):
            with self.assertRaises(ValueError):
                check(self.root)
        self.assertEqual(corrupt.read_bytes(), b"corrupt")
        self.assertEqual(self.api("verify")["digest"], result["digest"])

    def test_recover_to_missing_location(self):
        seed(self.external, sealed=True)
        before = vault.backup(self.root)
        self.external.rename(self.base / "offline")
        self.assertEqual(self.api("status")["state"], "missing")
        self.assertEqual(self.api("checkbackup")["name"], before["name"])
        self.assertFalse(vault.restore(self.root)["applied"])
        self.assertFalse(self.external.exists())
        vault.restore(self.root, apply=True)
        self.assertEqual(self.api("verify")["digest"], before["digest"])
        with self.assertRaises(ValueError):
            vault.restore(self.root, apply=True)

    def test_select_backup_and_safe_dest(self):
        seed(self.external, sealed=True)
        name = vault.backup(self.root)["name"]
        for dest in (self.external / "sub", self.backups, self.root / "copy", self.base):
            with self.assertRaises(ValueError):
                vault.restore(self.root, name=name, dest=dest, apply=True)
        for key in ("../" + name, "unchecked", name.upper()):
            with self.assertRaises(ValueError):
                vault.checkbackup(self.root, key)
        out = self.base / "separate"
        vault.restore(self.root, name=name, dest=out, apply=True)
        self.assertEqual((out / "SHA256SUMS").read_bytes(), (self.external / "SHA256SUMS").read_bytes())

    def test_corrupt_library_never_opens_legacy_instead(self):
        seed(self.legacy)
        with patch.object(vault.webbrowser, "open", return_value=True) as op:
            vault.open_images(self.root)
            op.assert_called_once_with((self.legacy / "source-media/index.html").as_uri())
            seed(self.external, sealed=True)
            vault.open_images(self.root)
            op.assert_called_with((self.external / "source-media/index.html").as_uri())
            (self.external / "SHA256SUMS").write_bytes(b"bad")
            with self.assertRaises(ValueError):
                vault.open_images(self.root)
            self.assertEqual(op.call_count, 2)

    def test_custom_preview_save_reset(self):
        seed(self.external, sealed=True)
        other = seed(self.base / "other", sealed=True)
        paths = dict(path=str(other), backup_path=str(self.base / "backup"))
        token = self.api("preview", **paths)["token"]
        self.assertFalse(self.config.exists())
        with self.assertRaises(ValueError):
            self.api("configure", **paths, token=token)
        with self.assertRaises(ValueError):
            self.api("configure", path=paths["path"], backup_path=str(self.backups), token=token, confirmed=True)
        self.api("configure", **paths, token=token, confirmed=True)
        self.assertEqual(json.loads(self.config.read_text("utf8")), paths)
        self.assertTrue(self.api("verify")["custom"])
        with self.assertRaises(ValueError):
            self.api("configure", **paths, token=token, confirmed=True)
        reset = dict(path="", backup_path="")
        token = self.api("preview", **reset)["token"]
        self.api("configure", **reset, token=token, confirmed=True)
        self.assertFalse(self.api("status")["custom"])
        self.assertFalse(self.config.exists())
        self.assertTrue(other.exists())

    def test_isolation_and_confirmation(self):
        seed(self.external, sealed=True)
        for op in ("status", "verify", "preview", "backup", "checkbackup", "configure"):
            with self.assertRaises(ValueError):
                self.api(op, demo=True)
        paths = dict(path=str(self.external), backup_path=str(self.backups))
        with self.assertRaises(ValueError):
            self.api("backup", **paths)
        with self.assertRaises(ValueError):
            self.api("backup", confirmed=True, path="old", backup_path="old")
        self.assertFalse(self.backups.exists())
        self.assertTrue(self.api("backup", confirmed=True, **paths)["created"])

    def test_config_rejects_ambiguous_or_unsafe_paths(self):
        seed(self.external, sealed=True)
        git = self.base / "repository"
        (git / ".git").mkdir(parents=True)
        for p in (self.root, self.root / "local", git / "archive", self.external, self.external / "inside",
                  self.base, self.base / "folder" / ".." / "copy", "relative", "", None):
            with self.assertRaises(ValueError, msg=str(p)):
                self.api("preview", path=str(self.external), backup_path=str(p))
        self.assertFalse(self.config.exists())

    def test_corrupt_config_never_writes_to_defaults(self):
        seed(self.external, sealed=True)
        self.config.parent.mkdir()
        self.config.write_text("{", "utf8")
        self.assertEqual(self.api("status")["state"], "invalid")
        with self.assertRaises(ValueError):
            vault.backup(self.root)
        self.assertFalse(self.backups.exists())

    def test_copy_failure_never_publishes_partial_snapshot(self):
        seed(self.external, sealed=True)
        with patch.object(vault.disk, "_tree", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                vault.backup(self.root)
        self.assertFalse(list(self.backups.iterdir()))
        self.assertEqual(self.api("verify")["files"], 5)

    def test_renamed_backup_or_damaged_source(self):
        seed(self.external, sealed=True)
        name = vault.backup(self.root)["name"]
        (self.backups / name).rename(self.backups / ("archive-" + "0"*64))
        with self.assertRaises(ValueError):
            vault.checkbackup(self.root)
        (self.external / "source-media" / IMAGE).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            vault.backup(self.root)
        self.assertEqual(len(list(self.backups.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
