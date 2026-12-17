"""解释器、版本声明和命令行在同一套 Python 上工作。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import start
from tools import python_runtime as runtime


class RuntimeTests(unittest.TestCase):
    def test_supported_series(self):
        self.assertEqual(runtime.MINIMUM, (3, 14))
        runtime.require_supported()
        for version in ((3, 14, 0), (3, 14, 11), (3, 15, 0)):
            with patch.object(sys, "version_info", version):
                runtime.require_supported()

    def test_reject_before_version_and_initialization(self):
        for flags in (["--version"], ["--no-install"], ["--check"], ["--workbench"]):
            with (patch.object(sys, "version_info", (3, 13, 12)),
                  patch.object(sys, "argv", ["start.py", *flags]),
                  patch.object(start, "install") as install,
                  patch.object(start, "seeds") as seeds):
                with self.assertRaisesRegex(SystemExit, r"Python 3\.14.*3\.13\.12"):
                    start.main()
                install.assert_not_called()
                seeds.assert_not_called()

    def test_automation_rejects_old_runtime_before_importing_tasks(self):
        import runpy
        with (patch.object(sys, "version_info", (3, 9, 18)),
              patch.object(sys, "path", sys.path.copy()),
              patch.object(sys, "argv", ["automation.py", "--version"]),
              self.assertRaisesRegex(SystemExit, "Python 3.14")):
            runpy.run_path(str(ROOT/"tools/automation.py"), run_name="__main__")

    def test_project_metadata(self):
        runtime.check_project(ROOT)
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in (".python-version", "VERSION", "pyproject.toml"):
                (root/name).write_bytes((ROOT/name).read_bytes())
            for name in (".python-version", "VERSION", "pyproject.toml"):
                with self.subTest(file=name):
                    path = root/name
                    path.write_text(path.read_text("utf8").replace("3.14", "3.13")
                                    if name != "VERSION" else "0.0.0", encoding="utf8")
                    with self.assertRaises(SystemExit):
                        runtime.check_project(root)
                    path.write_bytes((ROOT/name).read_bytes())

    def test_isolated_project_commands(self):
        expected = "zettaranc-research " + (ROOT/"VERSION").read_text("utf8").strip()
        for script in ("start.py", "tools/automation.py", "tools/source_archive.py"):
            with self.subTest(script=script):
                output = subprocess.check_output(
                    [sys.executable, "-I", "-B", "-X", "utf8", "-X", "warn_default_encoding",
                     "-W", "error", str(ROOT/script), "--version"], encoding="utf8")
                self.assertEqual(output.strip(), expected)

    def test_cli_suggests_subcommand_without_escape_codes(self):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", str(ROOT/"tools/local_backup.py"), "verfy"],
            capture_output=True, encoding="utf8")
        self.assertEqual(result.returncode, 2)
        self.assertIn("verify", result.stderr)
        self.assertNotIn("\x1b[", result.stderr)

    def test_documented_minimum(self):
        for doc in ("README.md", "docs/getting-started.md", "docs/portable.md",
                    "docs/command-line.md", "zettaranc-research/SKILL.md"):
            text = (ROOT/doc).read_text("utf8")
            self.assertIn("Python " + runtime.SERIES, text, doc)
            self.assertNotIn("Python 3.9", text, doc)


if __name__ == "__main__":
    unittest.main()
