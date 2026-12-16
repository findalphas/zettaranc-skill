"""先封存判断与证据，再逐次登记执行差异、结果与实验提案。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from casebook import VERSION, check
import journal_model as model
from journal_report import render
import journal_store as store
from portfolio import unique
import quality
import quality_engine as qe


DEMO = Path(__file__).resolve().parents[1] / "data/journal-demo.json"
EXAMPLE = "FAIL-01"
WRITE = {"id", "kind", "payload", "expected"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _parse(text, limit):
    check(isinstance(text, str) and 0 < len(text.encode()) <= limit, "日志输入过大或为空，请检查原文件")
    try:
        return json.loads(text.lstrip("\ufeff"), object_pairs_hook=unique,
                          parse_constant=lambda value: (_ for _ in ()).throw(ValueError("数值无效")))
    except (ValueError, RecursionError) as exc:
        raise ValueError("日志 JSON 内容无效或字段重复") from exc


def _examples():
    doc = _parse(DEMO.read_text("utf8"), store.MAX_BYTES)
    check(set(doc) == {"schema", "logs"} and doc["schema"] == "journal-demo-1", "演示文件格式错误")
    return doc["logs"]


def _read(root, uid, examples=None):
    store.check_id(uid)
    if examples is None:
        rows = store.read(root, uid)
    else:
        check(uid in examples, "找不到该演示编号")
        rows = store.validate(uid, examples[uid])
    model.validate_events(rows, examples is not None)
    return rows


def _cut(at, demo):
    if at == "":
        return "", None if demo else qe._instant(_now())
    limit = qe._instant(at)
    if not demo:
        # 不让尚未发生的写入改变今天导出的报告。
        now = _now()
        if limit > qe._instant(now):
            return now, qe._instant(now)
    return at, limit


def _visible(rows, limit):
    return rows if limit is None else [r for r in rows if qe._instant(r["recorded"]) <= limit]


def _query(args, fields):
    check(isinstance(args, dict) and type(args.get("demo")) is bool and set(args) <= fields | {"demo"},
          "请明确模拟或个人模式，并核对查询字段")
    return args["demo"]


def listing(root, args):
    demo = _query(args, {"at"})
    at, limit = _cut(args.get("at", ""), demo)
    examples = _examples() if demo else None
    items, errors = [], []
    for uid in (examples if demo else store.ids(root)):
        try:
            events = _visible(_read(root, uid, examples), limit)
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
            if demo:
                raise
            errors.append(dict(id=uid, message="原件无法通过核验，未计入统计，请保留原件并核对备份"))
            continue
        if events:
            items.append(model.item(events, demo))
    items.sort(key=lambda x: (qe._instant(x["updated"]), x["id"]), reverse=True)
    return dict(items=items, summary=model.summary(items), errors=errors, at=at)


def run(root, args):
    demo = _query(args, {"id", "at"})
    uid = store.check_id(args.get("id", EXAMPLE if demo else ""))
    at, limit = _cut(args.get("at", ""), demo)
    rows = _visible(_read(root, uid, _examples() if demo else None), limit)
    check(rows, "此截点找不到已登记的判断，请核对编号和回看时刻")
    at = at or rows[-1]["recorded"]
    day = qe._instant(at).astimezone(qe.BEIJING).date().isoformat()
    info = model.item(rows, demo)
    result = dict(schema="journal-1", version=VERSION, demo=demo, id=uid, at=at, day=day, head=info["head"],
                  events=rows, item=info, warnings=model.limitations(info))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


def verify_report(root, report):
    check(isinstance(report, dict) and report.get("schema") == "journal-1" and report.get("version") == VERSION
          and report.get("at") and report.get("id") and type(report.get("demo")) is bool,
          "请用导出时的程序版本和日志原始 JSON 复核")
    result = run(root, {k: report[k] for k in ("id", "demo", "at")})
    check(quality.encoded(report) == quality.encoded(result), "报告与对应时刻的日志不符，请核对版本、原件与备份")
    return dict(verified=True, **{k: result[k] for k in ("id", "day", "head", "fingerprint")})


def preview(root, args):
    check(not _query(args, WRITE) and set(args) == WRITE | {"demo"}, "模拟只读。个人写入须含编号、类型、原内容及前一指纹")
    uid, kind, expected = args["id"], args["kind"], args["expected"]
    prior = _read(root, uid)
    check(expected == (prior[-1]["sha256"] if prior else ""), "记录已变化，请刷新最新日志并重新预览")
    now = _now()
    payload = model.prepare(root, kind, args["payload"], prior, now)
    pending = store.event(uid, len(prior) + 1, kind, now, payload, expected)
    rows = store.validate(uid, prior + [pending])
    info = model.item(rows, False)
    token = quality.digest([args, payload, info["mode"]])
    return dict(payload=payload, token=token, warnings=model.limitations(info))


def save(root, args):
    check(isinstance(args, dict) and args.get("confirmed") is True and isinstance(args.get("token"), str),
          "请先核对预览并明确确认保存")
    obj = {k: v for k, v in args.items() if k not in ("confirmed", "token")}
    result = preview(root, obj)
    check(args["token"] == result["token"], "输入或证据有变化，请重新预览后确认")
    rows = store.append(root, obj["id"], obj["expected"], obj["kind"], result["payload"])
    return dict(id=obj["id"], head=rows[-1]["sha256"], seq=len(rows))


def handle(action, obj, root):
    if action == "journal.list":
        return listing(root, obj)
    if action == "journal.run":
        r = run(root, obj)
        return dict(r, json_text=quality.encoded(r).decode())
    if action == "journal.verify":
        demo = _query(obj, {"report_text"})
        r = _parse(obj.get("report_text"), 6 * 1024 * 1024)
        check(isinstance(r, dict) and r.get("demo") is demo, "请切换到原报告的模拟或个人研究模式")
        return verify_report(root, r)
    if action == "journal.preview":
        return preview(root, obj)
    if action == "journal.save":
        return save(root, obj)
    raise ValueError("未知日志操作，仅支持查看及确认追加")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "show"):
        reader = commands.add_parser(action, help="列出判断与状态" if action == "list" else "还原某条判断")
        reader.add_argument("--demo", action="store_true", help="使用只读演示")
        reader.add_argument("--at", default="", help="登记截止，ISO 时间须含时区")
        if action == "show":
            reader.add_argument("--id", help="日志编号，演示默认 FAIL-01")
            reader.add_argument("--format", choices=["md", "json"], default="json")
            reader.add_argument("--out", type=Path, help="仅新建，不覆盖")
    for action in ("preview", "save", "verify"):
        writer = commands.add_parser(action, help={"preview": "预览新记录", "save": "确认追加", "verify": "复核原始报告"}[action])
        writer.add_argument("file", type=Path, help="本机 UTF-8 JSON")
        if action == "save":
            writer.add_argument("--token", required=True, help="本次预览指纹")
            writer.add_argument("--confirm", action="store_true", help="明确确认写入")
    args = parser.parse_args(argv)
    try:
        if args.action in ("list", "show"):
            obj = dict(demo=args.demo, at=args.at)
            if args.action == "list":
                result = listing(quality.ROOT, obj)
            else:
                if args.id is not None:
                    obj["id"] = args.id
                result = run(quality.ROOT, obj)
        else:
            size = 16 * 1024 * 1024
            check(args.file.is_file() and args.file.stat().st_size <= size, "请选择 16 MiB 内的 JSON 文件")
            data = _parse(args.file.read_text("utf-8-sig"), size)
            if args.action == "verify":
                result = verify_report(quality.ROOT, data)
            else:
                check(isinstance(data, dict) and set(data) == WRITE, "输入只接受 id、kind、payload、expected")
                obj = dict(data, demo=False)
                if args.action == "save":
                    result = save(quality.ROOT, dict(obj, token=args.token, confirmed=args.confirm))
                else:
                    result = preview(quality.ROOT, obj)
        raw = result["markdown"].encode() if getattr(args, "format", "") == "md" else quality.encoded(result)
        if getattr(args, "out", None):
            target = args.out.resolve()
            for area in ("local", "private"):
                protected = (quality.ROOT / area / "journal").resolve()
                check(target != protected and protected not in target.parents, "报告请另存到日志原件目录外")
            with args.out.open("xb") as f:
                f.write(raw)
            print("已保存", args.out)
        else:
            print(raw.decode())
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
