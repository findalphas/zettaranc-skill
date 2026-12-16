"""按当时可见版本复核事件、市场预期和价格反应。离线只读，不写入交易信号。"""
import argparse
from datetime import datetime, date, timedelta
import json
from pathlib import Path

from casebook import VERSION, check
from portfolio import unique
import quality
import quality_engine as qe
from valuation import select_version
import event_analysis
from event_report import render


DEMO = Path(__file__).resolve().parents[1] / "data/events-demo.json"
DAY, AT = "2026-06-12", "2026-06-13T06:00:00+08:00"
FIELDS = {"demo", "q", "benchmark", "day", "at", "strict", "revision", "vintage"}


def _select(view, args):
    query = args.get("q", "NOVA.US" if args["demo"] else "")
    check(isinstance(query, str) and 0 < len(query.strip()) <= 100, "请填写目标证券代码、名称或稳定 ID")
    identity = qe.resolve(view, query.strip())
    default = "BASE.US" if args["demo"] and identity["id"] != "BENCH" else ""
    other = args.get("benchmark", default)
    check(isinstance(other, str) and len(other) <= 100, "基准请填证券代码、名称或稳定 ID，或留空")
    benchmark = qe.resolve(view, other.strip()) if other.strip() else None
    if benchmark:
        check(identity["id"] != benchmark["id"] and identity["market"] == benchmark["market"],
              "基准应为同一市场的另一只证券")
    active = [qe._symbol(r["symbol"])[0] for r in qe._latest(view, "identity").values() if r["state"] == "listed"]
    for security in (identity, benchmark):
        if security and security["state"] == "listed":
            check(active.count(qe._symbol(security["symbol"])[0]) == 1, "在市证券代码不唯一，请先核对身份")
    return identity, benchmark


def _scope(view, identity, benchmark, day, strict):
    """只读取所查证券的事件和预期。基准仅用于同市场的价格比较。"""
    ids = {identity["id"]}
    if benchmark:
        ids.add(benchmark["id"])

    def target(row):
        return row["kind"] in ("event", "expectation") and row["id"] == identity["id"]

    def market(row):
        return ((row["kind"] == "calendar" and row["market"] == identity["market"]) or
                (row["kind"] in ("bar", "identity") and row["id"] in ids))

    study = [r for r in view["history"] if target(r)]
    prices = [r for r in view["records"] if market(r)]
    items, pending = event_analysis.analyze(study, prices, identity, benchmark, day, strict)
    dates = {d for item in items for d in item["window"]["calendar_days"]}
    evidence = [r for r in view["history"] if target(r) or
                (market(r) and (r["kind"] == "identity" or r["date"] in dates))]
    return items, pending, evidence


