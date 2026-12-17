"""原始资料只在本机使用。迁移先封存再恢复，已有副本一律不覆盖。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from tools import archive_integrity, local_backup as disk


SOURCES = ("source-archive", "source-media")
BUNDLE = re.compile(r"archive-[0-9a-f]{64}")
COUNTS = ("files", "images", "bytes", "pages", "documents")


def _outside(raw, root):
    if not isinstance(raw, (str, Path)) or not str(raw).strip():
        raise ValueError("请填写完整的本机绝对路径")
    path = Path(raw)
    if (not path.is_absolute() or not path.name or
            any(p.endswith((" ", ".")) or ":" in p or "\\" in p or
                any(ord(c) < 32 for c in p) for p in path.parts[1:])):
        raise ValueError("请使用规范的本机绝对路径，不使用相对路径或特殊名称")
    path = disk._external(path, root)
    if path.exists() and (not path.is_dir() or path.resolve() != path):
        raise ValueError("请使用真实的本机目录")
    return path


def _separate(a, b):
    if a == b or a in b.parents or b in a.parents:
        raise ValueError("资料库、备份和单独恢复的目录不可重叠")


def _config(root):
    return disk._path(root / "private" / "archive.json")


def _locations(root, override=None):
    root = disk._path(root)
    if override is None:
        f = _config(root)
        if f.exists():
            data = json.loads(f.read_text("utf8"))
            if not isinstance(data, dict) or set(data) != {"path", "backup_path"}:
                raise ValueError("请检查 private/archive.json 的两个路径")
            override = data["path"], data["backup_path"]
    custom = override is not None and override != ("", "")
    a, b = override if custom else (root.parent / "zettaranc-archive", root.parent / "zettaranc-archive-backups")
    a, b = _outside(a, root), _outside(b, root)
    _separate(a, b)
    return a, b, custom


def _scan(root, folder, sealed=True):
    catalog = root / "zettaranc-research/data/originals.json"
    return archive_integrity.scan(folder, sealed=sealed, catalog=catalog if catalog.is_file() else None)


def _stats(result):
    return {k: result[k] for k in (*COUNTS, "digest")}


def _latest(parent):
    # 只接收固定格式的直接子目录。临时目录、中断的复制和用户的其他文件不参与选择。
    bundles = []
    if parent.is_dir():
        for child in parent.iterdir():
            if BUNDLE.fullmatch(child.name):
                info = disk._stat(child)
                if not child.is_dir():
                    raise ValueError("备份位置存在同名文件")
                bundles.append((info.st_mtime_ns, child.name))
    return max(bundles)[1] if bundles else ""


def _status(root, locations):
    path, dest, custom = locations
    result = dict(path=str(path), backup_path=str(dest), custom=custom, latest=_latest(dest),
                  digest="", **dict.fromkeys(COUNTS, 0))
    if path.exists():
        for p in (*[path / s for s in SOURCES], path / "SHA256SUMS"):
            disk._path(p)
        if (path / "SHA256SUMS").is_file() and all((path / s).is_dir() for s in SOURCES):
            return dict(result, state="ready", message="已连接资料库，尚未逐项核验。")
        return dict(result, state="invalid", message="外部目录不完整。请核对位置或从备份恢复到新目录。")
    if not custom and any(os.path.lexists(root / "local" / s) for s in SOURCES):
        return dict(result, state="legacy", message="发现旧版资料，请关闭工作台后双击 MigrateArchive.cmd。")
    return dict(result, state="missing", message="未连接原始资料。公开纪要和日常研究仍可使用。")


def status(root=ROOT):
    try:
        return _status(root, _locations(root))
    except (ValueError, OSError, RecursionError) as exc:
        return dict(state="invalid", message=f"请检查资料库配置或目录权限。{exc}",
                    custom=True, path="", backup_path="", digest="", latest="", **dict.fromkeys(COUNTS, 0))


def verify(root=ROOT):
    locations = _locations(root)
    result = _status(root, locations)
    if result["state"] != "ready":
        raise ValueError(result["message"])
    return dict(result, **_stats(_scan(root, locations[0])), message="原始资料整库校验通过。")


def _checked(root, parent, name):
    if not isinstance(name, str) or not BUNDLE.fullmatch(name):
        raise ValueError("找不到可用备份，请核对备份目录和名称")
    record = _scan(root, disk._path(parent / name))
    if name != "archive-" + record["digest"]:
        raise ValueError("备份内容与目录指纹不一致")
    return record


def checkbackup(root=ROOT, name=""):
    locations = _locations(root)
    state = _status(root, locations)
    name = name or state["latest"]
    record = _checked(root, locations[1], name)
    message = "备份自身校验通过。"
    if state["state"] == "ready":
        with (locations[0] / "SHA256SUMS").open("rb") as current:
            matching = current.read(len(record["manifest"]) + 1) == record["manifest"]
        if matching:
            message += "与当前资料库清单一致。"
        else:
            message += "与当前资料库清单不同，请确认所需版本。"
    return dict(state, **_stats(record), name=name, message=message)


def _snapshot(root, src, parent, record, *, legacy=False):
    name = "archive-" + record["digest"]
    parent.mkdir(exist_ok=True, parents=True)
    target = disk._path(parent / name)
    created = not target.exists()
    if created:
        with tempfile.TemporaryDirectory(dir=parent, prefix=".writing-") as tmp:
            stage = Path(tmp) / "bundle"
            stage.mkdir()
            for sub in SOURCES:
                (stage / sub).mkdir()
                disk._tree(src / sub, stage / sub)
            (stage / "SHA256SUMS").write_bytes(record["manifest"])
            if _scan(root, stage)["digest"] != record["digest"]:
                raise ValueError("复制内容有变化，已取消发布备份")
            if _scan(root, src, not legacy)["digest"] != record["digest"]:
                raise ValueError("源资料发生变化，已取消发布备份")
            disk._publish(stage, target)
    else:
        _checked(root, parent, name)
    return name, created


def backup(root=ROOT, *, expected_paths=None):
    locations = _locations(root)
    src, dest, _ = locations
    if expected_paths is not None and (str(src), str(dest)) != expected_paths:
        raise ValueError("路径已发生变化，请重新预览计划")
    record = _scan(root, src)
    name, created = _snapshot(root, src, dest, record)
    return dict(_status(root, locations), **_stats(record), name=name, created=created,
                message="已创建并核验备份。" if created else "相同备份已核验，未重复复制。")


def _recover(root, target, parent, name, record):
    # 只在新建的空目录中写入，最后封存。中断时保留备份及目标现场，禁止覆盖重试。
    target.mkdir(parents=True, exist_ok=False)
    for sub in SOURCES:
        (target / sub).mkdir()
        disk._tree(parent / name / sub, target / sub)
    with (target / "SHA256SUMS").open("xb") as out:
        out.write(record["manifest"])
    if _scan(root, target)["digest"] != record["digest"]:
        raise ValueError("恢复后指纹不符。请保留备份，检查磁盘后换新目录重试")


def restore(root=ROOT, *, name="", dest=None, apply=False):
    src, parent, _ = _locations(root)
    target = src if dest is None else _outside(dest, root)
    if target != src:
        _separate(src, target)
        _separate(parent, target)
    if target.exists():
        raise ValueError("恢复目标已存在，不会覆盖。请先移走旧目录或用 --dest 指定全新目录")
    name = name or _latest(parent)
    record = _checked(root, parent, name)
    if apply:
        _recover(root, target, parent, name, record)
    return dict(**_stats(record), name=name, path=str(target), backup_path=str(parent), applied=apply,
                message="已恢复并校验，未改动备份和路径配置。" if apply else "恢复预览通过，尚未写入。")


def migrate(root=ROOT, *, apply=False):
    src, parent, custom = _locations(root)
    legacy = disk._path(root / "local")
    record = _scan(root, legacy, False)
    existing = src.exists()
    if existing and _scan(root, src)["digest"] != record["digest"]:
        raise ValueError("已有资料库与旧资料不同，已停止。不会合并或覆盖")
    if not apply:
        return dict(**_stats(record), path=str(src), backup_path=str(parent), applied=False,
                    message="迁移预览通过，将先生成备份，再恢复并校验资料库。旧目录保持原样。")
    name, created = _snapshot(root, legacy, parent, record, legacy=True)
    checked = _checked(root, parent, name)
    if not existing:
        _recover(root, src, parent, name, checked)
    if (_scan(root, legacy, False)["digest"] != record["digest"]
            or _scan(root, src)["digest"] != record["digest"]):
        raise ValueError("迁移期间资料有变动，请保留旧资料并核查")
    return dict(_status(root, (src, parent, custom)), **_stats(record), name=name, applied=True, created=created,
                message="迁移成功，旧资料、备份、独立库三方一致。旧资料未自动删除。")


def _settings(root, obj, save):
    locations = _locations(root, (obj.get("path"), obj.get("backup_path")))
    src, parent, custom = locations
    record = _scan(root, src)
    view = _status(root, locations)
    f = _config(root)
    before = f.read_bytes() if f.exists() else b""
    scope = [str(src), str(parent), custom, record["digest"], sha256(before).hexdigest()]
    token = sha256(json.dumps(scope).encode()).hexdigest()
    if not save:
        return dict(view, **_stats(record), token=token, message="目标资料已校验，尚未保存。")
    if obj.get("confirmed") is not True or token != obj.get("token"):
        raise ValueError("路径、配置或清单已变动，请重新预览并确认")
    if custom:
        f.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=f.parent, delete=False, mode="w", encoding="utf8") as t:
            json.dump(dict(path=str(src), backup_path=str(parent)), t, ensure_ascii=False, indent=2)
        try:
            os.replace(t.name, f)
        finally:
            Path(t.name).unlink(missing_ok=True)
    elif f.exists():
        f.unlink()
    return dict(view, **_stats(record), message="路径已保存，旧资料保留在原处。")


def handle(action, obj, root):
    if obj.get("demo") is not False:
        raise ValueError("原始资料库仅在个人研究模式可用")
    if action == "vault.status":
        return status(root)
    if action == "vault.verify":
        return verify(root)
    if action == "vault.checkbackup":
        return checkbackup(root)
    if action == "vault.backup" and obj.get("confirmed") is True:
        return backup(root, expected_paths=(obj.get("path"), obj.get("backup_path")))
    if action in ("vault.preview", "vault.configure"):
        return _settings(root, obj, action == "vault.configure")
    raise ValueError("请确认备份或检查资料库操作")


def open_images(root=ROOT):
    state = status(root)
    if state["state"] == "legacy":
        folder = root / "local"
        _scan(root, folder, False)
        print(state["message"])
    else:
        folder = Path(verify(root)["path"])
    if not webbrowser.open((folder / "source-media/index.html").as_uri()):
        raise ValueError("请在文件管理器中打开资料库下 source-media/index.html")


def _print(result):
    for key, label in [("message", "状态"), ("path", "资料库"), ("backup_path", "备份目录"),
                       ("name", "所选备份"), ("latest", "最近备份"), ("digest", "清单 SHA-256")]:
        if result.get(key):
            print(label, result[key])
    if result["files"]:
        print("文件 {files} 个，{bytes} 字节，图片 {images} 张，图文 {pages} 页，快照内 {documents} 份。".format(**result))


def main():
    from tools.python_runtime import require_supported
    require_supported()
    parser = argparse.ArgumentParser(description=__doc__, color=False, suggest_on_error=True)
    parser.add_argument("--version", action="version", version="zettaranc-research " + (ROOT / "VERSION").read_text("utf8").strip())
    sub = parser.add_subparsers(dest="action", required=True)
    for command in ("status", "verify", "open", "backup", "checkbackup", "migrate", "restore"):
        p = sub.add_parser(command)
        if command in ("restore", "checkbackup"):
            p.add_argument("--name", default="", help="备份目录名，默认最近一份")
        if command == "restore":
            p.add_argument("--dest", type=Path, help="另存到全新绝对路径")
        if command in ("migrate", "restore", "backup"):
            group = p.add_mutually_exclusive_group()
            group.add_argument("--apply", action="store_true", help="实际写入")
            group.add_argument("--ask", action="store_true", help="预览后询问")
    args = parser.parse_args()
    if args.action == "open":
        open_images()
        return
    if args.action == "checkbackup":
        _print(checkbackup(name=args.name))
        return
    if args.action in ("status", "verify"):
        _print(status() if args.action == "status" else verify())
        return
    def execute(write):
        if args.action == "migrate":
            return migrate(apply=write)
        if args.action == "restore":
            return restore(name=args.name, dest=args.dest, apply=write)
        return backup() if write else dict(verify(), message="备份预览通过，尚未写入。")
    if args.apply:
        _print(execute(True))
        return
    preview = execute(False)
    _print(preview)
    if args.ask and input("备份未加密。确认按上述路径操作请输入 Y，其他键取消 > ").strip().upper() == "Y":
        if preview != execute(False):
            raise ValueError("预览后资料或路径有变，请重新核对")
        _print(execute(True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError, RecursionError) as error:
        sys.exit(f"操作未完成。{error}\n请检查目录和备份，详见 docs/source-archive.md。")
