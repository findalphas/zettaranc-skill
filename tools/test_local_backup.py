"""在独立临时项目验证备份、恢复及拒绝路径，不扫描真实 local。"""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
import local_backup as lib


class LocalBackupTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name).resolve()
        self.repo=self.home/"示例 项目"
        self.local=self.repo/"local"
        self.repo.mkdir()
        self.silent=redirect_stdout(StringIO())
        self.silent.__enter__()
        self.addCleanup(self.silent.__exit__,None,None,None)

    def seed(self):
        (self.local/"updates"/"空目录").mkdir(parents=True)
        (self.local/"updates"/"正文.md").write_text("测试原件","utf8")
        (self.local/"data.bin").write_bytes(bytes(range(256)))

    def test_missing_and_empty(self):
        self.assertIsNone(lib.backup(self.repo))
        self.assertEqual(list(self.repo.iterdir()),[])
        self.local.mkdir()
        b=lib.backup(self.repo)
        self.assertEqual(lib._checked(b),{})

    def test_verified_restore_to_missing_and_new(self):
        self.seed()
        before=lib._tree(self.local)
        b=lib.backup(self.repo)
        self.assertEqual(lib.latest(self.repo),b)
        self.assertEqual(lib._checked(b),before)
        original=self.home/"original"
        self.local.rename(original)
        self.assertEqual(lib.recover(b,root=self.repo),self.local)
        self.assertFalse(self.local.exists())
        lib.recover(b,root=self.repo,apply=True)
        self.assertEqual(lib._tree(self.local),before)
        (self.local/"data.bin").write_bytes(b"edited")
        target=lib.recover(b,root=self.repo,apply=True)
        self.assertEqual(lib._tree(target),before)
        self.assertEqual((self.local/"data.bin").read_bytes(),b"edited")
        self.assertIn(self.repo/"private"/"recovered",target.parents)

    def test_no_overwrite_or_implicit_confirm(self):
        self.seed()
        backup=lib.backup(self.repo,out=self.home/"backup")
        dest=self.home/"copy"
        with patch("builtins.input",return_value="n"):
            lib.recover(backup,root=self.repo,dest=dest,confirm=True)
        self.assertFalse(dest.exists())
        with patch("builtins.input",return_value="Y"):
            lib.recover(backup,root=self.repo,dest=dest,confirm=True)
        self.assertEqual(lib._tree(self.local),lib._tree(dest))
        with self.assertRaises(ValueError):
            lib.recover(backup,root=self.repo,dest=dest,apply=True)

    def test_tamper_or_path_traversal(self):
        self.seed()
        b=lib.backup(self.repo)
        file=b/"files"/"data.bin"
        old=file.read_bytes()
        file.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            lib.recover(b,root=self.repo,apply=True)
        file.write_bytes(old)
        manifest=b/"manifest.json"
        manifest.write_bytes(manifest.read_bytes().replace(b"data.bin",b"../../leak.bin"))
        with self.assertRaises(ValueError):
            lib.recover(b,root=self.repo,apply=True)
        self.assertFalse((self.repo/"private"/"recovered").exists())
        self.assertFalse(any(self.home.rglob("leak.bin")))

    def test_forbid_source_links_git_and_locks(self):
        self.seed()
        for name in (".git",".import-lock",".running","job.lock"):
            with self.subTest(name=name):
                flag=self.local/name
                flag.mkdir()
                with self.assertRaises(ValueError):
                    lib.backup(self.repo)
                flag.rmdir()
        link=self.local/"linked"
        (self.home/"other").mkdir()
        if os.name=="nt":
            import _winapi
            _winapi.CreateJunction(str(self.home/"other"),str(link))
        else:
            link.symlink_to(self.home/"other",target_is_directory=True)
        with self.assertRaises(ValueError):
            lib.backup(self.repo)

    def test_target_safety(self):
        self.seed()
        repo=self.home/"other"
        (repo/".git").mkdir(parents=True)
        for dest in (self.repo/"docs",self.repo/"private",self.local/"more",
                     self.home/"a"/".."/"b",repo/"backup",repo/".git"/"private"):
            with self.assertRaises(ValueError):
                lib.backup(self.repo,out=dest)
        b=lib.backup(self.repo)
        with self.assertRaises(ValueError):
            lib.recover(b,root=self.repo,dest=self.repo/"docs",apply=True)

    def test_changing_files_and_name_collisions(self):
        self.seed()
        with patch.object(lib,"_stamp",return_value="fixed"):
            first=lib.backup(self.repo)
            with self.assertRaises(ValueError):
                lib.backup(self.repo)
        original=lib._checked(first)
        check=lib._checked
        def changed(bundle):
            value=check(bundle)
            (self.local/"data.bin").write_bytes(b"edited")
            return value
        with patch.object(lib,"_checked",side_effect=changed),self.assertRaises(ValueError):
            lib.backup(self.repo)
        self.assertEqual(lib._checked(first),original)
        self.assertEqual(list(first.parent.iterdir()),[first])

    def test_cli_in_disposable_project(self):
        self.seed()
        tools=self.repo/"tools"
        tools.mkdir()
        script=tools/"local_backup.py"
        shutil.copyfile(lib.__file__,script)
        for args in (["backup"],["verify"],["restore"],["restore","--apply"]):
            result=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(script),*args],
                                  capture_output=True,encoding="utf8",cwd=self.repo)
            self.assertEqual(result.returncode,0,result.stderr)
            if len(args)==1:
                self.assertFalse((self.repo/"private"/"recovered").exists())
        self.assertTrue((self.repo/"private"/"recovered").is_dir())


if __name__=="__main__":
    unittest.main()
