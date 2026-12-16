"""前瞻模拟账本。一次提交冻结一批日终判断、会话表和新增日线，按登记时刻核验与回放。"""
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import tempfile

from journal_store import _inspect, _same
from quotes import UTC, digest, instant

SCHEMA = "paper-1"
LIMIT = 64 * 1024 * 1024


def check(ok, error):
    if not ok:
        raise ValueError(error)


def ledger(root):
    base = Path(root).absolute()
    check(".." not in base.parts and not str(base).startswith(("//", "\\\\"))
          and base.resolve() == base, "模拟账本请使用无链接的本机目录")
    for d in (base, *base.parents):
        check(d.name.lower() != ".git", "账本路径不允许涉及 Git 元数据")
        _inspect(d, True)
    return base / "paper.json"


def _encode(chain):
    doc = dict(schema=SCHEMA, count=len(chain), head=chain[-1]["sha256"], events=chain)
    raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
    check(len(raw) <= LIMIT, "模拟账本超过 64 MiB，请核实备份并分期保存")
    return raw


def read(path):
    info = _inspect(path)
    if info is None:
        return []
    check(info.st_size <= LIMIT, "模拟账本超出上限")
    with path.open("rb") as f:
        _same(info, os.fstat(f.fileno()))
        raw = f.read(LIMIT + 1)
    _same(info, _inspect(path))
    try:
        events = json.loads(raw)["events"]
        check(isinstance(events, list) and events and _encode(events) == raw, "格式无效")
        prev = ""
        last = None
        for seq, event in enumerate(events, 1):
            body = {k: event[k] for k in ("seq", "recorded", "previous", "payload")}
            now = instant(body["recorded"])
            check((last is None or now > last) and seq == event["seq"] and prev == event["previous"]
                  and len(event) == 5 and event["sha256"] == digest(body), "顺序或校验值无效")
            prev, last = event["sha256"], now
        return events
    except (KeyError, IndexError, AttributeError, ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError("模拟账本内容或指纹异常，已停止读写，请对照备份及上次导出的链头") from None


def now():
    return datetime.now(UTC)


@contextmanager
def writing(path):
    base = path.parent
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    check(ledger(base).parent == path.parent and path.name in ("paper.json", "approval.json"), "账本路径异常")
    token = base/".running"
    try:
        token.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError("另一任务正在更新模拟账本，请稍后重试或检查遗留锁") from None
    try:
        yield
    finally:
        token.rmdir()


def extend(chain, payload, stamp):
    check(not chain or instant(chain[-1]["recorded"]) < stamp, "登记时间必须递增，请核对本机时钟")
    event = dict(seq=len(chain)+1, recorded=stamp.isoformat(),
                 previous=chain[-1]["sha256"] if chain else "", payload=payload)
    return chain + [dict(event, sha256=digest(event))]


def commit(path, chain):
    raw = _encode(chain)
    stage = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".stage-", delete=False)
    tmp = Path(stage.name)
    try:
        with stage:
            stage.write(raw)
            stage.flush()
            os.fsync(stage.fileno())
        check(read(path) == chain[:-1], "账本发生变化，请重新加载")
        _inspect(tmp)
        os.replace(tmp, path)
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)
