"""按冻结计划核对买点和未触发对照，跟踪样本外净超额变化。"""
from collections import Counter
from datetime import datetime
from pathlib import Path

from benchmark_report import FIELDS, ResearchReport
from casebook import VERSION, check
import monitor_data
from monitor_report import render
from monitor_stats import summarize
from monitor_windows import evaluate, HORIZONS
import quality
import quality_engine as qe
import trading_calendar
from valuation import select_version


DEMO = Path(__file__).resolve().parents[1] / "data/monitor-demo.json"
DAY, AT = "2026-06-12", "2026-06-12T23:00:00+08:00"
INPUTS = FIELDS - {"benchmark"}
READING = (
    ("20250420", "L120", "反例 · 分散持仓仍可能大幅回撤"),
    ("20250511", "L86", "回测区间与结构行情"),
    ("20250706", "L92", "特定市场节奏下的买点表现"),
    ("20250105", "L153", "反例 · 形态突破失败与实际结果不同"),
    ("20251008", "L71", "盈亏比与胜率的取舍"),
    ("20251221", "L3", "事先确定交易节奏和执行方式"),
)


def _registration(root, revision, plan, records, demo):
    # 只看所选版本及其祖先。本机时间只能提供内部核对，不能证明外部数据的真实性。
    if demo:
        return dict(mode="demo", registered="", late=[])
    first = monitor_data.receipts(root, revision, {plan["id"]})[plan["id"]]
    registered = first[plan["sha256"]]
    recorded = qe._instant(registered)
    frozen = qe._instant(plan["known"]) <= recorded and monitor_data.before_start(plan, recorded)
    late = []
    for r in records:
        if r["kind"] != "observation":
            continue
        stamp = first[r["sha256"]]
        market = monitor_data.market_of(r["symbol"])
        local = qe.event_local(market, stamp)
        if local.date().isoformat() != r["date"] or qe._instant(stamp) < qe._instant(r["known"]):
            late.append(dict(sha256=r["sha256"], imported=stamp, rule=r["rule"], market=market))
    return dict(mode="prospective" if frozen else "replay", registered=registered, late=late)


def _guard(groups, registration, warnings):
    if registration["mode"] == "demo":
        warnings.append("虚构教学演练，预警只演示算法，不能当作历史业绩或实际买卖依据。")
        return
    replay = registration["mode"] == "replay"
    if replay:
        warnings.append("计划未在可用时刻至样本外开始前完成本机登记，只作回放，停发衰减预警。")
    affected = {(r["rule"], r["market"]) for r in registration["late"]}
    if affected:
        warnings.append(f"有 {len(registration['late'])} 条观察未在当日可用后及时入库，相关规则和市场只供回放。")
    for g in groups:
        if replay or (g["rule"], g["market"]) in affected:
            why = "计划登记时间不合要求" if replay else "同规则同市场存在事后补录或提前登记"
            g.update(state="insufficient", reason=why + "，仅列回放统计。" + (
                g["reason"] if g["state"] == "insufficient" else ""))


def _summary(windows, groups):
    points = [r for r in windows if r["horizon"] == HORIZONS[0]]
    observed = sum(r["triggered"] is not None for r in points)
    counts = Counter(r["status"] for r in windows)
    return dict(expected=len(points), observed=observed, coverage=observed / len(points) if points else None,
                alerts=sum(g["state"] == "alert" for g in groups),
                counts={k: counts[k] for k in ("ok", "pending", "missing", "absent", "purged", "overlap", "calendar")},
                failures=sum(r["status"] == "ok" and r["triggered"] and r["excess"] <= 0 for r in windows))


def run(root, args):
    check(isinstance(args, dict) and set(args) <= INPUTS, "监测查询包含未识别字段，不能临时改动计划")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "请先在数据质量中心预览并保存完整监测计划")
    demo, strict = args["demo"], args.get("strict", False)
    uid = args.get("q", "WATCH" if demo else "")
    check(isinstance(uid, str) and uid.strip(), "请填写监测计划编号")
    uid = uid.strip()
    now = datetime.now(quality.BEIJING)
    day = args.get("day") or (DAY if demo else now.date().isoformat())
    qe._day(day)
    at = args.get("at") or (now.isoformat() if not demo and not args.get("day") else day + "T23:00:00+08:00")
    limit = qe._instant(at)
    snap = qe.snapshot(quality.checked(dataset), day, at, strict)

    def select(rows):
        return [r for r in rows if r["kind"] in qe.MONITOR_KINDS and r["id"] == uid]

    records, evidence = select(snap["records"]), select(snap["history"])
    plan = next((r for r in records if r["kind"] == "monitor"), None)
    check(plan, "截点内没有可见监测计划，请核对编号、日期、可用与采集时刻")
    windows = evaluate(plan, records, day, at)
    groups = summarize(plan, windows)
    warnings = []
    registration = _registration(root, revision, plan, records, demo)
    _guard(groups, registration, warnings)
    summary = _summary(windows, groups)
    if not windows:
        warnings.append("尚未到第一个可核对的抽样收盘时刻。")
    if not demo and any("模拟" in r["source"] or "虚构" in r["source"] for r in evidence):
        warnings.append("所选批次含模拟资料，请勿用作真实表现证明。")
    if any(not r.get("license") for r in evidence):
        warnings.append("部分记录缺使用范围，请先核实授权。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > limit for r in evidence):
        warnings.append("有记录在截止时尚未采集或缺采集时刻，请用严格模式对照。")
    if imported and qe._instant(imported) > limit:
        warnings.append("当前批次晚于可用截止入库，可另设入库截止核实当时本机版本。")
    if any(r["version"] > 1 for r in records):
        warnings.append("采用可见的最新日线修订，旧版保留在证据中。")
    warnings += ["触发和环境来自导入记录。净超额不为正也保留，同日未触发组可用于反查共同变化。",
                 "区间假设不同时间块独立，未校正多组比较和反复查看。预警只供复查，不能自动调参。"]
    reading = [] if strict else [dict(note=n, anchor=a, topic=t) for n, a, t in READING
                                 if n < min(day, limit.astimezone(quality.BEIJING).date().isoformat()).replace("-", "")]
    cal = trading_calendar.identity()
    result = dict(schema="monitor-1", version=VERSION, demo=demo, monitor=uid, day=day, at=at, strict=strict,
                  revision=revision, vintage=args.get("vintage", ""), imported=imported, calendar=cal,
                  plan=plan, plan_hash=plan["sha256"], registration=registration, windows=windows,
                  groups=groups, summary=summary, reading=reading, evidence=evidence,
                  evidence_hash=quality.digest(evidence), warnings=warnings)
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    check(len(quality.encoded(result)) <= 6 * 1024 * 1024, "监测报告超过复核上限 6 MiB，请拆分计划或缩短明细说明")
    return result


class MonitorReport(ResearchReport):
    def add_query(self, parser):
        parser.add_argument("--q", help="监测计划编号，模拟使用 WATCH")
        parser.add_argument("--day", help="最后可见的交易所当地日期 YYYY-MM-DD")

    def query(self, report):
        check(INPUTS - {"q"} <= report.keys() and report.get("revision") and report.get("monitor"),
              "报告缺少计划编号、查询条件或资料版本")
        return dict({k: report[k] for k in INPUTS - {"q"}}, q=report["monitor"])


_report = MonitorReport("monitor", DEMO, run, __doc__)
verify_report = _report.verify_report
handle = _report.handle
main = _report.main


if __name__ == "__main__":
    main()
