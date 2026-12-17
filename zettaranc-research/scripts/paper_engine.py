"""模拟资金分配。只用当日收盘前已有计划与当日开盘执行，盘中穿线不假定成交。"""
from collections import defaultdict
from fractions import Fraction
from math import floor, isfinite
from unicodedata import normalize

from paper_store import check
from quotes import MARKETS


PAPER_SHOCK = 20

_UNCLASSIFIED = frozenset({
    "", "未分类", "未知", "未知行业", "行业未知", "未指定", "未填写", "未填", "未提供",
    "暂无", "无", "缺失", "缺项", "待核", "待确认", "未归类", "未分配", "不详", "不适用",
    "未分类行业", "未知板块", "无行业", "待核实", "暂无分类", "暂无行业",
    "未分類", "未分類行業", "未知行業", "行業未知", "未知板塊", "無行業", "未填寫",
    "暫無", "暫無分類", "暫無行業", "無", "缺項", "待核實", "待確認", "未歸類", "不詳", "不適用",
    "unknown", "unclassified", "notclassified", "uncategorized", "uncategorised",
    "unspecified", "unassigned", "n/a", "na", "n.a.", "n.a", "none", "null",
    "nan", "notavailable", "notapplicable", "-", "--", "—", "–", "?",
})


def sector_key(label):
    """仅合并明确表示缺项的名称，保留原始行业以便核对。"""
    key = "".join(normalize("NFKC", label).casefold().split())
    return "未分类" if key in _UNCLASSIFIED else label


def current_rules(row):
    return tuple(map(int, row.get("rule_version", "2.16.5").split("."))) >= (2, 16, 5)


def _sector(row):
    return sector_key(row["sector"]) if current_rules(row) else row["sector"]


def halted(bar):
    return bool(bar and bar.get("close_flag", bar.get("flag")) == "halt")


def halted_on_decision(row, prices):
    return halted(prices.get(row["symbol"], {}).get(row["date"]))


def pressure_stop(mark, stop, shock):
    """两种账本共用，压力跌价和原防线取低，交易成本在各自账户计入。"""
    return min(stop, mark * (1-shock/100))


def config(capital, risk_pct, cap_pct, cost_bps, horizon):
    for x, high, name in [(capital, 1e15, "资金"), (risk_pct, 100, "风险百分比"),
                          (cap_pct, 100, "集中度百分比"), (cost_bps, 500, "单边成本基点")]:
        check(type(x) in (int, float) and 0 <= x <= high and (x or name == "单边成本基点"),
              "请检查模拟参数" + name)
    check(type(horizon) is int and 1 <= horizon <= 60, "持有期须为 1 至 60 个交易日")
    return dict(capital=capital, risk_pct=risk_pct, cap_pct=cap_pct, cost_bps=cost_bps, horizon=horizon)


def exact(x):
    """按报价的十进制表示计算，均分后也不提前取整。"""
    return x if isinstance(x, Fraction) else Fraction(str(x))


def _legacy(x):
    return x


def value(x):
    if isinstance(x, Fraction):
        x = float(x)
    return None if x is None else round(x, 6)


def _shares(limit, price, lot):
    return max(0, floor(limit / price / lot)) * lot


# 只接收信号代码或研究引擎生成的完整入场名。失效、到期和说明文字不能充当买点。
ENTRY_SIGNALS = frozenset({
    "B1", "B2", "B3", "SB1", "超级B1",
    "B1 缩量回撤", "B3 中继", "SB1 放量反包", "超级B1 二次企稳",
    *(f"B2 {kind}·{form}" for kind in ("双口径", "仅增量版") for form in ("平台突破", "回升确认")),
})
_ENTRY_LABELS = tuple(sorted(("".join(entry.split()) for entry in ENTRY_SIGNALS),
                             key=len, reverse=True)) + ("信号", "买点")
_NEGATIVE_STATUS = frozenset({
    "失效", "观察", "仅观察", "未通过", "拒绝", "不通过", "不入选", "到期", "未触发",
    "无效", "缺项", "未通过研究条件", "观察到期", "观察失效", "观察待核", "过期",
})


