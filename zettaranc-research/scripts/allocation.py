"""按可见账单核对多币种组合、收益归因、ETF 穿透与压力测试。"""
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import account_data
import attribution
from allocation_report import render
from benchmark_report import FIELDS, ResearchReport
from casebook import VERSION, check
import exposure_risk
import quality
import quality_engine as qe
from valuation import select_version


DEMO = Path(__file__).resolve().parents[1] / "data/allocation-demo.json"
DAY, AT = "2026-06-12", "2026-06-12T23:00:00+08:00"
INPUTS = FIELDS - {"benchmark"}
READING = (
    ("20250105", "L62", "仓位与可承受跌幅"),
    ("20250119", "L13", "重仓与回撤压力"),
    ("20250124", "L57", "美元指数和离岸汇率"),
    ("20250420", "L120", "反例 · 分散持仓仍可能大幅回撤"),
    ("20250522", "L47", "仓位管理和节奏"),
    ("20251221", "L3", "事先区分底仓和动态仓"),
)


def _identity_checks(view, rows, symbols):
    """账单用代码记账。遇到区间内同码换人或换码，不能把旧股数对应到今天的证券。"""
    start = rows[0]["date"]
    initial = {}
    changes = []
    for item in view["records"]:
        if item["kind"] == "identity":
            if item["date"] <= start:
                initial[item["id"]] = item
            else:
                changes.append(item)
    ids, codes = defaultdict(set), defaultdict(set)
    for item in [*initial.values(), *changes]:
        code = qe._symbol(item["symbol"])[0]
        codes[item["id"]].add(code)
        if item["state"] == "listed":
            ids[code].add(item["id"])
    for code in sorted(symbols):
        check(len(ids[code]) <= 1 and all(len(codes[uid]) == 1 for uid in ids[code]),
              f"{code} 在估值期间存在代码复用、换码或身份冲突，请核对稳定编号并分段建账")
    raw = {e["symbol"] for r in rows for e in r["events"] if e["type"] == "buy" and e["basis"] == "raw"}
    actions = [item for item in view["records"] if item["kind"] == "action" and item["action"] == "split"
               and item["date"] > start and codes[item["id"]] & symbols]
    for item in actions:
        check(not codes[item["id"]] & raw, f"{item['date']} 存在拆并股，须将行情、成交、份额与对账单统一到 split 口径或分段复核")
    return {qe._key(item) for item in actions}


def _related(view, symbols, account, splits):
    """只导出选定账簿和身份、成分依赖。沿当期成分向下找，并保留同码冲突。"""
    assets = qe._latest(view, "identity")
    funds = qe._latest(view, "holding")
    ids_by_code = defaultdict(set)
    for uid, row in assets.items():
        ids_by_code[qe._symbol(row["symbol"])[0]].add(uid)
    pending = [uid for code in symbols for uid in ids_by_code[code]]
    ids, used_funds = set(), set()
    while pending:
        uid = pending.pop()
        if uid in ids or uid not in assets:
            continue
        ids.add(uid)
        info = assets[uid]
        pending.extend(ids_by_code[qe._symbol(info["symbol"])[0]] - ids)
        if info["asset"] == "etf" and uid in funds:
            used_funds.add(uid)
            pending.extend(m["id"] for m in funds[uid]["members"] if m["weight"])

    def relevant(row):
        return ((row["kind"] == "identity" and row["id"] in ids)
                or (row["kind"] == "holding" and row["id"] in used_funds)
                or (row["kind"] == "action" and qe._key(row) in splits))

    selected = [r for r in view["records"] if relevant(r)]
    raw = [r for r in view["history"] if relevant(r) or (r["kind"] == "account" and r["id"] == account)]
    return dict(records=selected), raw


def _summary(book, risk):
    audit = {"matched": "对账相符", "mismatch": "对账不符", "unchecked": "未提供对账单"}
    nav = f"{book['nav']:,.3f} {book['base']}" if book["nav"] is not None else "待核"
    out = [f"期末{audit[book['reconciliation']]}，账面净值 {nav}。"]
    if book["attribution"]:
        out.append(f"共 {book['intervals']} 个区间，七项归因合计 {book['attribution']['total']:,.3f}，"
                   f"与账面损益的差额为 {book['attribution']['residual']:,.3f}。")
    elif book["intervals"]:
        out.append(f"可归因区间 {book['covered']}/{book['intervals']}，缺口占 {1-book['coverage']:.2%}。"
                   "全段归因暂缺，请逐期核对。")
    else:
        out.append("首期仅入金，至少再提供一个估值日才能计算期间收益。")
    over = [item["label"] for item in risk["budgets"] if item["status"] == "超限"]
    if over:
        out.append("超过所设预算的项目为" + "、".join(over) + "。")
    if risk["uncovered_ratio"]:
        out.append(f"未穿透部分占证券市值 {risk['uncovered_ratio']:.2%}。没有将未知权重摊回已知成分。")
    return out


