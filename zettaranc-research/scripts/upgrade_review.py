"""升级后在本机只读排查可能受影响的记录。输出只保留排查线索，不重算或签发结果。"""
from collections import Counter
import json
from pathlib import Path
import re

import company_store as store
import company_report
import paper_store
import prospect_ledger
import decision_policy
import upgrade_accounts

ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError)


def partial(data):
    years = data.get("annual") or []
    latest = years[-1]["period"] if years else ""
    return [r["period"] for r in data.get("quarterly", [])
            if r["period"] > latest and r.get("sales") is None
            and (r.get("common") is not None or r.get("income") is not None)]


def review(root):
    rows = []
    counts = Counter()
    errors = 0

    def add(area, reason, ref="", symbol="", day=""):
        # 不回显损坏档案的任意文本、路径、持仓、自由输入或完整回执。
        rows.append(dict(area=area, reason=reason,
                         ref=ref[:12] if re.fullmatch("[a-f0-9]{64}", ref) else "",
                         symbol=symbol if re.fullmatch("[A-Z0-9._-]{1,32}", symbol) else "",
                         day=day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else ""))

    def damaged(area, key=""):
        nonlocal errors
        errors += 1
        add("待核原件", area+"读取或校验失败，请核对原件和备份。", key)

    def inspect(report, key, *, account=False):
        counts["研究报告"] += 1
        version = tuple(map(int, report["version"].split(".")))
        if version >= (2,16,5):
            return
        point = key, report["symbol"], report["day"]
        source = (report.get("global_review") or {}).get("report") or {}
        if source and company_report.sec_exposure(source):
            add("SEC 季度披露","旧估值可能未核对年报后 SEC 损益，请查季度与累计明细。", *point)
        valuation = report.get("valuation", {})
        price = report.get("price")
        value = valuation.get("value")
        if value and price and abs(value-price) <= max(abs(price),abs(value))*1e-12:
            add("估值临界","基准估值与现价接近，请按原始输入复算，保留旧判断。", *point)
        if version >= (2,16,4):
            return
        args = report["assumptions"]
        local = args.get("mode") == "csv" or report.get("source") == "本地 CSV"
        plan = args.get("prospect_id")
        company = report.get("global_review") or {}
        cycle = report.get("cycle", {})
        valuation = report.get("valuation", {})
        if (report.get("asset")!="etf" and decision_policy.earnings_check(valuation,cycle)
                and (not (args.get("earnings_basis") or "").strip() or valuation.get("eps") is None)):
            add("量价与盈利","量价推算收入下降，请核对基期与预测每股盈利、舍入和背离依据。", *point)
        if ((local and not company and report["symbol"].endswith((".T",".TW",".TWO",".KQ")))
                or (company and report.get("sector"))):
            add("行情身份","旧入口可能未核对行内证券代码，请核对原始标的、基准和行业文件。", *point)
        pos = report.get("position") or {}
        if not account and pos.get("cap") is not None:
            from research_lens import holding_cap
            cap = holding_cap(pos["nav"],pos["cap_pct"],args["overlap"],report["price"],
                              args["used_risk"],pos["risk_pct"],pos["stop"])
            if cap != pos["cap"]:
                add("个人额度","原股数上界与十进制复算不同，请核对整手临界值和已有仓位。", *point)
        if plan:
            log = prospect_ledger.load(root, plan)
            book = prospect_ledger.unpack(log)
            if any(x["kind"]=="append_calendar" for x in log):
                saved = company.get("report", {}).get("session_calendar")
                if saved != store.digest(book["calendar"]):
                    add("计划年表", "年表曾追加，请核对首份完整快照、登记时间和实际选用的原件。", *point)
        if version >= (2,16,3):
            return
        if local and not args.get("benchmark") and report["checks"].get(report["benchmark"], {}).get("count"):
            add("基准身份", "旧 CSV 缺显式基准代码，请核对当时上传的文件。", *point)
        if cycle.get("history"):
            price, volume, stock = cycle["history"][-1]["changes"]
            if (price == -100 or volume == -100 or
                    (cycle["stage"] == "降价去库" and (price == 0 or stock == 0))):
                add("供需分类", "平价、平库或极端量价可能影响旧分类，请按原日条件复核。", *point)
        if partial(company.get("report", {})):
            add("季度披露", "已有季度利润却缺营收，请核对已报月份与同期累计。", *point)

    # 逐一交叉检查快照和保存回执。旧版没有综合规则的报告不需要此回执。
    first_times = {}
    try:
        for key, report, ticket, saved in decision_policy.pairs(root):
            try:
                if report is None:
                    damaged("无法定位证券和日期的快照及回执" if decision_policy.unlocated(key,report,ticket)
                            else "快照原件或孤立回执",key)
                    continue
                if report.get("policy") and not saved:
                    damaged("保存回执",key)
                if saved and ticket["mode"]=="integrated":
                    group=(ticket["symbol"],ticket["day"],ticket["method"],decision_policy.history_group(report))
                    rank=report["policy"]["triggered"] is None,saved
                    if group not in first_times or rank < first_times[group][0]:
                        first_times[group]=(rank,[key])
                    elif rank == first_times[group][0]:
                        first_times[group][1].append(key)
                inspect(report,key)
            except ERRORS:
                damaged("研究快照",key)
    except ERRORS:
        damaged("研究快照或保存回执目录")
    for (symbol,day,_,_), (_,keys) in first_times.items():
        if len(keys)>1:
            for key in keys:
                add("保存回执","同一时刻有多份首选快照，不能按编号确定先后。",key,symbol,day)
    for area, name in (("公司批次","global215"), ("前瞻计划","prospect216")):
        try:
            base = store.safe(root,"local",name)
            paths = sorted(base.glob("*/*.json" if name=="global215" else "*.json"))
        except ERRORS:
            damaged(area)
            continue
        for path in paths:
            try:
                if name=="global215":
                    file=store.safe(root,"local",name,path.parent.name,path.name)
                    data=json.loads(file.read_bytes())
                    ident=data["identity"]
                    store.need(store.filename(data)==file.name and store.symbol_key(ident)==file.parent.name,
                               "批次原件不匹配")
                    counts[area]+=1
                    for day in partial(data["data"]):
                        add("季度披露", "原批次有利润缺营收。若用于估值，请看同期累计能否补齐。",
                            store.digest(data),ident["symbol"],day)
                else:
                    log=prospect_ledger.load(root,path.stem)
                    book=prospect_ledger.unpack(log)
                    counts[area]+=1
                    if not prospect_ledger.current(book["plan"]) and book["plan"]["rule"]=="POLICY":
                        if any(x["kind"]=="append_calendar" for x in log):
                            add("计划年表", "旧综合计划曾追加年表，请对照快照查漏登或后存判断。",path.stem)
            except ERRORS:
                damaged(area)
    chain = []
    try:
        chain = paper_store.read(paper_store.ledger(root/"local"/"paper"))
    except ERRORS:
        damaged("模拟账本")
    for event in chain:
        try:
            if "research" in event["payload"]:
                inspect(event["payload"]["research"],event["sha256"],account=True)
        except ERRORS:
            damaged("模拟研究")
    try:
        accounts = upgrade_accounts.scan(root, paper_chain=chain)
        errors += sum(x["area"] == "待核原件" for x in accounts)
        rows.extend(accounts)
    except ERRORS:
        damaged("账户")
    return dict(items=rows, counts=dict(counts), errors=errors,
                note="旧复判另传的 CSV 须自行核对代码。原始行情或回执未留存时无法还原。空列表不代表所有历史判断正确。")


if __name__ == "__main__":
    print(json.dumps(review(Path(__file__).resolve().parents[2]),ensure_ascii=False,indent=2))
