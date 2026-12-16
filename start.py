"""一次初始化用户技能、离线演示和本地阅读页，保留已有个人配置。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import webbrowser

ROOT = Path(__file__).resolve().parent
SKILL = ROOT / "zettaranc-research"
VERSION = (ROOT / "VERSION").read_text("utf8").strip()
HOME = Path.home() / ".agents" / "skills"
LOCAL = ROOT / "local" / "starter"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True


def install(parent, source=SKILL, check=False):
    target = parent / source.name
    if os.path.lexists(target):
        if (target / "SKILL.md").is_file() and target.samefile(source):
            return target
        raise FileExistsError("已有不同的同名技能或失效链接，原目录未改动。请查看安装指南。")
    if check:
        raise FileNotFoundError("尚未安装用户技能，双击 Start.cmd 完成安装。")
    if not (source / "SKILL.md").is_file():
        raise ValueError("项目缺少技能入口，请取得完整仓库。")
    parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(source.resolve()), str(target))
    else:
        target.symlink_to(source.resolve(), target_is_directory=True)
    if not target.samefile(source) or not (target / "SKILL.md").is_file():
        raise OSError("链接创建后未通过检查")
    return target


def seeds(folder, data=SKILL / "data"):
    folder.mkdir(parents=True, exist_ok=True)
    for src in [data/"schedule.json", data/"workflow.json", data/"knowledge.json",
                *(data/"watchlists").glob("*.json")]:
        dest = folder/src.name
        if os.path.lexists(dest):
            continue
        content = src.read_bytes()
        if src.name == "workflow.json":
            content = content.replace(b'"workflow-manifest.json"',
                                      b'"../../zettaranc-research/data/workflow-manifest.json"')
        with dest.open("xb") as stream:
            stream.write(content)


def simulation(folder):
    dest = folder / ("demo-" + VERSION)
    names = ["2026-06-%02d" % n for n in range(8, 13)] + ["week-2026-06-12", "month-2026-06-12"]
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            stage = Path(tmp) / "demo"
            cmd = [sys.executable, "-B", "-X", "utf8", str(SKILL / "scripts" / "workflow.py"),
                   "demo", "--out", str(stage)]
            subprocess.run(cmd, cwd=ROOT, check=True)
            stage.rename(dest)
    if str(SKILL/"scripts") not in sys.path:
        sys.path.insert(0, str(SKILL/"scripts"))
    from report_evidence import archived
    try:
        for name in names:
            report = archived(dest/name, period=True)
            if report["version"] != VERSION:
                raise ValueError("演示版本不符")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("已有演示不完整，请先把该版本的演示目录另行备份后重试。") from exc
    return dest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    p.add_argument("--check", action="store_true", help="仅检查安装、配置及演示")
    p.add_argument("--open", action="store_true", help="用默认浏览器打开本地中文导航")
    p.add_argument("--workbench", action="store_true", help="在本机启动交互研究工作台")
    p.add_argument("--no-install", action="store_true", help="仅作本地初始化，不创建用户级链接")
    a = p.parse_args()
    try:
        if sys.version_info < (3, 9):
            raise ValueError("需要 Python 3.9 或更高版本")
        if ROOT not in LOCAL.resolve().parents or LOCAL.resolve() != LOCAL:
            raise ValueError("请使用项目本地的 local/starter 目录")
        print(f"Z 哥研究助手  V{VERSION}", flush=True)
        if not a.no_install:
            try:
                install(HOME, check=a.check)
                print("技能链接正常。新对话中可使用 $zettaranc-research。", flush=True)
            except OSError as exc:
                if a.check or not a.workbench:
                    raise
                print("技能链接未安装，仍可使用本机工作台。",exc,flush=True)
        index = LOCAL/"index.html"
        if a.check:
            if not all((LOCAL/f).is_file() for f in ("us.json","cn.json","hk.json","index.html","atlas.html","workflow.json","schedule.json","knowledge.json")):
                raise ValueError("本地配置或阅读页缺失，请重新运行 Start.cmd")
            if not (LOCAL/("demo-"+VERSION)).is_dir():
                raise ValueError("当前版本尚未初始化")
            simulation(LOCAL)
        else:
            from tools.reader import build
            seeds(LOCAL)
            simulation(LOCAL)
            build(ROOT, LOCAL, VERSION)
        if a.workbench and not a.check:
            print("离线演示和阅读页已就绪。服务运行期间将检查已启用的个人计划，停用请到自动化中心。")
        else:
            print("离线演示和阅读页已就绪。未启动联网、后台任务或交易。")
        print(index)
        if a.workbench and not a.check:
            from tools.desk.server import serve
            serve(ROOT, auto_open=a.open)
        elif a.open:
            webbrowser.open(index.as_uri())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print("初始化检查失败，" + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
