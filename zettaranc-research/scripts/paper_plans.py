"""隔离原始预算与标准模拟。每个个人计划仅复核当时的一次新增额度。"""
from datetime import date, timedelta
from math import floor, isfinite

from paper_engine import current_rules, exact, halted_on_decision, simulate, value, _gate, _shares
import quotes
import trading_calendar as calendar

MANUAL = "一键研究"
AUTO = "收盘任务"
INPUT = "独立输入"
LEGACY = "旧版合并"


def _number(v):
    if not isinstance(v, (str, float, int)) or isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (ValueError, OverflowError):
        return None
    return x if isfinite(x) and 0 <= x <= 1e15 else None


def allowance(r, research, cfg):
    """个人风险上限扣减已有直接持仓风险及外部占用，间接持仓计入集中度。"""
    pos, a = research["position"], research["assumptions"]
    spec = {k: _number(pos.get(k)) for k in ("nav", "shares", "risk_pct", "cap", "cost")}
    spec.update({k: _number(a.get(k)) for k in ("used_risk", "cap_pct", "overlap")})
    spec.update(planned=0, budget=0., allocation=0., block=_gate(r))
    if spec["block"]:
        return spec
    if not spec["nav"] or any(v is None for k,v in spec.items() if k != "cost"):
        spec["block"] = "个人预算资料不全"
        return spec
    # 先按原始十进制价格扣减旧仓和费用，再按整手向下取整。已封存的额度不在此处重算。
    units, nav = exact(spec["shares"]), exact(spec["nav"])
    c, stop, lot = exact(r["close"]), exact(r["stop"]), r["lot"]
    fee = exact(cfg["cost_bps"]) / 10000
    raw_risk = nav*exact(spec["risk_pct"])/100 - exact(spec["used_risk"]) - units*(c-stop*(1-fee))
    budget = max(0, raw_risk)
    allocation = max(0, nav*exact(spec["cap_pct"])/100 - exact(spec["overlap"]) - units*c)
    ask = c*(1+fee)
    qty = min(_shares(allocation, ask, lot), _shares(budget, ask-stop*(1-fee), lot),
              max(0, floor((exact(spec["cap"])-units)/lot))*lot)
    spec.update(planned=qty, budget=float(budget), allocation=float(allocation))
    if not qty:
        spec["block"] = "个人可新增额度不足一手"
    return spec


def track(entry, prices, cfg, until):
    """在冻结的个人额度内，用与标准账本相同的费用、开盘撮合和退出规则逐日演算。"""
    spec = entry.get("allowance")
    if not spec:
        return None
    result = dict(spec, filled=0, status="未通过", net_pct=None, pnl=None, nav_change_pct=None,
                  fills=[], curve=[], excess_pct=None)
    if current_rules(entry) and halted_on_decision(entry, prices):
        result.update(planned=0, budget=0., allocation=0., block="判断日收盘停牌，暂停新增")
        return result
    if not spec["planned"]:
        return result
    run = dict(entry, personal_limit=spec)
    book, rows = simulate([run], prices, dict(cfg, capital=spec["nav"]), until)
    row = rows[0]
    for k in ("status","net_pct","pnl","block","excess_pct","fills","trigger","exit","entry","review"):
        result[k] = row.get(k)
    result.update(filled=row.get("filled", 0), curve=book["curve"], nav_change_pct=book["net_pct"])
    return result


def activity(entries, until):
    """按实际登记记录核对已核日历。没有登记的日期可能没有研究计划。"""
    registered = sorted({x["date"] for x in entries})
    market = entries[0]["market"]
    start, last = date.fromisoformat(registered[0]), date.fromisoformat(registered[-1])
    gaps = None
    if all(calendar.covered(market, y) for y in range(start.year, last.year+1)):
        days = {start+timedelta(days=n) for n in range((last-start).days+1)}
        gaps = sorted({d.isoformat() for d in days if quotes.available(market,d)} - set(registered))
    due = [x for x in entries if len(x["days"])>x["horizon"] and x["days"][x["horizon"]] <= until]
    settled = [r for r in due if r["status"]=="已退出" and r["net_pct"] is not None]
    forward = [r for r in settled if r["mode"]=="前瞻"]
    paired = [r for r in forward if r["excess_pct"] is not None]
    return dict(registered_days=len(registered), first=registered[0], last=registered[-1],
                passed=sum(x["passed"] for x in entries),
                orders=sum(x["planned"]>0 for x in entries), due_settled=len(settled),
                forward_samples=len(forward), forward_paired=len(paired),
                forward_assumed=sum(any(f["assumed"] for f in r["fills"]) for r in forward),
                forward_gains=sum(r["net_pct"]>0 for r in forward),
                forward_outperformed=sum(r["excess_pct"]>0 for r in paired),
                missing_days=len(gaps) if gaps is not None else None, missing_dates=gaps,
                due=len(due), unresolved=sum(x["observation"]!="观察到期" or x["status"] not in
                ("未通过","未成交","已退出") for x in due),
                unverified_calendar=sum(len(x["days"])<=x["horizon"] for x in entries))


def compare(rows):
    lanes = {}
    for r in rows:
        if r["channel"] in (MANUAL, AUTO):
            key = r["symbol"], r["date"]
            lanes.setdefault(key, {})[r["channel"]] = r
    out = []
    for (symbol, day), pair in sorted(lanes.items()):
        if len(pair) != 2:
            continue
        m, a = pair[MANUAL], pair[AUTO]
        same = (m["mode"] == a["mode"] and m["rule_version"] == a["rule_version"]
                and m["benchmark"] == a["benchmark"] and bool(m["basis"]) and m["basis"] == a["basis"])
        done = m["status"] == a["status"] == "已退出"
        diff = value(m["net_pct"]-a["net_pct"]) if same and done else None
        out.append(dict(symbol=symbol, date=day, manual=m["source"], automatic=a["source"],
                        manual_passed=m["passed"], auto_passed=a["passed"],
                        manual_status=m["status"], auto_status=a["status"],
                        same_basis=same, manual_minus_auto_pct=diff))
    return out
