"""便携入口离线校验。只在临时目录中处理虚构压缩包，不请求外部资源。"""
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
CMD=(ROOT/"Open.cmd").read_text("utf8")
SCRIPT=(ROOT/"tools"/"portable.ps1").read_text("utf-8-sig")


class Portable(unittest.TestCase):
    def test_interactive(self):
        self.assertIn("start.py --workbench --open --no-install",CMD)
        self.assertIn("start.py --workbench --open --no-install",SCRIPT)
        self.assertNotIn("-ExecutionPolicy",CMD)
        self.assertNotIn("Set-ExecutionPolicy",SCRIPT)

    def test_chinese(self):
        self.assertIn("chcp 65001",CMD)
        self.assertTrue((ROOT/"tools"/"portable.ps1").read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertIn("输入 Y",SCRIPT)

    def test_architectures(self):
        hashes=dict(re.findall(r"'(\w+)' = '([a-f0-9]{64})'",SCRIPT))
        self.assertEqual(set(hashes),{"amd64","arm64","win32"})
        self.assertEqual(len(set(hashes.values())),3)
        self.assertIn("https://www.python.org/ftp/python/3.14.11/",SCRIPT)

    def test_no_automatic_download(self):
        self.assertLess(SCRIPT.index("Read-Host"),SCRIPT.index("GetByteArrayAsync"))
        self.assertIn("if ($answer -ne 'Y')",SCRIPT)
        self.assertIn("AllowAutoRedirect = $false",SCRIPT)
        self.assertNotIn("ServerCertificateValidationCallback",SCRIPT)

    def test_verify_first(self):
        self.assertLess(SCRIPT.index("Get-ZettaSha $zipFile"),SCRIPT.index("IO.Compression.ZipArchive]"))
        self.assertIn("Get-ZettaSha $current",SCRIPT)
        self.assertIn("ReparsePoint",SCRIPT)
        self.assertIn("FileMode]::CreateNew",SCRIPT)

    def test_paths(self):
        self.assertIn('pushd "%~dp0"',CMD)
        self.assertIn("Join-Path $root 'private'",SCRIPT)
        self.assertIn(r"..\..\zettaranc-research\scripts",SCRIPT)
        self.assertIn(r"..\..\tools",SCRIPT)

    @unittest.skipUnless(os.name=="nt","仅在 Windows 测试批处理入口")
    def test_corrupt_zip(self):
        with tempfile.TemporaryDirectory(prefix="中文 便携 ") as folder:
            p=Path(folder)
            (p/"tools").mkdir()
            (p/"private").mkdir()
            for name in ["Open.cmd","tools/portable.ps1"]:
                shutil.copyfile(ROOT/name,p/name)
            for arch in ["amd64","arm64","win32"]:
                (p/"private"/("python-3.14.11-embed-"+arch+".zip")).write_bytes(b"not python")
            run=subprocess.run([os.environ["COMSPEC"],"/d","/c","Open.cmd","--portable","--check"],
                cwd=p,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=25)
            self.assertNotEqual(run.returncode,0)
            self.assertIn(b"SHA-256",run.stdout)
            self.assertFalse(any(x.is_dir() for x in (p/"private").iterdir()))


if __name__=="__main__":
    unittest.main()
