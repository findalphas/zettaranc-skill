"""升级后在本机只读排查可能受影响的记录。输出只保留排查线索，不重算或签发结果。"""
from collections import Counter
import json
from pathlib import Path
import re

import company_store as store
import paper_store
import prospect_ledger
import research_records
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

    def damaged(area):
        nonlocal errors
        errors += 1
        add("待核原件", area+"读取或校验失败，请核对原件和备份。")

    def inspect(report, key):
        counts["研究报告"] += 1
        if tuple(map(int, report["version"].split("."))) >= (2,16,3):
            return
        args = report["assumptions"]
        point = key, report["symbol"], report["day"]
        if (args.get("mode") == "csv" or report.get("source") == "本地 CSV") and not args.get("benchmark"):
            if report["checks"].get(report["benchmark"], {}).get("count"):
                add("基准身份", "旧 CSV 缺显式基准代码，请核对当时上传的文件。", *point)
        cycle = report.get("cycle", {})
        if cycle.get("history"):
            price, volume, stock = cycle["history"][-1]["changes"]
            if (price == -100 or volume == -100 or
                    (cycle["stage"] == "降价去库" and (price == 0 or stock == 0))):
                add("供需分类", "平价、平库或极端量价可能影响旧分类，请按原日条件复核。", *point)
        company = report.get("global_review") or {}
        if partial(company.get("report", {})):
            add("季度披露", "已有季度利润却缺营收，请核对已报月份与同期累计。", *point)
        plan = args.get("prospect_id")
        if plan:
            log = prospect_ledger.load(root, plan)
            book = prospect_ledger.unpack(log)
            if any(x["kind"]=="append_calendar" for x in log):
                saved = company.get("report", {}).get("session_calendar")
                if saved != store.digest(book["calendar"]):
                    add("计划年表", "年表曾追加，请核对首份完整快照、登记时间和实际选用的原件。", *point)

    # 不依赖索引缓存，单个原件不可读时仍继续检查其他来源。
    for area, name in (("研究快照","records216"), ("公司批次","global215"), ("前瞻计划","prospect216")):
        try:
            base = store.safe(root,"local",name)
            paths = sorted(base.glob("*/*.json" if name=="global215" else "*.json"))
        except ERRORS:
            damaged(area)
            continue
        for path in paths:
            try:
                if name=="records216":
                    inspect(research_records.read(root,path.stem), path.stem)
                elif name=="global215":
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
                inspect(event["payload"]["research"],event["sha256"])
        except ERRORS:
            damaged("模拟研究")
    try:
        accounts = upgrade_accounts.scan(root, paper_chain=chain)
        errors += sum(x["area"] == "待核原件" for x in accounts)
        rows.extend(accounts)
    except ERRORS:
        damaged("账户")
    return dict(items=rows, counts=dict(counts), errors=errors,
                note="结果仅提示待核范围。原始 CSV、成交量或回执未留存时无法还原。空列表不代表所有历史判断正确。")


if __name__ == "__main__":
    print(json.dumps(review(Path(__file__).resolve().parents[2]),ensure_ascii=False,indent=2))
