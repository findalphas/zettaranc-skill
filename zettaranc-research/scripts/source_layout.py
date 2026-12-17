"""核对文件整理前的证据。只接受列出的路径和逐字节匹配的一次迁移。"""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLE = HERE / "source-layout.json"
PREFIX = "zettaranc-research/scripts/"
# 固定已审核的对应表。后续改算法时保留本表，不能按新源码重新生成。
FILES_HASH = "65277b441c4129e029ef3cfded5ae63015819b96088e547905ef3b6ede93f3ef"


def archive_paths(actual):
    """输入当前相对路径与实测摘要。任何一项不匹配时，整组不能按旧版核对。"""
    table = json.loads(TABLE.read_bytes())
    encoded = json.dumps(table["files"], sort_keys=True, separators=(",", ":")).encode("utf8")
    if sha256(encoded).hexdigest() != FILES_HASH:
        return None
    if (table["schema"] != 1
            or table["adapter"] != sha256(Path(__file__).read_bytes()).hexdigest()):
        return None
    rows = table["files"]
    prior = {}
    for name, digest in actual.items():
        if name == PREFIX + "source_layout.py":
            if digest != table["adapter"]:
                return None
            continue  # 整理前的研究锁中没有这个适配模块。
        if name in rows:
            row = rows[name]
            if digest != row["current"]:
                return None
            name, digest = row["previous_path"], row["previous"]
        if name in prior:
            return None
        prior[name] = digest
    return prior


def archive_scripts(current):
    """研究锁和日报以脚本文件名为键。未改动的文件也必须参与最后的全量比较。"""
    prior = archive_paths({PREFIX + name: value for name, value in current.items()})
    if prior is None:
        return None
    return {name[len(PREFIX):]: value for name, value in prior.items()}


def archive_modules(current):
    prior = archive_scripts({name + ".py": value for name, value in current.items()})
    return None if prior is None else {name[:-3]: value for name, value in prior.items()}


def method_sources(names):
    """规则编号用于连接存量计划。文件内容有变时改用真实的新方法编号。"""
    actual = {name: sha256((HERE / (name + ".py")).read_bytes()).hexdigest() for name in names}
    return archive_modules(actual) or actual


def matches_tool(source, expected):
    path = Path(source)
    current = sha256(path.read_bytes()).hexdigest()
    if expected == current:
        return True
    previous = archive_paths({"tools/" + path.name: current})
    return previous is not None and list(previous.values()) == [expected]
