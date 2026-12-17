"""本机自检。只读取配置和生成结果，不运行计划，不读取自备行情。"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from tools import reader


def check_settings(folder):
    from daily_data import universe
    from knowledge import schedule
    from portfolio import read
    from quotes import identity
    from schedule_review import load_plan

    now = datetime.now(timezone.utc)
    for name in ("us.json", "cn.json", "hk.json", "workflow.json", "schedule.json", "knowledge.json"):
        path = folder/name
        try:
            if path.resolve() != path or not path.is_file():
                raise ValueError
            cfg = read(path)
            if not isinstance(cfg, dict):
                raise ValueError
            if name == "schedule.json":
                load_plan(path)
            elif name == "knowledge.json":
                schedule(cfg, [], now)
                limit = cfg.get("limit", 20)
                if type(limit) is not int or not 1 <= limit <= 100:
                    raise ValueError
                for key in ("items", "feeds", "searches"):
                    if not isinstance(cfg.get(key, []), list):
                        raise ValueError
                if len(cfg.get("feeds", [])) + len(cfg.get("searches", [])) > 40:
                    raise ValueError
            else:
                # 外部清单可以是按日期展开的路径。这里不读取用户指定的文件或网络路径。
                if "manifest" in cfg:
                    if not isinstance(cfg["manifest"], str) or not cfg["manifest"].strip():
                        raise ValueError
                    if cfg["manifest"] == "../../zettaranc-research/data/workflow-manifest.json":
                        universe(cfg, folder, now.date().isoformat())
                else:
                    universe(cfg, folder, now.date().isoformat())
                for entry in cfg.get("targets", []):
                    identity(entry["symbol"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            raise ValueError(f"本地配置缺失或格式无效：{name}。请核对原件，程序不会覆盖已有配置。") from exc


def _digest(path):
    return sha256(path.read_bytes()).hexdigest()


def _inventory(root, folder, names, *, verify=False):
    required = {"index.html", "atlas.html"}
    catalog = reader.catalog(root, verify=verify)
    required.update("pages/" + url for file, url in catalog.items() if file.suffix == ".md")
    allowed = required | {"pages/" + url for file, url in catalog.items() if file.suffix == ".py"}
    if not required.issubset(names):
        raise ValueError("离线阅读页不全，请重新初始化")
    pages = {}
    for name in names:
        if name not in allowed:
            raise ValueError("阅读页清单路径无效")
        path = folder/name
        if path.resolve() != path or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"离线阅读页缺失或路径异常：{name}，请重新初始化")
        pages[name] = _digest(path)
    return dict(project=_digest(root/"SHA256SUMS"), pages=pages)


def save_pages(root, folder, names):
    data = _inventory(root, folder, names)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
        path = Path(stream.name)
        stream.write(json.dumps(data, sort_keys=True).encode())
    try:
        os.replace(path, folder/"reader-index.json")
    finally:
        path.unlink(missing_ok=True)


def check_pages(root, folder):
    index = folder/"reader-index.json"
    try:
        if index.resolve() != index:
            raise ValueError
        saved = json.loads(index.read_bytes())
        if not isinstance(saved["pages"], dict):
            raise ValueError
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise ValueError("离线阅读页缺失、损坏或已过期，请重新初始化生成。") from exc
    if _inventory(root, folder, saved["pages"], verify=True) != saved:
        raise ValueError("离线阅读页损坏或已过期，请重新初始化生成。")