def has_signal(signal, *, legacy=False, record=None):
    if not isinstance(signal, str):
        return False
    if legacy:
        return signal.strip() not in ("", "无", "未知", "无买点")
    if signal.strip() == "自定义":
        if not record or record.get("passed") is not True or record.get("channel","独立输入") != "独立输入":
            return False
        placeholders = {"","无","未知","无买点","无信号","资料不足","待核","缺失","无有效序列","N/A","-"}
        if not all(isinstance(v,str) and v.isprintable() and v.strip().upper() not in placeholders
                   for v in (record.get("source"),record.get("reason"))):
            return False
        # 只识别明确的否定状态，不从自由文字推断买点或核定来源。
        reason = "".join(record["reason"].upper().split()).strip("。.!！")
        label = next((entry for entry in _ENTRY_LABELS if reason.startswith(entry)), "")
        status = reason.removeprefix(label).lstrip(":：·-").removeprefix("已")
        return status not in placeholders and status not in _NEGATIVE_STATUS
    return " ".join(signal.upper().split()) in ENTRY_SIGNALS


def close_trigger(mark, stop, status):
    """停牌日的标记价格可供压力估值，不能确认新的收盘破位。"""
    return status != "halt" and mark <= stop


def _gate(r):
    if r.get("close_halted"):
        return "判断日收盘停牌，暂停新增"
    if not r["passed"]:
        return r["reason"] or "未通过研究条件"
    old = tuple(map(int, r.get("rule_version","2.16.4").split("."))) < (2,16,4)
    if not has_signal(r["signal"],legacy=old,record=r):
        return "缺可核信号"
    if not r["close"] or not r["stop"] or r["stop"] >= r["close"]:
        return "收盘价或有效防线不足"
    if r["environment"] in ("", "未知", "防守", "待核", "缺失"):
        return "环境缺失或处于防守"
    if not r["lot"]:
        return "缺交易单位"
    if len(r["days"]) < r["horizon"] + 1:
        return "已核交易日历不足"
    return ""


def allocate(items, cfg, cash=None, held=(), *, stress=True):
    """独立预算试算。对外仍返回 JSON 数字，账本内部保留未舍入的额度。"""
    result = _allocate(items, cfg, cfg["capital"] if cash is None else cash, held, stress, exact)
    for record in [result, *items]:
        for key, amount in record.items():
            if isinstance(amount, Fraction):
                record[key] = float(amount)
    return result


def _allocate(items, cfg, cash, held, stress, number):
    """持仓先占用预算，候选等分余下风险及资金，同组受行业上限约束。"""
    cash = number(cash)
    positions = set()
    sectors = defaultdict(int)
    fee = number(cfg["cost_bps"]) / 10000
    equity = cash
    occupied = blocked = number(0.)
    for h in held:
        positions.add(h["symbol"])
        mark = number(h["mark"])
        amount = h["left"] * mark
        sectors[_sector(h)] += amount
        equity += amount
        stop = number(h["stop"])
        if stress and (mark <= stop or h.get("locked")):
            stop = pressure_stop(mark, stop, number(PAPER_SHOCK))
            blocked += amount
        occupied += h["left"] * max(0, mark - stop * (1-fee))
    risk = max(number(0.), equity * number(cfg["risk_pct"]) / 100 - occupied)
    free = max(number(0.), cash - equity * number(.1))
    names = defaultdict(int)
    ready = []
    for r in items:
        why = _gate(r)
        if not why and r["symbol"] in positions:
            why = "同证券仍有持仓，不重复模拟"
        r.update(block=why, planned=0, budget=0., planned_risk=0., planned_cash=0.)
        if not why:
            ready.append(r)
            names[_sector(r)] += 1
    for r in ready:
        sector = _sector(r)
        industry = max(number(0.), equity * number(.4) - sectors[sector]) / names[sector]
        budget = risk / len(ready)
        amount = min(free / len(ready), industry, equity * number(cfg["cap_pct"]) / 100)
        ask = number(r["close"]) * (1+fee)
        risk_unit = ask - number(r["stop"]) * (1-fee)
        shares = min(_shares(budget, risk_unit, r["lot"]), _shares(amount, ask, r["lot"]))
        r.update(planned=shares, budget=budget, allocation=amount,
                 planned_risk=shares*risk_unit, planned_cash=shares*ask)
        if not shares:
            r["block"] = "受阻持仓已占用风险预算" if blocked and not budget else "现金、行业、单股或风险余量不足一手"
    return dict(equity=equity, cash=cash, available_risk=risk, current_risk=occupied, blocked=blocked,
                planned_risk=sum(r["planned_risk"] for r in items),
                planned_cash=sum(r["planned_cash"] for r in items))


