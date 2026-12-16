"""按当时可见版本复核事件、市场预期和价格反应。离线只读，不写入交易信号。"""
from datetime import datetime, date, timedelta
from pathlib import Path

from casebook import VERSION, check
from benchmark_report import BenchmarkReport, FIELDS
import quality
import quality_engine as qe
from valuation import select_version
import event_analysis
from event_report import render


DEMO = Path(__file__).resolve().parents[1] / "data/events-demo.json"
DAY, AT = "2026-06-12", "2026-06-13T06:00:00+08:00"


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


_report = BenchmarkReport("events", DEMO, run, __doc__)
verify_report = _report.verify_report
handle = _report.handle
main = _report.main


if __name__ == "__main__":
    main()
