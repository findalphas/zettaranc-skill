"""离线备份 local。按内容与目录结构核验，恢复到全新路径，不合并也不覆盖。"""
import argparse
from contextlib import nullcontext
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import time
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
BUSY = {".running", ".reviewing", ".import-lock"}


def _stat(path):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("目录和文件不得使用链接或重解析点")
    if not stat.S_ISDIR(info.st_mode) and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise ValueError("只允许普通文件和目录，不能含特殊文件或硬链接")
    return info


def _path(raw):
    p = Path(raw).absolute()
    if ".." in p.parts or str(p).startswith(("//", "\\\\")):
        raise ValueError("请使用本机路径，不使用上级跳转或网络共享")
    for part in (*reversed(p.parents), p):
        if part.name.casefold().rstrip(" .") in {".git", ".gitmodules"}:
            raise ValueError("备份与恢复路径不得涉及 Git 元数据")
        if os.path.lexists(part):
            _stat(part)
    return p


def _external(raw, root):
    p = _path(raw)
    if (root == p or root in p.parents or p in root.parents
            or any(os.path.lexists(d/".git") for d in (p,*p.parents))):
        raise ValueError("自定义目录请放在仓库之外的独立本机位置")
    return p


def _stamp():
    return datetime.now(timezone.utc).strftime("local-%Y%m%dT%H%M%S%fZ-") + uuid4().hex[:12]


def _tree(folder, dest=None):
    """只从文件系统枚举复制对象，绝不把清单中的文本拼成目的路径。"""
    _path(folder)
    if not folder.is_dir():
        raise ValueError("找不到要校验的资料目录")
    hashes = {}
    def visit(parent):
        for p in parent.iterdir():
            name = p.name.casefold()
            if (name.rstrip(" .") in {".git", ".gitmodules"} or "\\" in name or ":" in name
                    or name.endswith((" ", "."))):
                raise ValueError("发现 Git 元数据或不可移植的文件名，未写入")
            if name in BUSY or name.endswith(".lock") or name.startswith((".stage-", ".sync-", ".versions-")):
                raise ValueError("资料可能正在写入，请先等任务结束或核实遗留锁")
            info = _stat(p)
            key = p.relative_to(folder).as_posix()
            if stat.S_ISDIR(info.st_mode):
                hashes[key] = None
                if dest is not None:
                    (dest/key).mkdir()
                visit(p)
                continue
            checksum = sha256()
            with p.open("rb") as src, ((dest/key).open("xb") if dest is not None else nullcontext()) as out:
                if not os.path.samestat(info, os.fstat(src.fileno())):
                    raise ValueError("资料在读取前已更换，请稍后重试")
                for block in iter(lambda:src.read(1024*1024), b""):
                    checksum.update(block)
                    if out is not None:
                        out.write(block)
            final = _stat(p)
            if not os.path.samestat(info, final) or (info.st_size,info.st_mtime_ns)!=(final.st_size,final.st_mtime_ns):
                raise ValueError("资料正在变化，请暂停写入后重试")
            hashes[key] = checksum.hexdigest()
    visit(folder)
    return hashes


def _manifest(items):
    raw = json.dumps(dict(schema=1,files=items),sort_keys=True,ensure_ascii=False,indent=2)
    return (raw + "\n").encode("utf8")


def _checked(bundle):
    if not bundle.is_dir() or {p.name for p in bundle.iterdir()}!={"files","manifest.json"}:
        raise ValueError("备份结构不完整")
    file = bundle/"manifest.json"
    _stat(file)
    items = _tree(bundle/"files")
    if _manifest(items)!=file.read_bytes():
        raise ValueError("SHA-256 或目录清单不符，未恢复")
    return items


def _publish(stage, target):
    # Windows 文件索引可能短暂占用刚写出的目录。已有目标一律停止。
    for i in range(5):
        if os.path.lexists(_path(target)):
            raise ValueError("目标已经存在，请选择全新目录")
        try:
            stage.rename(target)
            return
        except PermissionError:
            if i == 4:
                raise
            time.sleep(.05*(i+1))


