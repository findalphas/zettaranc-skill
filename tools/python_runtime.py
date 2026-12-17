"""检查项目入口的 Python 版本。旧解释器也须能够读到升级提示。"""
from pathlib import Path
import sys

MINIMUM = (3, 14)
SERIES = ".".join(map(str, MINIMUM))


def require_supported() -> None:
    if sys.version_info[:2] < MINIMUM:
        actual = ".".join(map(str, sys.version_info[:3]))
        raise SystemExit(
            f"此项目需要 Python {SERIES} 或更高版本，当前为 {actual}。"
            f"请改用 Python {SERIES} 运行。Windows 工作台也可双击 Open.cmd。"
        )


def check_project(root: Path) -> None:
    """防止声明、默认解释器和实际入口在后续升级中脱节。"""
    import tomllib

    project = tomllib.loads((root/"pyproject.toml").read_text("utf8"))["project"]
    if (project["requires-python"] != ">=" + SERIES
            or (root/".python-version").read_text("ascii").strip() != SERIES
            or project["version"] != (root/"VERSION").read_text("utf8").strip()):
        raise SystemExit("请核对项目版本、Python 版本声明和启动要求")
