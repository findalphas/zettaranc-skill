"""按生效日、资料可见时刻和本机版本复原数据。无网络访问，不修改研究信号。"""
import argparse
from collections import Counter
from datetime import datetime, date, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from casebook import VERSION, check
from portfolio import unique
from quality_engine import MONITOR_KINDS, NON_SECURITIES, PANEL_KINDS, _issues, validate, snapshot, resolve, lookthrough

ROOT = Path(__file__).resolve().parents[2]
BEIJING = timezone(timedelta(hours=8))
LIMIT = 2 * 1024 * 1024
DEMO = ROOT/"zettaranc-research/data/quality-demo.json"


def encoded(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def digest(obj):
    return sha256(encoded(obj)).hexdigest()


def parse(raw):
    check(len(raw) <= LIMIT, "数据文件不能超过 2 MiB")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def checked(obj):
    check(isinstance(obj, dict) and isinstance(obj.get("records"), list)
          and 0 < len(obj["records"]) <= 5000, "每个完整快照需要 1 至 5000 条记录")
    check(len(encoded(obj)) <= LIMIT, "文件超过 2 MiB")
    validate(obj)
    return obj


def _file(root, name):
    root = Path(root).resolve()
    path = root/"local"/"quality"/name
    check(path.resolve() == path and not path.is_symlink() and root in path.parents,
          "资料库不能通过链接或目录跳转访问")
    return path


def _revision(root, key):
    check(isinstance(key, str) and re.fullmatch(r"[a-f0-9]{64}", key), "数据版本编号无效")
    raw = _file(root, key+".json").read_bytes()
    check(sha256(raw).hexdigest() == key, "数据版本指纹校验失败，保留原件并查阅备份")
    return json.loads(raw, object_pairs_hook=unique)


def current(root):
    head = _file(root, "latest")
    return head.read_text("ascii").strip() if head.is_file() else ""


def load(root, revision="", vintage=None):
    key = current(root)
    versions, seen, selected, dataset = [], set(), "", None
    while key:
        check(key not in seen, "数据版本引用成环")
        seen.add(key)
        item = _revision(root, key)
        if vintage is None or datetime.fromisoformat(item["imported"]) <= vintage:
            versions.append(dict(revision=key, count=len(item["dataset"]["records"]), imported=item["imported"]))
            if not selected and (not revision or key == revision):
                selected, dataset = key, item["dataset"]
        key = item["parent"]
    check(not revision or selected, "未找到该历史版本，请检查编号与入库时刻")
    return selected, dataset, versions


def preview(root, dataset):
    checked(dataset)
    head = current(root)
    old = _revision(root, head)["dataset"]["records"] if head else []
    rows = dataset["records"]
    if any(r["kind"] in MONITOR_KINDS for r in rows):
        import monitor_data
        monitor_data.guard(root, head, rows)
    before, after = {digest(r) for r in old}, {digest(r) for r in rows}
    issues = []
    if before - after:
        issues.append("新快照未包含部分旧记录。查询旧版仍可复原，当前版将只使用本次完整文件。")
    for field, label in (("license", "使用范围"), ("collected", "采集时刻")):
        missing = sum(not r.get(field) for r in rows)
        if missing:
            issues.append(f"{missing} 条未注明{label}，请确认来源或补充字段")
    return dict(token=digest([head, dataset]), count=len(rows), counts=dict(Counter(r["kind"] for r in rows)),
                added=len(after-before), removed=len(before-after), issues=issues)


def save(root, dataset, token):
    lock = _file(root, ".import-lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        stream = lock.open("xb")
    except FileExistsError:
        raise ValueError("已有导入在进行。中断时请确认无人写入后再处理导入锁") from None
    try:
        stream.close()
        result = preview(root, dataset)
        check(token == result["token"], "文件或当前版本已变动，请重新预览")
        head = current(root)
        if result["added"] or result["removed"]:
            item = dict(parent=head, imported=datetime.now(timezone.utc).isoformat(), dataset=dataset)
            key = digest(item)
            with TemporaryDirectory(dir=lock.parent) as folder:
                raw = Path(folder)/"bundle"
                raw.write_bytes(encoded(item))
                raw.replace(_file(root, key+".json"))
                raw.write_text(key, encoding="ascii")
                raw.replace(_file(root, "latest"))
            head = key
        return dict(revision=head, count=result["count"])
    finally:
        lock.unlink()


def _moment(value):
    check(isinstance(value, str), "时刻须为含时区的 ISO 字符串")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(dt.tzinfo is not None, "时刻必须带时区")
    return dt


def inspect_dataset(dataset, day, at, q="", strict=False):
    check(isinstance(day, str) and date.fromisoformat(day).isoformat() == day, "生效日格式应为 YYYY-MM-DD")
    check(isinstance(q, str) and len(q) <= 100 and type(strict) is bool, "请检查关键词和核验模式")
    _moment(at)
    snap = snapshot(checked(dataset), day, at, strict=strict)
    visible = snap["records"]
    latest = {}
    for row in sorted(visible, key=lambda r: r["date"]):
        if row["kind"] == "identity":
            latest[row["id"]] = row
    panels = sorted({r["id"] for r in visible if r["kind"] in PANEL_KINDS})
    accounts = sorted({r["id"] for r in visible if r["kind"] == "account"})
    monitors = sorted({r["id"] for r in visible if r["kind"] == "monitor"})
    q = q.strip()
    monitor = q if q in monitors else ""
    if not q and not (panels or accounts or latest) and monitors:
        monitor = monitors[0]
    account = q if q in accounts else ""
    if not q and accounts and not panels:
        account = accounts[0]
    panel = q if q in panels else ""
    if not q and not latest and panels:
        panel = panels[0]
    identity = None
    if not (panel or account or monitor):
        check(not q or latest, "截点内找不到该证券、组合、监测计划或宏观面板，请核对编号与可见时刻")
        identity = resolve(snap, q) if q else next(iter(latest.values()), None)

    def wanted(r):
        if monitor:
            return r['kind'] in MONITOR_KINDS and r['id'] == monitor
        if account:
            return r["kind"] == "account" and r["id"] == account
        if panel:
            return r["kind"] in PANEL_KINDS and r["id"] == panel
        return identity and (r["market"] == identity["market"] if r["kind"] == "calendar" else r["id"] == identity["id"])

    records = [r for r in visible if wanted(r)]
    history = [r for r in snap["history"] if wanted(r)]
    # 面板之间不共享缺报与修订说明。证券仍在整个证券批次内诊断，保留成分依赖。
    if panel or account or monitor:
        issues = list(_issues(dict(records=records, history=history)))
    elif panels or accounts or monitors:
        securities = {key: [r for r in snap[key] if r["kind"] not in NON_SECURITIES]
                      for key in ("records", "history")}
        issues = list(_issues(securities))
    else:
        issues = list(snap["issues"])
    exposure = None
    if account:
        if records[-1]["date"] != day:
            issues.append("当前截点没有当日组合估值，最近一行只供对照")
        if any(r["statement"] is None for r in records):
            issues.append("部分估值日没有外部对账单，请核实现金和股数")
    elif panel:
        if not any(r["kind"] == "macro" for r in records):
            issues.append("当前面板缺可见的宏观观测值")
        if not any(r["kind"] == "exposure" for r in records):
            issues.append("当前面板缺可见的市场、风格与行业暴露表")
    elif monitor:
        if not any(r["kind"] == "observation" for r in records):
            issues.append("尚无可见观察记录，缺信号不能视作未触发")
        if not any(r["kind"] == "trackbar" for r in records):
            issues.append("监测尚无可用日线，不能核对相对表现")
    elif not identity:
        issues.append("截点内没有可核实的证券身份或宏观面板，请检查资料日期和采集时间")
    else:
        if identity["asset"] == "etf":
            exposure = lookthrough(snap, identity["id"])
            if not any(r["kind"] == "flow" for r in records):
                issues.append("未见申赎数据，不能按零净流入处理")
        if not any(r["kind"] == "calendar" and r["date"] == day for r in records):
            issues.append("快照缺少当日日历，请查交易日历。未按工作日推断开市")
        if not any(r["kind"] == "bar" for r in records):
            issues.append("当前截点无可见行情，不能据此计算信号")
    return dict(day=day, at=at, q=q or monitor or account or panel or (identity or {}).get("id",""), strict=strict,
                monitor=monitor, monitors=monitors, panel=panel, panels=panels, account=account, accounts=accounts,
                identity=identity, instruments=list(latest.values()), records=records, history=history,
                issues=list(dict.fromkeys(issues)), exposure=exposure,
                counts=dict(Counter(r["kind"] for r in visible)),
                fingerprint=digest([day, _moment(at).astimezone(timezone.utc).isoformat(), strict, records, history, exposure]))


def view(root, args):
    demo = args.get("demo", False)
    template = parse(DEMO.read_bytes())
    day = args.get("day") or ("2026-06-12" if demo else datetime.now(BEIJING).date().isoformat())
    at = args.get("at") or f"{day}T23:59:59+08:00"
    _moment(at)
    if demo:
        revision, dataset, versions = digest(template), template, []
    else:
        vintage = _moment(args["vintage"]) if args.get("vintage") else None
        revision, dataset, versions = load(root, args.get("revision", ""), vintage)
    meta = dict(revision=revision, revisions=versions)
    if dataset is None:
        return dict(**meta, day=day, at=at, q="", identity=None, instruments=[], monitor="", monitors=[], panel="", panels=[], account="", accounts=[], records=[], history=[],
                    exposure=None, counts={}, issues=["当前范围没有个人数据快照，请先预览并导入完整文件"])
    return dict(**meta, **inspect_dataset(dataset, day, at, args.get("q", ""), args.get("strict", False)))


def handle(action, obj, root):
    if action == "quality.view":
        return view(root, obj)
    check(obj.get("demo") is False, "模拟数据只读，请切换到个人研究")
    dataset = obj.get("dataset")
    if "dataset_text" in obj:
        check("dataset" not in obj and isinstance(obj["dataset_text"], str), "请只提供一个 JSON 文件")
        dataset = parse(obj["dataset_text"].encode())
    if action == "quality.preview":
        return preview(root, dataset)
    check(action == "quality.save" and obj.get("confirmed") is True, "请先预览并确认保存")
    return save(root, dataset, obj.get("token"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--demo", action="store_true")
    choice.add_argument("--file", type=Path, help="预览完整 JSON 数据文件")
    choice.add_argument("--revision", default="")
    parser.add_argument("--commit", help="传入预览 token，保存预览过的完整文件")
    parser.add_argument("--day")
    parser.add_argument("--at")
    parser.add_argument("--vintage", help="只加载本机此时已导入的版本")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--q", default="")
    options = parser.parse_args()
    try:
        if options.file:
            dataset = parse(options.file.read_bytes())
            result = save(ROOT, dataset, options.commit) if options.commit else preview(ROOT, dataset)
        else:
            check(not options.commit, "--commit 仅用于 --file")
            result = view(ROOT, vars(options))
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
