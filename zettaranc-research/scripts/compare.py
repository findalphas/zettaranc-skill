"""固定同一资料截面、基准、费用和风险预算，比较七个研究视角的依据、分歧与反证。"""
from collections import Counter
from datetime import datetime
from fractions import Fraction
from pathlib import Path
import re

from benchmark_report import FIELDS, ResearchReport
from casebook import VERSION, check
import compare_fundamental
import compare_methods
from compare_report import render
import compare_technical
import lookup
import quality
import quality_engine as qe
import trading_calendar
from valuation import select_version


DEMO = Path(__file__).resolve().parents[1] / "data/compare-demo.json"
DAY, AT = "2026-06-12", "2026-06-12T23:00:00+08:00"
PARAMETERS = {"cost_bps", "budget_bps", "stress_pct", "product"}
INPUTS = FIELDS | PARAMETERS | {"sector"}
PRODUCTS = ("DRAM", "HBM", "NAND", "未指定")


def _settings(args):
    cost, budget, stress = (args.get(k, default) for k, default in
                            (("cost_bps", 25), ("budget_bps", 100), ("stress_pct", 8)))
    check(type(cost) is int and 0 <= cost <= 1000, "往返成本须为 0 至 1000 个整数基点")
    check(type(budget) is int and 1 <= budget <= 10000, "共同风险预算须为 1 至 10000 个整数基点")
    qe._number(stress, "压力跌幅", positive=True)
    check(stress <= 100 and stress / 100 > 0, "压力跌幅须在 0 到 100 之间，不能为零")
    product = args.get("product", "DRAM")
    check(product in PRODUCTS, "产品须为 DRAM、HBM、NAND 或未指定")
    return dict(cost_bps=cost, budget_bps=budget, stress_pct=float(stress), product=product)


def _risk(settings):
    # 先按输入的十进制基点精确比较，避免 5% 加 25 基点在 525 基点边界被误判。
    cost, budget = settings["cost_bps"], settings["budget_bps"]
    stress = Fraction(str(settings["stress_pct"])) * 100
    loss = stress + cost
    return dict(cost=cost / 10000, budget=budget / 10000, stress=float(stress / 10000),
                loss=float(loss / 10000), ceiling=float(min(1, budget / loss)),
                at_ceiling=float(min(loss, budget) / 10000), full_over=loss > budget)


def _selection(view, args):
    def find(key, default, title):
        query = args.get(key, default if args["demo"] else "")
        check(isinstance(query, str) and len(query) <= 100, title + "请使用代码或稳定编号")
        if key == "sector" and not query.strip():
            return None
        check(query.strip(), "请填写" + title)
        return qe.resolve(view, query.strip())

    target = find("q", "900091.SH", "标的股票")
    baseline = find("benchmark", "900099.SH", "同市场 ETF 基准")
    sector = find("sector", "900098.SH", "行业 ETF")
    check(target["asset"] == "stock", "七视角比较以股票为标的，ETF 可作为基准")
    participants = [target, baseline] + ([sector] if sector else [])
    counts = Counter(qe._symbol(r["symbol"])[0] for r in qe._latest(view, "identity").values()
                     if r["state"] == "listed")
    for item in participants:
        check(item["state"] == "listed" and counts[qe._symbol(item["symbol"])[0]] == 1,
              "请核对证券的在市状态和同代码重复身份")
    check(all(x["market"] == target["market"] and x["asset"] == "etf" for x in participants[1:]),
          "基准和行业必须为与标的同市场的 ETF")
    check(len({x["id"] for x in participants}) == len(participants), "标的、基准与行业须为不同证券")
    return target, baseline, sector


def _scope(snap, target, benchmark, sector, product):
    ids = {i["id"] for i in (target, benchmark, sector) if i}

    def include(row):
        if row["id"] not in ids:
            return False
        if row["kind"] in ("identity", "bar", "action"):
            return True
        if row["id"] != target["id"]:
            return False
        if row["kind"] == "supply":
            return row["product"] == product
        if row["kind"] == "statement":
            return row["period"] == "FY"
        return row["kind"] in ("estimate", "event", "expectation")

    return {name: [r for r in snap[name] if include(r)] for name in ("history", "records")}


def _rules(day, limit, strict):
    registry = lookup.load("rule-registry.json")
    rules = [r for r in registry["rules"] if r["profile"] == "base" and r["layer"] == "proxy"]
    meta = dict(version=registry["version"], ids=[r["id"] for r in rules], sha256=quality.digest(rules))
    if strict:
        return meta, []
    sessions = lookup.load("sessions.json")
    before = min(day, limit.astimezone(qe.BEIJING).date().isoformat()).replace("-", "")
    entries = {}
    for rule in rules:
        for ref in rule["refs"]:
            if not re.fullmatch("[0-9]{8}:[LW][0-9]+", ref):
                continue
            note, anchor = ref.split(":")
            src = sessions.get(note)
            if src and "待核" not in src["status"] and max(note, src["cut"]) < before:
                entries.setdefault((note, anchor), []).append(rule["topic"])
    return meta, [dict(note=n, anchor=a, topic="、".join(topics)) for (n, a), topics in entries.items()]


