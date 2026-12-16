"""离线任务执行器。先持久化占位再回调，未知结果一律不自动重放。"""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time


class Retryable(Exception):
    """调用方确认本次没有产生副作用，可在窗口内重试。"""


class Blocked(Exception):
    """条件未具备，未产生副作用。修复后需显式恢复。"""


class Busy(ValueError):
    """另一个执行或配置写入正在进行。"""


KINDS = ("close", "knowledge", "update", "backup", "vault")
WINDOWS = ("early", "due", "missed", "rest", "calendar_unknown", "blocked")
FINAL = ("success", "failed", "missed", "rest")
STORED = (*FINAL, "blocked", "calendar_unknown", "running", "retry")
FIELDS = {"id", "kind", "date", "at", "status", "message", "attempt", "retry_at"}
UTC = timezone.utc
MAX_BYTES = 2 * 1024 * 1024
FILENAME = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})-([0-9a-f]{16})\.json")
SENSITIVE = re.compile(
    r"(?i)://|\\|[A-Z]:/|(?:^|[\s（(])/[a-z0-9_.-]|@|[<>]|"
    r"bearer\s|(?:api[_ -]?key|token|secret|password|cookie|凭据|密码|密钥)\s*[:=：]|"
    r"[A-Z0-9_-]{32,}|(?<!\d)1[3-9]\d{9}(?!\d)"
)


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _message(value, fallback):
    if (not isinstance(value, str) or not value.strip() or len(value) > 400
            or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value)):
        return fallback
    # 本机备份器生成的时间戳和随机后缀是查找副本的必要信息。
    redacted = re.sub(r"\blocal-[0-9]{8}T[0-9]{12}Z-[0-9a-f]{12}\b", "", value)
    if SENSITIVE.search(redacted):
        return fallback
    return value.strip()