def _order(r, day, side, part, qty, price, fee, reason, flag):
    gross = qty * (exact(price) if isinstance(fee, Fraction) else price)
    cost = gross * fee
    r["fills"].append(dict(date=day, side=side, part=part, qty=qty, price=price,
                           fee=value(cost), reason=reason, assumed=not flag))
    r["fees"] += cost
    if side == "买":
        r["left"] += qty
        r["spent"] += qty * price + cost
        r[part] += qty
        r["entry"] = day
        return -gross - cost
    r["left"] -= qty
    r["proceeds"] += qty * price - cost
    r[part] -= qty
    if not r["left"]:
        r.update(status="已退出", exit=day)
    return gross - cost


def _buy(r, day, bar, fee, available=None, number=exact):
    p, lot = bar["o"], r["lot"]
    if bar["flag"] in ("halt", "limit_up"):
        r.update(status="未成交", block="停牌或涨停，取消次日开盘计划")
        return 0.
    if p <= r["stop"]:
        r.update(status="未成交", block="开盘已到防线，取消计划")
        return 0.
    fee = number(fee)
    ask = number(p) * (1+fee)
    budget, amount, stop = number(r["budget"]), number(r["allocation"]), number(r["stop"])
    if available is not None:
        if bar["flag"] == "limit_down":
            stop = pressure_stop(number(p), stop, number(PAPER_SHOCK))
        if "personal_limit" not in r:
            budget = min(budget,available["available_risk"])
            amount = min(amount,available["cash_room"])
        r.update(open_budget=value(budget), risk_price=value(stop))
    qty = min(r["planned"], _shares(amount, ask, lot),
              _shares(budget, ask - stop*(1-fee), lot))
    if not qty:
        r.update(status="未成交", block="开盘超预算，取消计划")
        return 0.
    trade = (qty // (lot*2)) * lot
    r.update(status="持有中", filled=qty, trimmed=qty < r["planned"])
    return sum(_order(r, day, "买", part, n, p, fee, "次日开盘", bar["flag"])
               for part, n in (("base", qty-trade), ("trade", trade)) if n)


def _sell(r, day, bar, fee):
    age = r["days"].index(day)
    full = bool(r["trigger"]) or age >= r["horizon"]
    if not full and (age < (r["horizon"]+1)//2 or not r["trade"]):
        return 0.
    if bar["flag"] in ("halt", "limit_down"):
        r.update(status="退出受阻")
        r["delays"].append(day)
        return 0.
    why = "收盘触线" if r["trigger"] else ("到期" if full else "半程收回动态仓")
    if not full and r.get("stress_model"):
        r["status"] = "持有中"
    return sum(_order(r, day, "卖", part, r[part], bar["o"], fee, why, bar["flag"])
               for part in (("base", "trade") if full else ("trade",)) if r[part])


def _returns(r, quotes, fee, end):
    # 同样的资金分批改持基准。缺少任一对照价格，整个超额未知。
    if not r["spent"] or r["net_pct"] is not None:
        return
    gain = r["proceeds"] + r["left"] * r["mark"] - r["spent"]
    r.update(net_pct=value(gain/r["spent"]*100), pnl=value(gain))
    ref = quotes.get(r["benchmark"], {})
    start = ref.get(r["entry"])
    if not start or start["flag"] in ("halt", "limit_up"):
        return
    weighted = 0.
    for f in r["fills"]:
        if f["side"] != "卖":
            continue
        b = ref.get(f["date"])
        if not b or b["flag"] in ("halt", "limit_down"):
            return
        weighted += f["qty"] * b["o"] * (1-fee)
    if r["left"]:
        if end not in ref or ref[end].get("close_flag",ref[end]["flag"]) == "halt":
            return
        weighted += r["left"] * ref[end]["c"]
    bench = (weighted / (r["filled"] * start["o"] * (1+fee)) - 1)*100
    r.update(benchmark_pct=value(bench), excess_pct=value(gain/r["spent"]*100-bench))


def _observation(r, quotes, until):
    """全部判断，包括未入场记录，使用独立固定时间窗的毛涨跌供复核。"""
    days = r["days"]
    if len(days) <= r["horizon"]:
        return "日历待核"
    first, last = days[0], days[r["horizon"]]
    if until < last:
        return "未到期"
    path = quotes.get(r["symbol"], {})
    if first not in path or last not in path or any(path[d]["flag"] == "halt" for d in (first, last)):
        return "观察窗首尾缺价"
    r["observed_pct"] = value(100*(path[last]["o"]/path[first]["o"]-1))
    return "观察到期"


def _initial(plan):
    return dict(plan, fills=[], delays=[], trigger="", status="待复核", block="", fees=0., planned=0,
                base=0, trade=0, left=0, spent=0., proceeds=0., mark=None, observed_pct=None,
                net_pct=None, benchmark_pct=None, excess_pct=None, pnl=None)


def simulate(plans, quotes, cfg, until):
    check(plans, "需要模拟判断")
    market, mode = plans[0]["market"], plans[0]["mode"]
    rows = [_initial(p) for p in sorted(plans, key=lambda p: (p["date"], p["symbol"]))]
    # 旧版由登记时的规则版本决定，即使后来补入行情，也不追改当时的分配模型。
    # 归档通过 _state 带回原规则版本。未入档的独立试算采用新版精度。
    versions = {p.get("rule_version","2.16.5") for p in plans}
    check(len(versions)==1, "不同版本须分账模拟")
    version = tuple(map(int, next(iter(versions)).split(".")))
    stress = version >= (2,16,1)
    # 早期账本以浮点取整，重放时按原判断版本保留当时的整手边界。
    number = exact if version >= (2,16,3) else _legacy
    if stress:
        for r in rows:
            r.update(stress_model=True,filled=0)
    sessions = set()
    curve = []
    close = defaultdict(list)
    for r in rows:
        if current_rules(r) and halted_on_decision(r, quotes):
            r["close_halted"] = True
        close[r["date"]].append(r)
        sessions.update(d for d in r["days"] if d <= until)
    cash, fee = number(cfg["capital"]), number(cfg["cost_bps"]) / 10000
    waiting, held, gap, as_of = [], [], [], ""
    equity, high, drawdown = cash, cash, 0.
    for d in sorted(sessions | set(close)):
        # 交易约束只在当天开盘执行。缺日线不顺延假装成交，整本停在最后完整日。
        for r in held + waiting:
            if d not in r["days"]:
                gap.append(r["symbol"]+" "+d+" 超出已核日历或延卖窗口")
            elif d not in quotes.get(r["symbol"], {}):
                gap.append(r["symbol"]+" "+d+" 缺日线")
        if gap:
            break
        for r in held:
            cash += number(_sell(r, d, quotes[r["symbol"]][d], fee))
        if stress:
            # 已完成卖出之后按开盘重估。只读开盘可知状态，不使用收盘价或盘后标记。
            active = [r for r in held if r["left"]]
            for r in active:
                bar = quotes[r["symbol"]][d]
                if bar["flag"] != "halt":
                    r["mark"] = bar["o"]
                r["locked"] = bar["flag"] in ("halt","limit_down") or d in r["delays"]
        for r in waiting:
            bar = quotes[r["symbol"]][d]
            available = None
            if stress:
                available = _allocate([], cfg, cash, active, stress, number)
                nav = available["equity"]
                sector = sum(x["left"]*number(x["mark"]) for x in active if _sector(x)==_sector(r))
                available["cash_room"] = max(0, min(cash-nav*number(.1), nav*number(.4)-sector,
                                                     nav*number(cfg["cap_pct"])/100))
            cash += number(_buy(r, d, bar, fee, available, number))
            if stress and r["left"]:
                r.update(mark=bar["o"], locked=bar["flag"]=="limit_down")
                active.append(r)
        check(cash >= -1e-6 and isfinite(cash), "模拟账本现金失衡")
        held = [r for r in held + waiting if r["left"]]
        for r in held:
            bar = quotes[r["symbol"]][d]
            status = bar.get("close_flag",bar["flag"]) if stress else bar["flag"]
            if stress:
                r["locked"] = status in ("halt","limit_down") or d in r["delays"]
            if not stress or bar["flag"] != "halt":
                r["mark"] = bar["c"]
            if close_trigger(r["mark"], r["stop"], status) and not r["trigger"]:
                r.update(trigger=d, status="触线待退出")
        metrics = _allocate(close[d], cfg, cash, held, stress, number)
        equity = metrics["equity"]
        # 个人单笔复核单独开账，沿用冻结额度。禁止把另一套本金再次按标准组合切分。
        for r in close[d]:
            if "personal_limit" in r and not r.get("close_halted"):
                check(len(rows) == 1, "个人计划须按单笔复核")
                for key in ("planned", "budget", "allocation", "block"):
                    r[key] = r["personal_limit"][key]
        curve.append(dict(date=d, equity=value(equity), net_pct=value(100*(equity/cfg["capital"]-1))))
        if stress:
            # 个人轨迹只复核这一笔新增，不能把标准组合的总预算写回个人额度。
            budget = (rows[0]["personal_limit"]["budget"] if "personal_limit" in rows[0]
                      else equity*cfg["risk_pct"]/100)
            curve[-1].update(blocked=value(metrics["blocked"]), risk=value(metrics["current_risk"]),
                             risk_left=value(budget - metrics["current_risk"]))
        high = max(high, equity)
        drawdown = min(drawdown, (equity/high-1)*100)
        waiting = []
        for r in close[d]:
            if r["planned"]:
                r.update(status="待次日开盘")
                waiting.append(r)
            else:
                r.update(status="未通过")
        as_of = d
    if not gap:
        for r in held:
            if r["days"][-1] <= until:
                gap.append(r["symbol"]+" 延卖窗口结束，仍未退出")
    total_fees = 0.
    covered, paired, completed, wins = 0., 0., 0, 0
    for r in rows:
        r["observation"] = _observation(r, quotes, until)
        if gap and (r["left"] or r["status"] in ("待次日开盘", "待复核")):
            r.update(status="待补数据", block=gap[0])
        else:
            _returns(r, quotes, fee, as_of)
        total_fees += r["fees"]
        if r["net_pct"] is not None:
            if r["benchmark_pct"] is not None:
                covered += r["spent"]
                paired += r["spent"] * r["excess_pct"] / 100
            if not r["left"]:
                completed += 1
                wins += int(r["net_pct"] > 0)
        if r["trigger"]:
            r["review"] = "防线被收盘跌破或触及，检查假设与跳空损失"
        elif r["block"]:
            r["review"] = r["block"]
        elif r["status"] != "已退出":
            r["review"] = "尚未完成，不能计作胜负"
        elif r["net_pct"] < 0:
            r["review"] = "毛利不足以覆盖成本" if r["pnl"]+r["fees"] >= 0 else "价格路径不利"
        elif r["excess_pct"] is not None and r["excess_pct"] < 0:
            r["review"] = "盈利但落后同窗口基准"
        else:
            r["review"] = "对照基准待补" if r["excess_pct"] is None else "观察结束"
        for k, v in r.items():
            if isinstance(v, (float, Fraction)) and k not in ("close", "stop"):
                r[k] = value(v)
    invested = sum(r["spent"] for r in rows)
    if not gap:
        check(abs(equity-cfg["capital"]-sum((r["pnl"] or 0) for r in rows))
              <= max(.01, len(rows)*.000001, cfg["capital"]*1e-10), "模拟损益不平")
    book = dict(curve=curve, market=market, mode=mode, currency=MARKETS[market][1], capital=cfg["capital"],
                as_of=as_of, until=until, cash=value(cash), equity=None if gap else value(equity),
                last_equity=value(equity), fees=value(total_fees), gap=gap, count=len(rows),
                drawdown_pct=value(drawdown), net_pct=None if gap else value((equity/cfg["capital"]-1)*100),
                completed=completed, wins=wins, coverage_pct=value(covered/invested*100) if invested else None,
                matched_excess_pct=value(paired/cfg["capital"]*100) if not gap and covered and abs(covered-invested)<1e-6 else None,
                base=value(sum(r["base"]*r["mark"] for r in held)),
                trade=value(sum(r["trade"]*r["mark"] for r in held)))
    if stress:
        book.update(blocked_shock=PAPER_SHOCK, blocked=curve[-1]["blocked"],
                    risk=curve[-1]["risk"], risk_left=curve[-1]["risk_left"])
    return book, rows