def _warnings(demo, evidence, sector, imported, limit, strict, perf):
    notes = []
    if demo or any("模拟" in r["source"] or "虚构" in r["source"] for r in evidence):
        notes.append("含虚构教学数据，只演示比较方法。")
    if not sector:
        notes.append("行业 ETF 未指定，无法确认板块相对强度。")
    if any(not r.get("license") for r in evidence):
        notes.append("部分输入缺使用范围，请先核对授权。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > limit for r in evidence):
        notes.append("含截止时尚未采集或缺少采集时间的资料，建议对照严格采集。")
    if imported and qe._instant(imported) > limit:
        notes.append("当前批次晚于可用截止入库，查当时本机版本请设入库截止。")
    if any(r["version"] > 1 for r in evidence):
        notes.append("存在修订。使用截至当前可见的版本，事件预期锁在正式首发前。")
    if perf["reason"]:
        notes.append(perf["reason"] + "。共同历史表现留空。")
    notes += ["Z 哥体系采用项目量化代理。其余六项均为外部实验方法，不属于讲者规则。",
              "研究期限不同，方向只说明各自证据是否支持当前偏强假设。禁止按票数交易或推算胜率。",
              "共同收益为同一标的的历史对照。压力上界依赖假设，无法保证实际损失，也不代表建议仓位。"]
    return notes


def run(root, args):
    check(isinstance(args, dict) and set(args) <= INPUTS, "比较查询含未识别参数，请统一口径")
    settings = _settings(args)
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "请先在数据质量中心预览并保存完整的个人资料批次")
    demo, strict = args["demo"], args.get("strict", False)
    now = datetime.now(qe.BEIJING)
    day = args.get("day") or (DAY if demo else now.date().isoformat())
    qe._day(day)
    at = args.get("at") or (now.isoformat() if not demo and not args.get("day") else day + "T23:00:00+08:00")
    limit = qe._instant(at)
    snap = qe.snapshot(quality.checked(dataset), day, at, strict, local_estimates=True)
    target, benchmark, sector = _selection(snap, args)
    check(qe.event_local(target["market"], limit).date().isoformat() >= day, "截止时刻尚未进入该市场资料日")
    view = _scope(snap, target, benchmark, sector, settings["product"])
    evidence = view["history"]
    evidence_hash = quality.digest(evidence)
    rules, reading = _rules(day, limit, strict)
    calendar = trading_calendar.identity()
    envelope = dict(version=VERSION, demo=demo, day=day, at=at, strict=strict, revision=revision,
                    imported=imported, vintage=args.get("vintage", ""), target=target["id"],
                    benchmark=benchmark["id"], sector=sector["id"] if sector else "",
                    calendar=calendar["sha256"], baseline=rules["sha256"], evidence_hash=evidence_hash, **settings)
    signature = quality.digest(envelope)
    technical, performance = compare_technical.evaluate(view, target, benchmark, sector, day, at, settings["cost_bps"])
    other = compare_fundamental.evaluate(view, target, day, at, settings["product"], strict=strict)
    check(quality.digest(view["history"]) == evidence_hash, "计算过程中证据已变化，请停止比较")
    cards, pairs, counts = compare_methods.compare(technical + other, signature, evidence)
    conflicts = [p for p in pairs if p["relation"] == "conflict"]
    risk = _risk(settings)
    notes = _warnings(demo, evidence, sector, imported, limit, strict, performance)
    summary = [f"{target['symbol']} 对照 {benchmark['symbol']}，往返成本 {settings['cost_bps']} 基点，"
               f"风险预算 {settings['budget_bps']} 基点，假设跌幅 {settings['stress_pct']:g}%。",
               f"七种视角中有 {counts['insufficient']} 项证据不足，21 对比较中有 {len(conflicts)} 对方向相反。"]
    for c in cards:
        family = "体系代理" if c["family"] == "proxy" else "外部方法"
        summary.append(f"{c['name']}（{family}）· {compare_methods.STANCE[c['stance']]}。{c['summary']}")
    result = dict(schema="compare-1", version=VERSION, demo=demo, identity=target, benchmark=benchmark,
                  sector=sector, day=day, at=at, strict=strict, revision=revision, vintage=envelope["vintage"],
                  imported=imported, reading=reading, baseline=rules, calendar=calendar, envelope=envelope,
                  envelope_hash=signature, evidence=evidence, evidence_hash=evidence_hash, performance=performance,
                  risk=risk, cards=cards, pairs=pairs, conflicts=conflicts, counts=counts, summary=summary,
                  warnings=notes, **settings)
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    check(len(quality.encoded(result)) <= 6 * 1024 * 1024, "比较报告超过 6 MiB，请减少无关历史或拆分资料批次")
    return result


class Comparison(ResearchReport):
    fields = INPUTS

    def add_query(self, parser):
        parser.add_argument("--q", help="股票代码、名称或稳定编号")
        parser.add_argument("--benchmark", help="同市场 ETF 基准")
        parser.add_argument("--sector", help="同市场行业 ETF，个人模式可省略")
        parser.add_argument("--day", help="标的交易所当地资料日 YYYY-MM-DD")
        parser.add_argument("--product", choices=PRODUCTS, help="供需产品，默认 DRAM")
        parser.add_argument("--cost-bps", type=int, help="往返费用基点，默认 25")
        parser.add_argument("--budget-bps", type=int, help="风险预算占净值基点，默认 100")
        parser.add_argument("--stress-pct", type=float, help="压力跌幅百分数，默认 8")

    def query(self, report):
        check(INPUTS - {"q"} <= report.keys() and report.get("revision"), "报告缺比较口径或批次")
        args = {k: report[k] for k in INPUTS - {"q", "benchmark", "sector"}}
        for key, field in (("q", "identity"), ("benchmark", "benchmark"), ("sector", "sector")):
            item = report.get(field)
            check((item is None and key == "sector") or (isinstance(item, dict) and item.get("id")), "缺证券身份")
            args[key] = item["id"] if item else ""
        return args


_report = Comparison("compare", DEMO, run, __doc__)
verify_report = _report.verify_report
handle = _report.handle
main = _report.main


if __name__ == "__main__":
    main()
