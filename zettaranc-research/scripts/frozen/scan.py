"""按单一交易所截止日扫描。分值是待验证的研究排序，缺失权重不放大。"""
from datetime import date

from casebook import check, iso, state
from .engine import indicators, signals
from quotes import DAY, available
import trading_calendar


def _cut(bars, end, region):
    """只选已结束的日线，保留原行引用供跨日核对。"""
    check(iso(end) == end, "截止日格式错误")
    result = {}
    for key, label, minimum in (("stock", "标的", 91), ("market", "基准", 61), ("sector", "行业", 61)):
        if key == "sector" and key not in bars:
            continue
        rows = [r for r in bars.get(key, []) if r["date"] <= end]
        check(len(rows) >= minimum, f"{label}截至当日不足 {minimum} 根")
        days = [r["date"] for r in rows]
        check(days == sorted(set(days)), label + "日期重复或逆序")
        check(days[-1] == end, label + "缺少截止日收盘")
        result[key] = rows
    recent = [r["date"] for r in result["market"][-21:]]
    for key in ("stock", "sector"):
        if key in result:
            check([r["date"] for r in result[key][-21:]] == recent, "标的、基准或行业近 21 日未对齐")
    # 按交易所逐日核对，跨年也能识别各序列同时漏掉的开市日。
    day = date.fromisoformat(recent[0])
    while day < date.fromisoformat(end):
        if trading_calendar.covered(region, day.year) and available(region, day):
            check(str(day) in recent, f"近 21 日共同缺失交易日 {day}")
        day += DAY
    return result


def _summary(row):
    return dict(trend=row["trend"], close=row["c"], change_pct=row["chg"], r5=row["r5"],
                r20=row["r20"], ratio=row["ratio"], breadth=row["breadth"])


def inspect_series(meta, bars, end):
    """输入为 load_series 的结果。原始行只更新截至 end 的指标和序列状态。"""
    region = meta["region"]
    series = _cut(bars, end, region)
    rows = series["stock"]
    market = indicators(series["market"])
    sector = indicators(series.get("sector", []))
    indicators(rows)
    signals(rows, market, sector, "cn" if region == "CN" else "other", "base")
    r, m, s = rows[-1], market[end], sector.get(end)
    env, detail, caution = r["env"]
    active = r["active"]
    new = bool(active and active["date"] == end)
    invalid = any(e["event"].endswith("失效") for e in r["today"])
    expired = any(e["event"].endswith("到期") for e in r["today"])
    evidence = [f"标的 20 日涨跌 {r['r20']:+.2f}%，相对基准 {r['excess']:+.2f} 个百分点",
                f"当日涨跌 {r['chg']:+.2f}%，量比 {r['ratio']:.2f}，前 20 日高点 {r['cap']:.3f}"]
    counter = [caution]
    for name, (passed, why, against) in r["tests"].items():
        if passed:
            evidence.append(name + "条件，" + why)
            counter.append(against)
    for event in r["today"]:
        evidence.append(f"{event['event']}，参考位 {event['line']:.3f}")
    if not s:
        counter.append("缺同行业序列，无法确认行业相对强度")
    else:
        evidence.append(f"标的 20 日相对行业 {r['r20'] - s['r20']:+.2f} 个百分点")
    if any(x.get("late") for values in series.values() for x in values):
        counter.append("迟到辅助指标已隔离，缺项须复核")
    warning = trading_calendar.warning(region, date.fromisoformat(series["market"][-21]["date"]),
                                       date.fromisoformat(end))
    if warning:
        counter.append(warning)
    if meta["kind"] == "ETF":
        counter.append("需另查基金持仓权重、折溢价和跟踪偏差")
    if active:
        age = len(rows) - 1 - active["i"]
        left = {1: 5, 2: 2, 3: 10}[active["step"]] - age
        evidence.append(f"{active['date']} 触发 {active['type']}，已过 {age} 根")
        plan = (f"若后续收盘不高于 {active['line']:.3f} 或出现出货风险，按失效复核。"
                f"原窗口余 {left} 根，另查后继形态与环境变化。")
    elif invalid or expired:
        plan = "原序列已终止，记录原因。若出现新条件，另起序列并复核原防线。"
    else:
        plan = "暂无在途买点。若出现新触发，核查相对强弱、量价及防线。"
    if env == "防守" or r["danger"]:
        plan = "先复核防守风险与已有敞口。" + plan
    # 兼容 casebook.search 直接使用截面。模型防线与任何持仓的个人预案完全分开。
    return dict(state(r), market=dict(_summary(m), environment=env, evidence=detail, counter=caution),
                sector=dict(_summary(s), excess=s["r20"] - m["r20"]) if s else None,
                is_new=new, invalidated=invalid, expired=expired, evidence=evidence, counter=counter,
                plan=plan, trend=r["trend"], cap=r["cap"], held=r["held"], move=r["move"],
                dry=r["dry"], change_pct=r["chg"], r20=r["r20"],
                study_group="/".join((region, meta["kind"], meta["basis"])))