def backup(root=ROOT, out=None):
    root = _path(root)
    src = _path(root/"local")
    if not src.exists():
        return None
    parent = _external(out,root) if out else _path(root/"private"/"backups")
    parent.mkdir(parents=True,exist_ok=True)
    target = parent/_stamp()
    with tempfile.TemporaryDirectory(dir=parent,prefix=".writing-") as tmp:
        stage = Path(tmp)/"bundle"
        (stage/"files").mkdir(parents=True)
        items = _tree(src,stage/"files")
        (stage/"manifest.json").write_bytes(_manifest(items))
        _checked(stage)
        if items!=_tree(src):
            raise ValueError("备份期间资料发生变化，请暂停写入后重试")
        _publish(stage,target)
    return target


def latest(root=ROOT):
    parent = _path(root/"private"/"backups")
    candidates = [d for d in parent.iterdir() if re.fullmatch(r"local-\d{8}T\d{12}Z-[0-9a-f]{12}",d.name)] if parent.is_dir() else []
    if not candidates:
        raise ValueError("默认目录没有备份，可指定其他备份目录")
    return max(candidates,key=lambda d:d.name)


def recover(bundle, *, root=ROOT, dest=None, apply=False, confirm=False, verify=False):
    root = _path(root)
    bundle = _path(bundle)
    if root/"private"/"backups" not in bundle.parents:
        _external(bundle, root)
    items = _checked(bundle)
    print("校验通过",bundle,"\n文件数",sum(v is not None for v in items.values()),
          "\n清单 SHA-256",sha256(_manifest(items)).hexdigest())
    if verify:
        return
    local = root/"local"
    target = (_external(dest,root) if dest else _path(root/"private"/"recovered"/_stamp())
              if os.path.lexists(local) else local)
    if bundle in target.parents or os.path.lexists(target):
        raise ValueError("请指定备份以外的全新目录，已有内容不会覆盖")
    print("恢复目标",target)
    if not apply and not (confirm and input("确认写入该新目录？输入 Y 确认，其他键取消　").strip().upper()=="Y"):
        print("未写入。命令行确认后可加 --apply")
        return target
    parent = _path(root/"private") if target==local else _path(target.parent)
    parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent,prefix=".restoring-") as tmp:
        stage = Path(tmp)/"restored"
        stage.mkdir()
        if _tree(bundle/"files",stage)!=items or _tree(stage)!=items or _checked(bundle)!=items:
            raise ValueError("恢复期间备份发生变化，请重新校验")
        _publish(stage,target)
    print("已恢复",target)
    return target


def main(argv=None):
    if sys.version_info[:2] < (3, 14):
        raise SystemExit("备份与恢复需要 Python 3.14 或更高版本。")
    parser = argparse.ArgumentParser(description=__doc__, color=False, suggest_on_error=True)
    commands = parser.add_subparsers(dest="action",required=True)
    commands.add_parser("backup").add_argument("--out",type=Path,help="仓库以外的备份父目录")
    restore = commands.add_parser("restore")
    restore.add_argument("--to",type=Path,help="仓库以外的新目录")
    mode = restore.add_mutually_exclusive_group()
    mode.add_argument("--apply",action="store_true")
    mode.add_argument("--confirm",action="store_true")
    for command in (restore,commands.add_parser("verify")):
        command.add_argument("bundle",type=Path,nargs="?",help="不填时选择默认目录最新备份")
    a = parser.parse_args(argv)
    try:
        if a.action=="backup":
            dest=backup(out=a.out)
            print("备份已校验，含私人资料，请妥善保管" if dest else "未找到 local，暂无资料需要备份",dest or "")
        elif a.action=="verify":
            recover(a.bundle or latest(),verify=True)
        else:
            recover(a.bundle or latest(),dest=a.to,apply=a.apply,confirm=a.confirm)
        return 0
    except (OSError,ValueError,EOFError) as exc:
        print("操作未完成",str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
