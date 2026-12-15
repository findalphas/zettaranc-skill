"""对本地增量整批停用、恢复或纠错。默认只预览，不改写原稿和公开资料。"""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time

from note_ledger import ROOT, check_root, commit_time, digest, read_batches, replay, text, utc
from views import dataset

LABELS = {"disable": "停用", "restore": "恢复", "correct": "更正"}
FIELDS = {"action", "batch", "replacement", "reason", "utc", "previous"}


def _transition(inactive, batches, action, batch, replacement):
    """对同一批次重复执行、引用停用稿或撤回有效替代稿时均停止。"""
    if not isinstance(action, str) or action not in LABELS:
        raise ValueError("未知的批次操作")
    if not isinstance(batch, str) or batch not in batches:
        raise ValueError("找不到该本地批次，不能改动公开基础库")
    if action != "correct" and replacement is not None:
        raise ValueError("仅纠错可指定替代批次")
    if action == "restore":
        if batch not in inactive:
            raise ValueError("该批次已生效")
        del inactive[batch]
        return
    if batch in inactive:
        raise ValueError("该批次已停用")
    if batch in inactive.values():
        parents = "、".join(k for k, v in inactive.items() if v == batch)
        raise ValueError("该批次是有效替代稿，请先核查并恢复原批次 " + parents)
    if action == "correct":
        if (not isinstance(replacement, str) or replacement == batch
                or replacement not in batches or replacement in inactive):
            raise ValueError("请指定已导入且有效的另一批更正稿")
    inactive[batch] = replacement


def _encode(events):
    return (json.dumps({"schema": 1, "events": events}, ensure_ascii=False,
                       sort_keys=True, indent=2) + "\n").encode("utf8")


def history(root, rows, *, at=None):
    """回放本地操作链。完整性校验不代替备份或第三方签名。"""
    folder = root / "_versions"
    if not os.path.lexists(folder):
        return [], {}
    check_root(folder)
    file = folder / "history.json"
    if (not folder.is_dir() or file.is_symlink() or not file.is_file()
            or set(folder.iterdir()) != {file}):
        raise ValueError("批次操作记录目录异常，请从备份核查")
    raw = file.read_bytes()
    obj = json.loads(raw)
    events = obj.get("events") if isinstance(obj, dict) else None
    if not isinstance(events, list) or not events or raw != _encode(events):
        raise ValueError("批次操作记录格式或版本异常")
    imported = {r["path"].parent.name:r["imported_at"] for r in rows}
    batches = set(imported)
    inactive = {}
    previous = None
    previous_time = ""
    selected = []
    asof = {}
    limit = utc(at) if at is not None else None
    for event in events:
        if not isinstance(event, dict) or set(event) != FIELDS | {"id"}:
            raise ValueError("批次操作字段不符")
        if (event["previous"] != previous or
                event["id"] != digest({k: event[k] for k in FIELDS})):
            raise ValueError("批次操作记录指纹不符")
        text(event["reason"])
        moment = utc(event["utc"])
        if previous_time > moment:
            raise ValueError("批次操作时间倒序，请检查原始日志")
        _transition(inactive, batches, event["action"], event["batch"], event["replacement"])
        for batch in (event["batch"], event["replacement"]):
            if batch and imported[batch] and moment < imported[batch]:
                raise ValueError("版本操作早于批次采纳时间")
        if limit is not None and moment <= limit:
            selected.append(event)
            _transition(asof, batches, event["action"], event["batch"], event["replacement"])
        previous_time = moment
        previous = event["id"]
    return (events, inactive) if limit is None else (selected, asof)


def _validate(rows, inactive):
    # 只使用生效版重建整张观点关系表，检查 prior 引用、主题、日期和环。
    active = [r for r in rows if r["path"].parent.name not in inactive]
    try:
        dataset(active)
    except ValueError as err:
        raise ValueError("操作会破坏观点依赖，请先核对关联批次。" + str(err)) from err