def _history(row):
    nearest = (row.get("cases") or {}).get("nearest", [])
    mature = sum(x["outcome"]["window"] == "完整" and x["outcome"]["through"] <= row["date"]
                 for x in nearest)
    context = f"完整主近邻 {mature} 个，仅作类比。"
    test = row.get("study")
    name = (row["signal"] or {}).get("type", "").split(" ")[0]
    if not name or not test or test.get("signal") != name or test.get("group") != row["study_group"]:
        return None, context + "缺匹配的样本外主检验"
    points = {"已验证": 10, "初步有效": 5, "验证失败": 0}.get(test["label"])
    return points, context + f"{name} 样本外 {test['n']} 笔，{test['label']}"


def score(row):
    """只计可核对的分项，不把低覆盖率的结果归一化为满分。"""
    parts = []

    def add(key, label, weight, points, evidence, covered=None):
        capacity = (weight if points is not None else 0) if covered is None else covered
        parts.append(dict(key=key, label=label, weight=weight, available=capacity,
                          points=points, evidence=evidence))

    m, s = row["market"], row["sector"]
    breadth = m["breadth"]
    defensive = m["environment"] == "防守"
    market_points = {-1: 0, 0: 5, 1: 10}[m["trend"]] + (5 if breadth is not None and breadth >= 60 else 0)
    add("market", "市场环境", 15, 0 if defensive else market_points,
        m["evidence"] + "，" + m["environment"], 10 if breadth is None else 15)
    if s:
        points = 5 * sum((s["trend"] == 1, s["r20"] > 0, s["excess"] > 0))
        add("sector", "行业强度", 15, points,
            f"行业趋势 {s['trend']}，20 日涨跌 {s['r20']:+.2f}%，超额 {s['excess']:+.2f} 个百分点")
    else:
        add("sector", "行业强度", 15, None, "缺行业序列")
    excess = row["features"]["excess"]
    add("trend", "趋势结构", 15, 5 * sum((row["trend"] == 1, row["r20"] > 0, excess > 0)),
        f"趋势 {row['trend']}，20 日涨跌 {row['r20']:+.2f}%，超额 {excess:+.2f} 个百分点")
    flags = row["flags"]
    breakout = "breakout" in flags
    structure = sum((row["move"], row["held"], row["dry"] or breakout))
    add("structure", "量价结构", 15, structure * 5,
        f"有量推进 {row['move']}，守起涨低 {row['held']}，缩量回撤 {row['dry']}，放量突破 {breakout}")
    active = row["signal"]
    points = 15 if row["is_new"] else 10 if active else 0
    if not active and row["features"]["j"] is None:
        points = None
    add("signal", "买点状态", 15, points,
        f"{active['date']} {active['type']}" if active else "缺 J 值" if points is None else "无在途买点")
    if active and active["line"] < row["close"] < row["cap"]:
        ratio = (row["cap"] - row["close"]) / (row["close"] - active["line"])
        add("reward", "风险收益空间", 10, 10 if ratio >= 2 else 5 if ratio >= 1 else 0,
            f"前高与防线的收盘距离比 {ratio:.2f}，未计费用与跳空")
    else:
        add("reward", "风险收益空间", 10, None, "缺有效原防线或无可用上方前高")
    add("history", "历史检验", 10, *_history(row))
    warnings = [k for k in ("danger", "s1", "trap", "hot", "failed") if k in flags]
    if row["invalidated"]:
        warnings.append("信号失效")
    add("counter", "反面证据", 5, 0 if warnings else 5, "、".join(warnings) or "未见预设量价警报")
    coverage = sum(p["available"] for p in parts)
    value = sum(p["points"] for p in parts if p["points"] is not None) if coverage else None
    return dict(value=value, coverage=coverage, parts=parts, provisional=True)
