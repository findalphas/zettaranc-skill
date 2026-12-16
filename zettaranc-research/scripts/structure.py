"""市场结构与资金行为。核对当时的广度、领涨、资金与量价，逐日比较四种可推翻的假设。"""
from datetime import date, datetime, timedelta
from pathlib import Path

from benchmark_report import BenchmarkReport, FIELDS
from casebook import VERSION, check
import quality
import quality_engine as qe
import structure_market as market_engine
import structure_phase
from structure_report import render
from valuation import select_version


DEMO = Path(__file__).resolve().parents[1] / "data/structure-demo.json"
DAY, AT = "2026-06-12", "2026-06-13T06:00:00+08:00"
READING = (
    ("20250216", "L54", "突破放量与后续延续"),
    ("20250302", "L39", "领涨与跟涨的回撤差异"),
    ("20250316", "L64", "建仓与假突破的不同解释"),
    ("20250413", "L141", "放量滞涨后的两种方向"),
    ("20250420", "L126", "缺乏确认时如何区分洗盘与出货"),
    ("20250629", "L49", "用筹码区间判断支撑的局限"),
)


def _reading(day, limit, strict):
    """提问线索与行情证据分开。单篇上线时刻不明，严格回看不列入。"""
    if strict:
        return []
    before = min(day, limit.astimezone(quality.BEIJING).date().isoformat()).replace("-", "")
    return [dict(note=note, anchor=anchor, topic=topic) for note, anchor, topic in READING if note < before]


def _cutoff(local_day, market):
    if market == "US" and local_day < date.max:
        return (local_day + timedelta(days=1)).isoformat() + "T06:00:00+08:00"
    return local_day.isoformat() + "T23:59:59+08:00"


def _select(view, args):
    demo = args["demo"]
    query = args.get("q", "PEAK.US" if demo else "")
    check(isinstance(query, str) and 0 < len(query.strip()) <= 100, "请填写股票代码、名称或稳定编号")
    identity = qe.resolve(view, query.strip())
    check(identity["asset"] == "stock", "目标须为股票，ETF 可放在基准栏")
    other = args.get("benchmark", "MKT.US" if demo else "")
    check(isinstance(other, str) and len(other) <= 100, "基准请填同市场 ETF 或留空")
    benchmark = qe.resolve(view, other.strip()) if other.strip() else None
    if benchmark:
        check(benchmark["asset"] == "etf" and identity["market"] == benchmark["market"],
              "请选择同一市场的 ETF 作为观察池基准")
    active = [qe._symbol(r["symbol"])[0] for r in qe._latest(view, "identity").values() if r["state"] == "listed"]
    for obj in (identity, benchmark):
        if obj and obj["state"] == "listed":
            check(active.count(qe._symbol(obj["symbol"])[0]) == 1, "同一代码有多个在市身份，先核对稳定编号")
    return identity, benchmark


def _asof(history, day, at, strict):
    """history 已按公开时刻升序，重选各自然键的旧版，不引用之后才可见的修订。"""
    point = qe._instant(at)
    selected = {}
    for r in history:
        if r["date"] > day or qe._instant(r["known"]) > point:
            continue
        if strict and (not r.get("collected") or qe._instant(r["collected"]) > point):
            continue
        selected[qe._key(r)] = r
    return list(selected.values())


def _point(day, at, market, bars, phase):
    m = phase["metrics"]
    last = bars[-1] if bars else {}
    return dict(date=day, at=at, stage=phase["stage"], pattern=phase["pattern"], summary=phase["summary"],
                close=last.get("close"), net_flow=last.get("net_flow"), volume_ratio=m["volume_ratio"],
                chip_shift=m["chip_shift"], support=m["support"], resistance=m["resistance"],
                breadth=market["breadth"], sector_excess=market["sector_excess"], excess=market["excess"],
                etf_flow=market["etf_flow"], pool_day=market["pool_day"], covered=market["covered"],
                total=market["total"])


