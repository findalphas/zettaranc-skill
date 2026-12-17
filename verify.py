"""离线核对公开版文件和市场行为。"""
from pathlib import Path
import hashlib
import subprocess
import sys
import os
import warnings

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
sys.dont_write_bytecode = True
from tools.python_runtime import check_project, require_supported

require_supported()
check_project(root)
print(f"Python {sys.version.split()[0]} · 离线验收", flush=True)

# 官方离线验收只用仓库内置日历，不读取个人补表。
os.environ.pop("ZETTARANC_CALENDAR", None)

files = set()
for line in (root/"SHA256SUMS").read_text("utf8").splitlines():
    expected, rel = line.split("  ",1)
    path = (root/rel).resolve()
    if path in files or root not in path.parents or path != root/rel or not path.is_file():
        raise SystemExit("文件路径错误 "+rel)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
            raise SystemExit("文件校验失败 "+rel)
    files.add(path)
for folder in [root,root/"zettaranc-research",root/"docs",root/"examples",root/"tools"]:
    entries = folder.iterdir() if folder==root else folder.rglob("*")
    for p in entries:
        if p.is_file() and p!=root/"SHA256SUMS" and "__pycache__" not in p.parts and p not in files:
            raise SystemExit("发现清单外文件 "+p.name)
print(f"通过 {len(files)} 项文件校验",flush=True)
scripts = root/"zettaranc-research"/"scripts"
# 包括只在特定市场、维护命令或异常分支中使用的源码。只编译，不导入、不写缓存。
sources = sorted(p for p in files if p.suffix == ".py")
with warnings.catch_warnings():
    warnings.simplefilter("error", SyntaxWarning)
    for source in sources:
        compile(source.read_bytes(), str(source.relative_to(root)), "exec", dont_inherit=True)
print(f"通过 {len(sources)} 份 Python 源码编译", flush=True)
project_version = (root/"VERSION").read_text("utf8").strip()
py = [sys.executable, "-B", "-X", "utf8", "-X", "warn_default_encoding",
      "-W", "error::EncodingWarning", "-W", "error::DeprecationWarning", "-W", "error::SyntaxWarning"]
for script in ("dossier.py","cohort.py","paper.py","market.py","analyze.py","casebook.py","study.py","portfolio.py",
               "workflow.py","schedule_review.py","knowledge.py","rule_review.py","atlas.py",
               "report_evidence.py","quality.py","valuation.py","supply.py","events.py","structure.py","macro.py","allocation.py","monitor.py","journal.py","compare.py",root/"tools"/"automation.py",root/"tools"/"source_archive.py",
               "evidence_layers.py",root/"start.py"):
    version = subprocess.check_output(py+[str(scripts/script),"--version"],encoding="utf8")
    if version.strip() != "zettaranc-research "+project_version:
        raise SystemExit("版本不符")
# 各测试继续用独立进程。只运行公开清单内、两个测试目录顶层的脚本。
# 当期运行清单由文件决定，新增用例不必再手工登记版本号。
tools = root / "tools"
suites = sorted(
    (p for p in files if p.parent in (tools, scripts) and p.match("test_*.py")),
    key=lambda p: p.relative_to(root).as_posix(),
)
if not all(any(p.parent == folder for p in suites) for folder in (tools, scripts)):
    raise SystemExit("缺少项目或技能的测试套件")
subprocess.run(py + [str(scripts / "check_notes.py")], check=True)
for suite in suites:
    subprocess.run(py + [str(suite)], check=True)
print(f"已完成纪要检查和 {len(suites)} 组测试", flush=True)
print("PASS  v"+project_version+" 公开版离线验收")
