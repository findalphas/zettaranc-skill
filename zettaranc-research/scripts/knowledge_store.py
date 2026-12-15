"""本机扫描归档与人工复核。公开基础资料只读，未核实内容不参与研究。"""
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path

from lookup import data, date
from note_ledger import ROOT as UPDATES, check_root, digest, text
import update
from knowledge_report import browser_report


HOME = data.parent.parent / "local" / "knowledge"
FILES = ("report.md", "report.html", "result.json", "snapshot.json", "links.json", "review.json")


def read(path):
    return json.loads(path.read_bytes())


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()


def ensure(path):
    check_root(path)
    if path.is_symlink():
        raise ValueError("不支持链接目录")
    path.mkdir(exist_ok=True, parents=True)


@contextmanager
def exclusive(root):
    ensure(root)
    lock = root / ".running"
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError("上次操作尚未结束，请核实 .running") from exc
    try:
        yield
    finally:
        lock.rmdir()


def history(root):
    """按顺序校验归档，不能跨过缺号或篡改的历史继续推进。"""
    folder = root/"runs"
    check_root(folder)
    if not folder.exists():
        return []
    runs = []
    previous = None
    for entry in sorted(folder.iterdir()):
        check_root(entry)
        number = len(runs) + 1
        if not re.fullmatch(r"\d{6}-[0-9a-f]{16}", entry.name) or not entry.is_dir():
            raise ValueError("异常的归档目录")
        if {p.name for p in entry.iterdir()} != set(FILES) | {"digest"}:
            raise ValueError("归档文件清单有变化，请核对备份")
        if any(p.is_symlink() or not p.is_file() for p in entry.iterdir()):
            raise ValueError("归档内只能包含普通文件")
        checks = {f:sha256((entry/f).read_bytes()).hexdigest() for f in FILES}
        key = digest([previous, checks])
        if entry.name != f"{number:06d}-{key[:16]}" or (entry/"digest").read_text("ascii") != key:
            raise ValueError("更新日志或指纹已变化，请恢复原始归档")
        runs.append(entry)
        previous = key
    return runs


def save(root, runs, result, snapshot, links, markdown):
    # 审核模板不含自动生成的正文。编辑副本时必须明确写出讨论日和出处。
    templates = [dict(candidate=r["id"], source=r["url"], published=r["published"],
                      date=None, author="", title=r["title"], text="", changes=[], reason="", action="")
                 for r in result["items"]]
    files = {"result.json": encode(result), "snapshot.json": encode(snapshot),
             "report.html": browser_report(result).encode(),
             "links.json": encode(links), "report.md": markdown.encode("utf8"),
             "review.json": encode(templates)}
    previous = (runs[-1]/"digest").read_text("ascii") if runs else None
    key = digest([previous, {name:sha256(raw).hexdigest() for name, raw in files.items()}])
    folder = root/"runs"
    ensure(folder)
    final = folder / f"{len(runs)+1:06d}-{key[:16]}"
    with tempfile.TemporaryDirectory(dir=root, prefix=".sync-") as tmp:
        stage = Path(tmp)/"run"
        stage.mkdir()
        for name, raw in files.items():
            (stage/name).write_bytes(raw)
        (stage/"digest").write_text(key, "ascii")
        for i in range(5):
            try:
                stage.rename(final)
                break
            except PermissionError:
                if i == 4 or final.exists():
                    raise
                time.sleep(.05*(i+1))
    return final


def decisions(root):
    folder = root/"decisions"
    check_root(folder)
    result = {}
    if folder.exists():
        for f in sorted(folder.glob("*.json")):
            if f.is_symlink():
                raise ValueError("审核记录不能是链接")
            obj = read(f)
            if f.name != obj["candidate"]+".json" or obj["digest"] != digest(
                    {k:v for k,v in obj.items() if k!="digest"}):
                raise ValueError("审核记录校验失败")
            result[obj["candidate"]] = obj
    return result


def review(root, doc, *, apply=False, expect=None, updates=UPDATES):
    """每次处理一条人工决定，发布到既有本地增量账本，未确认前只预览。"""
    if root.name == "demo":
        raise ValueError("模拟线索不允许导入")
    if not isinstance(doc, dict) or doc.get("action") not in ("accept", "reject"):
        raise ValueError("请提供单条审核对象并选择 accept 或 reject")
    key = doc["candidate"]
    with exclusive(root):
        runs = history(root)
        intent = root/".reviewing"
        fingerprint = digest(doc)
        if intent.is_symlink() or (intent.exists() and intent.read_text("ascii") != fingerprint):
            raise ValueError("上次审核尚未结束，请用上次的审核单继续，避免入库和记录不一致")
        committed = decisions(root).get(key)
        if committed:
            # 决定已原子落盘、清理标记前被中断，只允许同一份审核单完成收尾。
            if intent.exists() and committed["expect"] == fingerprint:
                if apply:
                    if expect != fingerprint:
                        raise ValueError("请使用原审核单和预览指纹完成收尾")
                    intent.unlink()
                return committed
            raise ValueError("已经处理过该候选，请查版本记录")
        snapshot = read(runs[-1]/"snapshot.json") if runs else {}
        if not isinstance(key, str) or not any(v["candidate"]==key for v in snapshot.get("seen",{}).values()):
            raise ValueError("候选不存在或已有更新版本")
        for run in reversed(runs):
            row = next((r for r in read(run/"result.json")["items"] if r["id"]==key), None)
            if row:
                break
        if not row or row["url"]!=doc["source"] or snapshot["seen"][row["url"]]["candidate"]!=key:
            raise ValueError("来源发生变化，请重新查看最新候选")
        reason = text(doc["reason"])
        decision = dict(candidate=key, source=row["url"], reason=reason, action=doc["action"],
                        run=run.name, expect=fingerprint)
        if apply and expect != fingerprint:
            raise ValueError("请先预览，使用相同内容及预览得到的 --expect")
        target = root/"decisions"/(key+".json")
        if apply:
            ensure(target.parent)
            if os.path.lexists(target):
                raise ValueError("审核记录已存在")
        block = []
        if doc["action"] == "accept":
            if not doc.get("published") or not doc.get("date") or not doc.get("text"):
                raise ValueError("需核实讨论日期、资料日期并填写原创摘要")
            if date(doc["published"]) > datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d"):
                raise ValueError("不可导入未来资料")
            obj = {k:doc[k] for k in ("date","published","source","title","author","text","changes")}
            obj["kind"] = "web"
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp)/"review.note.json"
                file.write_bytes(encode(obj))
                info, block = update.plan(file,root=updates)
                item = info["items"][0]
                decision.update(batch=info["batch"], version=item.get("version"), status=item["status"])
                if not block:
                    if item["status"] != "版本已存在":
                        raise ValueError("未写入，请复核已有版本与重复证据 " + item["status"])
                    # 入库后写审核记录时若中断，可用同一份审核单恢复关联。
                    decision["batch"] = next(r["path"].parent.name for r in update.records(updates)
                                             if r["key"] == item["version"])
        if apply:
            decision["utc"] = datetime.now(timezone.utc).isoformat()
            decision["digest"] = digest(decision)
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                file = Path(tmp)/"decision"
                file.write_bytes(encode(decision))
                if not intent.exists():
                    with intent.open("x", encoding="ascii") as stream:
                        stream.write(fingerprint)
                if block:
                    update.apply((info,block), root=updates)
                os.replace(file, target)
                intent.unlink()
        return decision