def _instant(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
        _check(isinstance(dt, datetime) and dt.utcoffset() is not None, "请提供带时区的时刻")
        return dt.astimezone(UTC)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("自动化时刻无效或缺少时区") from exc


def _key(uid, day):
    _check(isinstance(uid, str) and re.fullmatch("[0-9a-f]{16}", uid), "自动化任务编号无效")
    _check(isinstance(day, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day),
           "自动化归属日期无效")
    date.fromisoformat(day)
    return f"{day}-{uid}.json"


def _inspect(path, *, directory):
    """拒绝链接、目录联接、特殊文件和多硬链接，避免日志或锁写入其他位置。"""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    _check(not stat.S_ISLNK(info.st_mode)
           and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
           "自动化目录和文件不得使用链接或重解析点")
    ok = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    _check(ok, "自动化目录或文件类型错误，不能使用硬链接")
    return info


def _folder(root, *parts, create=False):
    root = Path(root).absolute()
    _check(".." not in root.parts and root.resolve() == root and _inspect(root, directory=True),
           "自动化项目目录无效")
    target = root
    for part in parts:
        target = target / part
        if _inspect(target, directory=True) is None and create:
            target.mkdir(mode=0o700, exist_ok=True)
            _inspect(target, directory=True)
    return target


def _verify_open(path, fd):
    info = _inspect(path, directory=False)
    _check(info is not None and os.path.samestat(info, os.fstat(fd)), "自动化文件已更换，请重新检查")


@contextmanager
def guard(root):
    """全局非阻塞互斥，进程终止时由系统解锁。锁和写入中间文件放在备份源之外。"""
    path = _folder(root, "private", "automation", create=True) / "runner.lock"
    _inspect(path, directory=False)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        _verify_open(path, fd)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                raise Busy("有自动化任务或配置写入正在进行，请稍后重试") from None
            raise
        yield
    finally:
        os.close(fd)


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _events(path):
    info = _inspect(path, directory=False)
    if info is None:
        return []
    match = FILENAME.fullmatch(path.name)
    _check(match and info.st_size <= MAX_BYTES, "自动化日志文件名或大小异常")
    with path.open("rb") as stream:
        _verify_open(path, stream.fileno())
        raw = stream.read(MAX_BYTES + 1)
    try:
        doc = json.loads(raw)
        events = doc["events"]
        if (not isinstance(events, list) or not events
                or _encode(dict(events=events, sha256=sha256(_encode(events)).hexdigest())) != raw):
            raise ValueError
        day, uid = match.groups()
        for event in events:
            if (not isinstance(event, dict) or set(event) != FIELDS or event["date"] != day
                    or event["id"] != uid or event["kind"] not in KINDS
                    or event["kind"] != events[0]["kind"] or event["status"] not in STORED
                    or type(event["attempt"]) is not int or event["attempt"] < 0
                    or _message(event["message"], None) != event["message"] or not event["message"]
                    or not isinstance(event["retry_at"], str)):
                raise ValueError
            _instant(event["at"])
            if event["status"] == "retry":
                if _instant(event["retry_at"]) <= _instant(event["at"]):
                    raise ValueError
            elif event["retry_at"]:
                raise ValueError
        return events
    except (ValueError, KeyError, TypeError, RecursionError, UnicodeError):
        raise ValueError("自动化日志校验失败，请保留原文件并先核对备份，禁止自动重放") from None


def _commit(root, events):
    end = events[-1]
    dest = _folder(root, "local", "automation", "events", create=True) / _key(end["id"], end["date"])
    _check(_events(dest) == events[:-1], "自动化日志已变化，请核对上次执行结果")
    raw = _encode(dict(events=events, sha256=sha256(_encode(events)).hexdigest()))
    _check(len(raw) <= MAX_BYTES, "日志超过安全大小，暂停该任务")
    folder = _folder(root, "private", "automation")
    out = tempfile.NamedTemporaryFile("wb", dir=folder, delete=False)
    tmp = Path(out.name)
    try:
        with out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        # Windows 读取者可能短暂占用旧文件，不先删除已提交的占位记录。
        for attempt in range(5):
            try:
                _inspect(dest, directory=False)
                os.replace(tmp, dest)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(.025 * (attempt + 1))
        if os.name != "nt":
            fd = os.open(dest.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)
    return end


def last(root, job_id, day):
    """只读某个归属日的最终状态，未运行返回 None。"""
    path = _folder(root, "local", "automation", "events") / _key(job_id, day)
    history = _events(path)
    return history[-1] if history else None


def recent(root, limit=60):
    """按实际 UTC 时刻倒序，时刻相同则优先显示同一轮的执行结果。"""
    _check(type(limit) is int and limit >= 0, "日志数量须为非负整数")
    folder = _folder(root, "local", "automation", "events")
    if not limit or not folder.is_dir():
        return []
    rows = []
    for path in folder.iterdir():
        if FILENAME.fullmatch(path.name):
            for index, event in enumerate(_events(path)):
                rows.append((_instant(event["at"]), path.name, index, event))
    return [r[-1] for r in sorted(rows, reverse=True)[:limit]]


def run(root, job, slot, now, perform, *, still_active=None, resume=False):
    """只有确认未产生副作用的 Retryable 可自动再试。回调阻断需显式 resume。"""
    _check(isinstance(job, dict) and isinstance(slot, dict), "自动化任务或时间窗口无效")
    uid, kind, retries = job.get("id"), job.get("kind"), job.get("retries")
    day, status = slot.get("date"), slot.get("status")
    filename = _key(uid, day)
    _check(kind in KINDS and status in WINDOWS, "自动化任务或窗口类型无效")
    _check(type(retries) is int and 0 <= retries <= 3, "重试次数应为 0 至 3")
    _check(type(resume) is bool, "手动恢复开关无效")
    moment = _instant(now)
    end = _instant(slot["end"]) if slot.get("end") else None
    reason = _message(slot.get("reason"), "请核对触发时段、交易日历与任务条件")

    def event(state, message, attempt=0, retry=None):
        return dict(id=uid, kind=kind, date=day, at=moment.isoformat(), status=state,
                    message=message, attempt=attempt, retry_at=retry.isoformat() if retry else "")

    if status == "early":
        return event("early", reason)
    if status == "due" and end is None:
        status, reason = "blocked", "缺少触发窗口结束时刻，未运行"
    elif status == "due" and moment >= end:
        status, reason = "missed", "已过执行窗口，今日不再运行"
    try:
        with guard(root):
            if still_active is not None and not still_active(job, slot):
                return event("paused", "任务已停用或计划已变更，请重新预览")
            path = _folder(root, "local", "automation", "events") / filename
            events = _events(path)
            prev = events[-1] if events else None
            attempt = prev["attempt"] if prev else 0
            if prev:
                _check(prev["kind"] == kind, "此任务编号当日已用于另一种任务，请检查配置")
                if prev["status"] == "running":
                    return event("duplicate", "上次执行结果未确认，请核对本机输出，不自动重放", attempt)
                if prev["status"] in FINAL:
                    return event("duplicate", "当日已结束，不重复执行。上次记录为" + prev["message"][:160], attempt)
                if _instant(prev["at"]) > moment:
                    return event("waiting", "当前时刻早于已有记录，请检查系统时间", attempt)
            if status != "due":
                if prev and prev["status"] == status and prev["message"] == reason:
                    return prev
                return _commit(root, events + [event(status, reason, attempt)])

            # 期间临时缺表或缺凭据不得清空上次的等待时间与失败次数。
            delays = [e for e in events if e["status"] == "retry"]
            if delays:
                next_at = _instant(delays[-1]["retry_at"])
                if len(delays) > retries or next_at >= end:
                    return _commit(root, events + [event("failed", "重试次数或执行窗口不足", attempt)])
                if moment < next_at:
                    return event("waiting", "未到重试时刻", attempt, next_at)
            if not resume:
                for index in range(len(events) - 1, 0, -1):
                    if events[index-1]["status"] == "running":
                        if events[index]["status"] == "blocked":
                            return event("duplicate", "上次执行被阻断，请核实条件后手动恢复", attempt)
                        break
            attempt += 1
            events.append(event("running", "已登记执行，等待结果", attempt))
            _commit(root, events)
            try:
                message = perform(job, slot)
                outcome = event("success", _message(message, "执行完成"), attempt)
            except Blocked as exc:
                message = _message(exc.args[0] if exc.args else None, "执行条件不足，请核实后手动恢复")
                outcome = event("blocked", message, attempt)
            except Retryable as exc:
                message = _message(exc.args[0] if exc.args else None, "临时故障，请核对网络或数据服务")
                delay = len(delays)
                next_at = moment + timedelta(minutes=2 ** delay)
                if delay < retries and next_at < end:
                    outcome = event("retry", message, attempt, next_at)
                else:
                    suffix = "已达重试上限" if delay >= retries else "下次重试将超出执行窗口"
                    outcome = event("failed", message[:320] + "。" + suffix, attempt)
            except Exception:
                outcome = event("failed", "执行异常，结果待核。请检查本机输出，未自动重试", attempt)
            return _commit(root, events + [outcome])
    except Busy:
        return event("busy", "其他任务或配置正在处理，请稍后重试")