def run(root, args):
    check(isinstance(args, dict) and set(args) <= INPUTS, "组合查询包含未识别字段")
    revision, dataset, _, imported = select_version(root, args, DEMO)
    check(dataset is not None, "请先在数据质量中心预览并保存个人组合的完整版本")
    demo, strict = args["demo"], args.get("strict", False)
    account = args.get("q", "SIMBOOK" if demo else "")
    check(isinstance(account, str) and account.strip(), "请填写组合编号")
    account = account.strip()
    day = args.get("day") or (DAY if demo else datetime.now(quality.BEIJING).date().isoformat())
    qe._day(day)
    at = args.get("at") or day + "T23:00:00+08:00"
    limit = qe._instant(at)
    check(limit.astimezone(quality.BEIJING).date().isoformat() >= day, "截止时间早于估值日，请核对时区")
    view = qe.snapshot(quality.checked(dataset), day, at, strict)
    rows = [r for r in view["records"] if r["kind"] == "account" and r["id"] == account]
    check(rows, "没有该组合的可见账单，请核对编号、版本、日期及采集条件")
    check(rows[-1]["date"] == day, f"估值日没有可见账单，最近一期为 {rows[-1]['date']}，请改选日期或补录")
    symbols = account_data.check_window(rows)
    splits = _identity_checks(view, rows, symbols)
    book = attribution.analyze(rows)
    market, evidence = _related(view, symbols, account, splits)
    risk = exposure_risk.analyze(rows, market, book)
    warnings = []
    if splits:
        warnings.append("期间存在拆并股。按导入的 split 口径核算，不自动调整成交或份额。")
    if demo or any("模拟" in r["source"] or "虚构" in r["source"] for r in evidence):
        warnings.append("含虚构教学账单与估值，不能用于判断实际业绩。")
    if any(not r.get("license") for r in evidence):
        warnings.append("部分资料未注明使用范围，请核对授权。")
    if not strict and any(not r.get("collected") or qe._instant(r["collected"]) > limit for r in evidence):
        warnings.append("含当时尚未采集或采集时间未知的资料，可勾选严格采集后重算。")
    if imported and qe._instant(imported) > limit:
        warnings.append("数据批次晚于本次截止入库。若要核对当时的本机版本，请另设入库截止。")
    revisions = [r["date"] for r in rows if r["version"] > 1]
    if revisions:
        warnings.append("以下估值日使用当前可见的修订版，请改变可用截止核对早期结果。" + "、".join(revisions))
    if any(x["reconciliation"] == "unchecked" for x in book["history"]):
        warnings.append("部分截面未给外部账单，内部核算不能替代对账。")
    warnings.extend(book["warnings"] + risk["warnings"])
    warnings.append("采用期末出入金约定。收益拆分依赖给定基准，压力假设与相关性不代表未来表现。")
    reading = [] if strict else [dict(note=n, anchor=a, topic=t) for n, a, t in READING if n < day.replace("-", "")]
    result = dict(schema="allocation-1", version=VERSION, demo=demo, account=account, day=day, at=at, strict=strict,
                  revision=revision, vintage=args.get("vintage", ""), imported=imported, book=book, risk=risk,
                  reading=reading, evidence=evidence, evidence_hash=quality.digest(evidence), revisions=revisions,
                  summary=_summary(book, risk), warnings=list(dict.fromkeys(warnings)))
    result["fingerprint"] = quality.digest(result)
    result["markdown"] = render(result)
    return result


class AllocationReport(ResearchReport):
    def add_query(self, parser):
        parser.add_argument("--q", help="组合编号，模拟使用 SIMBOOK")
        parser.add_argument("--day", help="组合估值日 YYYY-MM-DD")

    def query(self, report):
        check(INPUTS - {"q"} <= report.keys() and report.get("revision") and report.get("account"),
              "报告缺少组合编号、查询条件或数据版本")
        return dict({k: report[k] for k in INPUTS - {"q"}}, q=report["account"])


_report = AllocationReport("allocation", DEMO, run, __doc__)
verify_report = _report.verify_report
handle = _report.handle
main = _report.main


if __name__ == "__main__":
    main()
