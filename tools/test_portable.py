"""便携入口离线校验。只在临时目录中处理虚构压缩包，不请求外部资源。"""
from pathlib import Path
import os
import re
import shutil
import sys
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
CMD=(ROOT/"Open.cmd").read_text("utf8")
SCRIPT=(ROOT/"tools"/"portable.ps1").read_text("utf-8-sig")

COMMANDS={
    "Open.cmd":"start.py --workbench --open --no-install",
    "Start.cmd":"start.py --workbench --open",
    "CheckKnowledge.cmd":"knowledge.py scan --live --open",
    "BackupLocal.cmd":"local_backup.py backup",
    "RestoreLocal.cmd":"local_backup.py restore --confirm",
    "BackupArchive.cmd":"source_archive.py backup --ask",
    "RestoreArchive.cmd":"source_archive.py restore --ask",
    "MigrateArchive.cmd":"source_archive.py migrate --ask",
    "OpenSourceImages.cmd":"source_archive.py open",
    "VerifyArchive.cmd":"source_archive.py verify",
}


def install_stubs(folder):
    # 所有入口的目标均为离线桩，不安装技能、发起网络请求或访问真实备份。
    (folder/"tools").mkdir()
    for name in [*COMMANDS,"tools/find_python.cmd"]:
        shutil.copyfile(ROOT/name,folder/name)
    for name in ["start.py","zettaranc-research/scripts/knowledge.py",
                 "tools/source_archive.py","tools/local_backup.py"]:
        script=folder/name
        script.parent.mkdir(exist_ok=True,parents=True)
        script.write_text("""import os, sys
from pathlib import Path
assert sys.version_info[:2] >= (3,14)
with open('calls.txt','a',encoding='utf8') as out:
    print(Path(__file__).name,*sys.argv[1:],file=out)
sys.exit(int(os.environ['TEST_CODE']))
""","utf8")


def invoke(folder,command,paths,*args,code=0):
    env=dict(os.environ,PATH=os.pathsep.join(map(str,paths)),ZETTA_EXE=sys.executable,TEST_CODE=str(code))
    return subprocess.run([os.environ["COMSPEC"],"/d","/c",command,*args],
        cwd=folder,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=25)


class Portable(unittest.TestCase):
    def test_interactive(self):
        self.assertIn("start.py --workbench --open --no-install",CMD)
        self.assertIn("start.py --workbench --open --no-install",SCRIPT)
        self.assertNotIn("-ExecutionPolicy",CMD)
        self.assertNotIn("Set-ExecutionPolicy",SCRIPT)

    def test_chinese(self):
        self.assertIn('chcp.com" 65001',CMD)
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

    def test_shared_runtime(self):
        helper=(ROOT/"tools"/"find_python.cmd").read_text("utf8")
        self.assertIn('where.exe "$PATH:python.exe"',helper)
        self.assertIn('where.exe "$PATH:py.exe"',helper)
        self.assertIn(" -0p ",helper)
        for script in (helper,SCRIPT):
            self.assertIn("sys.version_info[:2] < (3,14)",script)
            self.assertIn("WindowsApps",script)
        for name in COMMANDS:
            text=(ROOT/name).read_text("utf8")
            self.assertIn(r"call tools\find_python.cmd",text)
            self.assertIn('"%ZETTA_EXE%"',text)
            self.assertIn("DisableDelayedExpansion",text)
            self.assertNotIn("-ExecutionPolicy",text)
            self.assertNotRegex(text,r"(?m)^(py|python) ")

    @unittest.skipUnless(os.name=="nt","仅在 Windows 测试批处理入口")
    def test_missing_runtime(self):
        with tempfile.TemporaryDirectory(prefix="中文 & 离线 ") as folder:
            p=Path(folder)
            install_stubs(p)
            # 同名项目脚本和残留环境变量不能绕过版本检查。
            (p/"python.cmd").write_text("@echo fake>unsafe.txt\n","ascii")
            run=invoke(p,"Start.cmd",[])
            self.assertNotEqual(run.returncode,0)
            self.assertIn(b"Python 3.14",run.stdout)
            self.assertFalse((p/"unsafe.txt").exists())
            self.assertFalse((p/"calls.txt").exists())

    @unittest.skipUnless(os.name=="nt" and Path(sys.executable).name.lower()=="python.exe",
                         "使用 Windows python.exe 验证调用参数")
    def test_windows_commands(self):
        with tempfile.TemporaryDirectory(prefix="中文 & ! 启动 ") as folder:
            p=Path(folder)
            install_stubs(p)
            for command, expected in COMMANDS.items():
                with self.subTest(command=command):
                    run=invoke(p,command,[Path(sys.executable).parent])
                    self.assertEqual(run.returncode,0,run.stdout)
                    self.assertEqual((p/"calls.txt").read_text("utf8").splitlines()[-1],expected)
            run=invoke(p,"Open.cmd",[Path(sys.executable).parent],"--check")
            self.assertEqual(run.returncode,0,run.stdout)
            self.assertEqual((p/"calls.txt").read_text("utf8").splitlines()[-2:],
                             ["start.py --no-install","start.py --no-install --check"])
            for code in (1,2):
                run=invoke(p,"CheckKnowledge.cmd",[Path(sys.executable).parent],code=code)
                self.assertEqual(run.returncode,code,run.stdout)


if __name__=="__main__":
    unittest.main()
