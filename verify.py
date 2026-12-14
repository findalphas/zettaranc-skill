"""离线核对公开版文件和市场行为。"""
from pathlib import Path
from hashlib import sha256
import subprocess
import sys

root = Path(__file__).resolve().parent
for line in (root/"SHA256SUMS").read_text("utf8").splitlines():
    expected, rel = line.split("  ",1)
    path = (root/rel).resolve()
    if root not in path.parents or sha256(path.read_bytes()).hexdigest()!=expected:
        raise SystemExit("文件校验失败 "+rel)
scripts = root/"zettaranc-research"/"scripts"
py = [sys.executable,"-B","-X","utf8"]
for script in ("market.py","analyze.py"):
    version = subprocess.check_output(py+[str(scripts/script),"--version"],encoding="utf8")
    if version.strip() != "zettaranc-research "+(root/"VERSION").read_text().strip():
        raise SystemExit("版本不符")
subprocess.run(py+[str(scripts/"test_market.py")], check=True)
print("PASS  v1.2.0 公开版离线验收")