def _replay(view, identity, benchmark, day, at, strict):
    # 当日使用用户指定的可见时刻，历史按各自晚间截点重选。交易日历缺失时不强行补齐。
    newest = market_engine.Frame(view["records"], identity, benchmark, day)
    sessions = list(reversed(newest.days[:7])) or [day]
    relevant = [r for r in view["history"] if r["kind"] in
                ("identity", "calendar", "bar", "tape", "action", "universe", "flow")]
    path, chosen, notes = [], set(), []
    cutoff = qe._instant(at)
    for d in sessions:
        instant = _cutoff(date.fromisoformat(d), identity["market"])
        if d == day or qe._instant(instant) > cutoff:
            instant = at
        rows = view["records"] if d == day else _asof(relevant, d, instant, strict)
        market, bars, context, used = market_engine.analyze(rows, identity, benchmark, d)
        # 早期样本、行情及基准身份只在各自可见的区间参与计算。
        for row in rows:
            if row["kind"] in ("identity", "calendar", "bar", "tape", "action", "universe", "flow") and qe._key(row) in used:
                chosen.add(row["sha256"])
        phase = structure_phase.analyze(bars, context)
        metrics = phase["metrics"]
        if metrics.get("anchor_date") and path:
            prior = path[-1]
            expected, level = (("放量突破", "resistance") if phase["pattern"] == "假突破"
                               else ("缩量回踩", "support"))
            if (prior["date"] != metrics["anchor_date"] or prior["pattern"] != expected or
                    prior[level] != metrics["anchor_price"]):
                msg = (f"{d} 按现版重算为{phase['pattern']}，但前一截点的形态或观察位不一致。"
                       "请核查缺报、修订和复权口径，不能声称当时已触发这一演变。")
                phase = structure_phase.analyze(bars, context, use_prior=False)
                phase.update(stage="待辨", pattern="前版待核", summary=msg)
                phase["warnings"].append(msg)
                notes.append(msg)
            elif phase["pattern"] == "洗盘转弱" and prior["stage"] != "洗盘":
                phase["pattern"] = "回踩转弱"
                phase["summary"] = phase["summary"].replace("洗盘转弱", "回踩转弱")
                phase["warnings"].append("此前只有回踩形态，缺少洗盘佐证，不能事后追认。")
        path.append(_point(d, instant, market, bars, phase))
    # 对真正使用过的自然键，保留截至该次使用时刻的全部前版，排除之后才披露的无关资料。
    last_known = {qe._key(r): qe._instant(r["known"]) for r in relevant if r["sha256"] in chosen}
    evidence = [r for r in relevant if qe._key(r) in last_known and qe._instant(r["known"]) <= last_known[qe._key(r)]]
    return market, bars, phase, path[-6:], evidence, notes


def run(root, args):
    check(isinstance(args, dict) and set(args) <= FIELDS, "结构查询包含未识别字段")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "请先在数据质量中心预览并保存个人资料的完整快照")
    demo = args["demo"]
    day = args.get("day") or (DAY if demo else datetime.now(quality.BEIJING).date().isoformat())
    local_day = qe._day(day)
    at = args.get("at")
    if not at:
        # 从稳定身份识别市场；只有选择默认截点时才推断美股的跨日收盘。
        at = _cutoff(local_day, "US")
        if not demo:
            provisional = qe.snapshot(dataset, day, at, args.get("strict", False))
            probe = qe.resolve(provisional, args.get("q", ""))
            at = _cutoff(local_day, probe["market"])
    limit = qe._instant(at)
    strict = args.get("strict", False)
    view = qe.snapshot(quality.checked(dataset), day, at, strict)
    identity, benchmark = _select(view, args)
    market, bars, phase, path, evidence, notes = _replay(view, identity, benchmark, day, at, strict)
    phase["reading"] = _reading(day, limit, strict)
    if demo or any("模拟" in r["source"] or "虚构" in r["source"] for r in evidence):
        notes.append("含虚构教学数据，样本、资金与阶段演变仅供练习。")
    if any(not r.get("license") for r in evidence):
        notes.append("部分资料未注明使用范围，请先核对授权。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > limit for r in evidence):
        notes.append("含当时未采集或采集时刻不明的资料，可切换严格模式核对。")
    if identity["state"] != "listed":
        notes.append("该证券已经退市，当前阶段待辨。")
    notes.append("样本广度只代表所选观察池。资金净额与 ETF 申赎分开核对，不相加，不推断交易者意图。")
    notes.append("逐日回看按各日当时可见资料重建，主图使用当前截点的修订，二者可能不同。")
    summary = [phase["summary"]]
    if market["total"]:
        summary.append(f"有可比日涨跌的股票占观察池 {market['covered']}/{market['total']}，"
                       f"上涨 {market['up']}、平盘 {market['flat']}、下跌 {market['down']}。{market['emotion']}。")
    if len(path) > 1:
        previous = path[-2]
        summary.append(f"上个交易日 {previous['date']} 为{previous['pattern']}，阶段假设为{previous['stage']}。")
    result = dict(schema="structure-1", version=VERSION, demo=demo, day=day, at=at, strict=strict,
                  revision=revision, vintage=args.get("vintage", ""), imported=imported,
                  identity=identity, benchmark=benchmark, market=market, bars=bars, phase=phase,
                  history=path, evidence=evidence, evidence_hash=quality.digest(evidence),
                  summary=summary, warnings=list(dict.fromkeys(notes)))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


_report = BenchmarkReport("structure", DEMO, run, __doc__)
verify_report = _report.verify_report
handle = _report.handle
main = _report.main


if __name__ == "__main__":
    main()
