"""本机决策日志。锁内追加并核验整条链，备份仅需 local/journal。"""
from contextlib import contextmanager
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time

from quality import digest, encoded
from quality_engine import _check, _instant


MAX_EVENTS = 100
MAX_PAYLOAD = 256 * 1024
MAX_BYTES = 2 * 1024 * 1024
FIELDS = {"id", "seq", "kind", "recorded", "payload", "previous", "sha256"}


def check_id(uid):
    _check(isinstance(uid, str) and re.fullmatch("[A-Z][A-Z0-9-]{0,39}", uid)
           and not re.fullmatch("CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", uid),
           "日志编号请用大写字母开头，限 40 位大写字母、数字或短横线，避开设备保留名")
    return uid


def _body(uid, seq, kind, recorded, payload, previous):
    check_id(uid)
    _check(type(seq) is int and 1 <= seq <= MAX_EVENTS, "日志序号无效或超过 100 条")
    _check((seq == 1 and kind == "decision" and previous == "")
           or (seq > 1 and kind in ("review", "proposal") and isinstance(previous, str)
               and re.fullmatch("[a-f0-9]{64}", previous)), "首笔须登记判断，之后只可追加复盘或提案")
    _instant(recorded)
    _check(isinstance(payload, dict), "日志内容须为 JSON 对象")
    try:
        raw = encoded(payload)
        _check(len(raw) <= MAX_PAYLOAD, "单次内容不得超过 256 KiB")
        clean = json.loads(raw)
        _check(clean == payload, "日志内容必须使用标准 JSON 字段和类型")
    except (TypeError, RecursionError, UnicodeError):
        raise ValueError("请检查日志内容的字段类型、编码与嵌套深度") from None
    return dict(id=uid, seq=seq, kind=kind, recorded=recorded, payload=clean, previous=previous)


def event(uid, seq, kind, recorded, payload, previous):
    """只构造内存记录。持久化时一律由 append 重新取得本机时间。"""
    row = _body(uid, seq, kind, recorded, payload, previous)
    return dict(row, sha256=digest(row))


def _pack(uid, events):
    raw = encoded(dict(schema=1, id=uid, count=len(events), head=events[-1]["sha256"], events=events))
    _check(len(raw) <= MAX_BYTES, "同一编号的完整日志不能超过 2 MiB")
    return raw


def validate(uid, events):
    check_id(uid)
    _check(isinstance(events, list) and 1 <= len(events) <= MAX_EVENTS, "每份日志须有 1 至 100 条记录")
    previous, last = "", None
    for seq, row in enumerate(events, 1):
        _check(isinstance(row, dict) and set(row) == FIELDS and row["id"] == uid
               and type(row["seq"]) is int and row["seq"] == seq and row["previous"] == previous,
               "日志编号、字段或前后顺序不符")
        body = _body(uid, seq, row["kind"], row["recorded"], row["payload"], previous)
        stamp = _instant(row["recorded"])
        _check(last is None or last < stamp, "登记时刻未严格递增，请核对系统时间后重试")
        previous, last = digest(body), stamp
        _check(row["sha256"] == previous, "日志记录指纹不符")
    _pack(uid, events)
    return events


def _inspect(path, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    _check(not stat.S_ISLNK(info.st_mode)
           and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
           "日志路径不允许链接或重解析点")
    ok = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    _check(ok, "日志路径类型错误，不能含硬链接或特殊文件")
    return info


def _folder(root, area="local", create=False):
    path = Path(root).absolute()
    _check(".." not in path.parts and not str(path).startswith(("//", "\\\\"))
           and path.resolve() == path and _inspect(path, True), "请使用本机项目目录")
    for part in (area, "journal"):
        path = path / part
        if _inspect(path, True) is None and create:
            path.mkdir(mode=0o700, exist_ok=True)
            _inspect(path, True)
    return path


def ids(root):
    base = _folder(root)
    if not base.exists():
        return []
    names = []
    for path in base.iterdir():
        _inspect(path)
        if path.name.casefold() in {".ds_store", "desktop.ini", "thumbs.db"}:
            continue
        _check(path.suffix == ".json", "日志目录中有格式未知的文件，请核对备份")
        names.append(check_id(path.stem))
    return sorted(names)


def _same(info, current):
    _check(info is not None and current is not None and os.path.samestat(info, current)
           and (info.st_size, info.st_mtime_ns) == (current.st_size, current.st_mtime_ns),
           "日志文件已变化，请重新加载")


def read(root, uid):
    path = _folder(root) / (check_id(uid) + ".json")
    info = _inspect(path)
    if info is None:
        return []
    _check(info.st_size <= MAX_BYTES, "日志文件超过 2 MiB，请核对备份")
    with path.open("rb") as stream:
        _same(info, os.fstat(stream.fileno()))
        raw = stream.read(MAX_BYTES + 1)
    _same(info, _inspect(path))
    try:
        events = validate(uid, json.loads(raw)["events"])
        # 独立保存条数与链头。逐字节核对也会拒绝重复键、尾部截断与异物。
        _check(raw == _pack(uid, events), "日志头或原始文件不符")
        return events
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(f"日志 {uid} 完整性检查失败，请保留原件并核对备份") from None


@contextmanager
def _guard(root):
    """非阻塞系统锁。进程中断后自动释放，锁文件留在备份源以外。"""
    base = _folder(root, "private", create=True)
    path = base / "append.lock"
    _inspect(path)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        _same(_inspect(path), os.fstat(fd))
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                raise ValueError("另一进程正在写入决策日志，请稍后重新预览") from None
            raise
        yield base
    finally:
        os.close(fd)


def _commit(root, base, uid, events):
    path = _folder(root, create=True) / (uid + ".json")
    raw = _pack(uid, events)
    out = tempfile.NamedTemporaryFile(dir=base, delete=False)
    stage = Path(out.name)
    try:
        with out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        # Windows 读取者可能短暂持有旧版句柄。原件不先删除，失败可重试。
        for attempt in range(5):
            _check(read(root, uid) == events[:-1], "日志已变化，请重新预览")
            _inspect(stage)
            try:
                os.replace(stage, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.025 * (attempt + 1))
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        stage.unlink(missing_ok=True)


def append(root, uid, expected, kind, payload):
    """比对预览时的链头后追加。业务字段与提案规则由调用方校验。"""
    check_id(uid)
    with _guard(root) as base:
        events = read(root, uid)
        head = events[-1]["sha256"] if events else ""
        _check(expected == head, "日志已变化，请重新预览后再确认")
        stamp = datetime.now(timezone.utc).isoformat()
        row = event(uid, len(events) + 1, kind, stamp, payload, head)
        # 预览与提交之间系统时钟可能调整，按锁内实际登记时间再次核对。
        field = {"decision": "decided", "review": "reviewed", "proposal": "proposed"}[kind]
        if field in row["payload"]:
            _check(_instant(row["payload"][field]) <= _instant(stamp), "事项时刻晚于登记，请核对系统时间后重试")
        events.append(row)
        validate(uid, events)
        _commit(root, base, uid, events)
        return events