def status(root=ROOT):
    """列出所有批次，包括停用原稿的编号和操作历史。"""
    root = Path(root)
    rows = read_batches(root)
    events, inactive = history(root, rows)
    _validate(rows, inactive)
    groups = {}
    for row in rows:
        info = groups.setdefault(row["path"].parent.name,
                                 dict(versions=[], imported_at=row["imported_at"],
                                      index_sha256=row["index_sha256"]))
        info["versions"].append(row["key"])
    batches = [dict(batch=k, active=k not in inactive, replacement=inactive.get(k),
                    versions=sorted(groups[k]["versions"]), imported_at=groups[k]["imported_at"],
                    index_sha256=groups[k]["index_sha256"]) for k in sorted(groups)]
    return {"batches": batches, "events": events}


def _save(root, events):
    folder = root / "_versions"
    with tempfile.TemporaryDirectory(dir=root.parent, prefix=".versions-") as tmp:
        stage = Path(tmp) / "journal"
        stage.mkdir()
        file = stage / "history.json"
        with file.open("xb") as out:
            out.write(_encode(events))
            out.flush()
            os.fsync(out.fileno())
        for attempt in range(5):
            try:
                if len(events) == 1:
                    stage.rename(folder)
                else:
                    file.replace(folder / file.name)
                break
            except PermissionError:
                if (len(events) == 1 and folder.exists()) or attempt == 4:
                    raise
                time.sleep(.05 * (attempt + 1))


def change(action, batch, reason, *, replacement=None, root=ROOT, apply=False):
    """停用整批并保留原件。恢复时解除替代关系，更正版仍可单独使用。"""
    root = Path(root)
    check_root(root)
    reason = text(reason)

    def run():
        rows = read_batches(root)
        events, inactive = history(root, rows)
        batches = {r["path"].parent.name for r in rows}
        _transition(inactive, batches, action, batch, replacement)
        _validate(rows, inactive)
        versions = [r["key"] for r in rows if r["path"].parent.name == batch]
        result = dict(action=action, batch=batch, replacement=replacement, reason=reason)
        if apply:
            event = dict(result, previous=events[-1]["id"] if events else None,
                         utc=commit_time(rows, events))
            event["id"] = digest(event)
            _save(root, events + [event])
            result.update(event)
        return dict(result, written=apply, versions=versions)

    if not apply:
        return run()
    if not root.is_dir():
        raise ValueError("还没有已导入的本地批次")
    # 与 update.py 共用写入锁，取得锁后再读取当前内容和依赖。
    lock = root.parent / ".import-lock"
    try:
        lock.mkdir()
    except FileExistsError as err:
        raise ValueError("已有导入或版本操作进行中，请先核查 .import-lock") from err
    try:
        return run()
    finally:
        lock.rmdir()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["list", *LABELS])
    p.add_argument("batch", nargs="?")
    p.add_argument("--replacement", help="已导入的有效更正批次")
    p.add_argument("--reason", help="单行操作原因")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--at", help="仅限 list。按含时区 ISO 时间还原本地采纳状态")
    a = p.parse_args()
    try:
        if a.action == "list":
            if a.batch or a.replacement or a.reason or a.apply:
                p.error("list 只接受 --at 和 --json")
            result = replay(a.at)[1] if a.at is not None else status()
        else:
            if a.at is not None:
                p.error("--at 仅限 list 使用")
            if not a.batch or not a.reason:
                p.error("请指定本地批次号并填写 --reason")
            result = change(a.action, a.batch, a.reason, replacement=a.replacement, apply=a.apply)
    except (ValueError, KeyError, TypeError, OSError) as err:
        p.error(str(err))

    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif a.at is not None:
        print("采纳截点", result["at"], "仅复原版本状态，资料日须另行核对")
        for field, label in (("included","生效"),("disabled","停用"),("excluded_undated","采纳时间待核"),
                             ("excluded_dependency","前项不可证实")):
            print(label, len(result[field]), *result[field])
    elif a.action == "list":
        print("本地增量批次", len(result["batches"]), "操作记录", len(result["events"]))
        for b in result["batches"]:
            print(b["batch"], "生效" if b["active"] else "停用", b["imported_at"] or "采纳时间待核", *b["versions"],
                  "替代稿 " + b["replacement"] if b["replacement"] else "")
        for e in result["events"]:
            print(e["utc"], LABELS[e["action"]], e["batch"], e["replacement"] or "", e["reason"])
    else:
        print("已写入" if a.apply else "预览，未写入", LABELS[a.action], a.batch,
              a.replacement or "", "涉及版本", *result["versions"], "原因", result["reason"])


if __name__ == "__main__":
    main()