def run(root, args):
    check(isinstance(args, dict) and set(args) <= FIELDS, "事件查询包含未识别字段")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "请先在数据质量中心预览并保存个人资料的完整快照")
    demo = args["demo"]
    day = args.get("day") or (DAY if demo else datetime.now(quality.BEIJING).date().isoformat())
    local_day = qe._day(day)
    default = day + "T23:59:59+08:00"
    if demo and local_day < date.max:
        default = (local_day + timedelta(days=1)).isoformat() + "T06:00:00+08:00"
    at = args.get("at") or default
    cutoff = qe._instant(at)
    strict = args.get("strict", False)
    view = qe.snapshot(quality.checked(dataset), day, at, strict)
    identity, benchmark = _select(view, args)
    items, pending, evidence = _scope(view, identity, benchmark, day, strict)
    counts = dict(events=len(items), reposts=sum(e["reposts"] for e in items),
                  revisions=sum(e["revisions"] for e in items),
                  comparable=sum(e["gap"] is not None and e["status"] != "withdrawn" for e in items),
                  withdrawn=sum(e["status"] == "withdrawn" for e in items),
                  reversals=sum(bool(e["reversals"]) for e in items))
    summary = [f"共 {len(items)} 项可查首发，另有 {counts['reposts']} 条转载、"
               f"{counts['revisions']} 次修订或撤回，按同一证券的事件编号归并。",
               f"有 {counts['comparable']} 项未撤回事件可核对首发预期差。"
               f"有 {counts['reversals']} 项事件的首日与后续端点分处基线两侧。"]
    warnings = []
    if demo or any("模拟" in r["source"] or "虚构" in r["source"] for r in evidence):
        warnings.append("含虚构教学数据，事件、证券、预期和行情仅供练习。")
    if not items:
        warnings.append("未见可核的正式首发，请检查资料日、可用截止、采集时间和导入版本。")
    if pending:
        warnings.append("部分编号仅有预期、转载或后续版本，缺可用首发，暂不计算预期差与价格反应。")
    if identity["state"] != "listed":
        warnings.append("目标证券当前已退市，仅核对已上市期间的价格。")
    if any(not row.get("license") for row in evidence):
        warnings.append("部分来源未注明使用范围，请核实资料授权。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > cutoff for r in evidence):
        warnings.append("含截止时尚未采集或采集时刻不明的记录。请用严格模式对照。")
    warnings.append("价格区间可能重叠，基准差为同期涨跌幅之差。首发前上涨、事后反转均不能证明因果或消息已被充分定价。")
    result = dict(schema="events-1", version=VERSION, demo=demo, day=day, at=at, strict=strict, revision=revision,
                  vintage=args.get("vintage", ""), imported=imported, identity=identity, benchmark=benchmark,
                  events=items, pending=pending, counts=counts, summary=summary, warnings=warnings,
                  evidence=evidence, evidence_hash=quality.digest(evidence))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


def verify_report(root, report):
    check(isinstance(report, dict) and report.get("schema") == "events-1" and report.get("version") == VERSION,
          "请使用原项目版本和事件 JSON 报告")
    check((FIELDS - {"q"}) <= report.keys() and report.get("revision") and isinstance(report.get("identity"), dict),
          "报告缺少查询条件或版本")
    benchmark = report["benchmark"]
    check(benchmark is None or (isinstance(benchmark, dict) and isinstance(benchmark.get("id"), str)), "基准身份缺失")
    args = {k: report[k] for k in FIELDS - {"q", "benchmark"}}
    args.update(q=report["identity"].get("id"), benchmark=benchmark["id"] if benchmark else "")
    result = run(root, args)
    check(quality.encoded(result) == quality.encoded(report), "复算与原报告不一致，请检查输入版本、条件和文件完整性")
    return dict(verified=True, fingerprint=result["fingerprint"], revision=result["revision"],
                id=result["identity"]["id"], day=result["day"])


def handle(action, obj, root):
    if action == "events.list":
        check(set(obj) <= {"demo", "vintage", "revision"}, "版本查询字段不正确")
        revision, _, versions, _ = select_version(root, obj, DEMO)
        return dict(revision=revision, revisions=versions)
    if action == "events.verify":
        raw = obj.get("report_text")
        check(isinstance(raw, str) and 0 < len(raw.encode()) <= 6 * 1024 * 1024, "请选择 6 MiB 内的事件 JSON")
        try:
            report = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=unique)
        except (ValueError, RecursionError) as exc:
            raise ValueError("事件 JSON 格式异常，请选择原文件") from exc
        check(type(obj.get("demo")) is bool and isinstance(report, dict) and report.get("demo") is obj["demo"],
              "请切换到原报告的模拟或个人研究模式")
        return verify_report(root, report)
    check(action == "events.run", "未知事件操作")
    result = run(root, obj)
    return dict(result, json_text=quality.encoded(result).decode("utf8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    parser.add_argument("--demo", action="store_true", help="使用内置虚构事件与行情")
    parser.add_argument("--q", help="证券代码、名称或稳定 ID")
    parser.add_argument("--benchmark", help="同市场基准，模拟默认 BASE.US，留空可只看标的")
    parser.add_argument("--day", help="交易所当地资料日 YYYY-MM-DD")
    parser.add_argument("--at", help="可见截止，含时区")
    parser.add_argument("--strict", action="store_true", help="限制实际采集时间，预期须在首发前采集")
    parser.add_argument("--revision", default="", help="资料完整版本指纹")
    parser.add_argument("--vintage", default="", help="本机整批入库截止，含时区")
    parser.add_argument("--verify", type=Path, help="按完整原始 JSON 复核")
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("--out", type=Path, help="另存新文件，不覆盖既有报告")
    a = parser.parse_args(argv)
    try:
        if a.verify:
            check(all(getattr(a, k) == parser.get_default(k) for k in vars(a) if k != "verify"),
                  "复核时只传 --verify 和报告路径")
            report = json.loads(a.verify.read_text("utf-8-sig"), object_pairs_hook=unique)
            print(quality.encoded(verify_report(quality.ROOT, report)).decode())
            return
        result = run(quality.ROOT, {k: v for k, v in vars(a).items() if k in FIELDS and v is not None})
        output = result["markdown"] if a.format == "md" else quality.encoded(result).decode()
        if a.out:
            with a.out.open("x", encoding="utf8", newline="\n") as f:
                f.write(output)
            print("已保存", a.out)
        else:
            print(output)
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
