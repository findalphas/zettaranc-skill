"""在留档判断和新可见行情之间做增量复核，不改写原报告。"""
from collections import Counter
from datetime import date, timedelta

from casebook import check, encoded, iso, sha
from engine import pct


def _snapshot(row):
    keys = ("id", "symbol", "kind", "basis", "region", "date", "close", "signal",
            "stage", "environment", "plan", "pools", "benchmark")
    return {k: row.get(k) for k in keys}


def _index(report):
    rows = report["rows"]
    check(all(iso(r["date"]) <= report["as_of"] for r in rows), "证券行情越过复盘截止日")
    index = {r["id"]: _snapshot(r) for r in rows}
    check(len(index) == len(rows), "每日复盘出现重复 ID")
    return index


def _fingerprint(bars):
    keys = ("date", "o", "h", "l", "c", "v", "_benchmark_close")
    return sha(encoded([[r.get(k) for k in keys] for r in bars]))


def _signal_key(signal):
    return tuple((signal or {}).get(k) for k in ("date", "type", "line"))


def _events(origin, bars):
    """从旧判断的防线开始，按先后顺序记录推进和首次终止。"""
    active = origin["signal"]
    progress = []
    for bar in bars:
        day = bar["date"]
        reason = None
        if bar["c"] <= active["line"]:
            reason = "收盘触线"
        elif bar.get("failed") or bar.get("danger"):
            reason = "结构风险"
        else:
            for event in bar.get("today", ()):
                if event["event"].endswith(("失效", "观察到期")):
                    reason = "观察到期" if event["event"].endswith("到期") else "规则失效"
                    break
        if reason:
            return progress, dict(date=day, reason=reason, signal=active, close=bar["c"])
        step = bar.get("active")
        if step and step["date"] == day and step["step"] == active["step"] + 1:
            progress.append(step)
            active = step
    return progress, None


def _assessment(old, new, bars, digest):
    if any(old[k] != new[k] for k in ("symbol", "kind", "region", "basis", "benchmark")):
        return dict(status="不可比", summary="身份、基准或价格口径变化，另立观察记录")
    base, end = old["date"], new["date"]
    if end < base:
        return dict(status="不可比", summary="当前行情早于原观察日")
    past = [b for b in bars if b["date"] <= base]
    path = [b for b in bars if base < b["date"] <= end]
    if not past or past[-1]["date"] != base or bars[-1]["date"] != end:
        return dict(status="缺历史", summary="缺少起点或终点，不能验证原判断")
    if any(a["date"] >= b["date"] for a, b in zip(bars, bars[1:])):
        return dict(status="不可比", summary="历史日期重复或倒序")
    if any(b.get("_calendar_gap") for b in path):
        return dict(status="缺历史", summary="跨过行情缺口，终止日期待核")
    before = past[-1]
    if (old["close"] != before["c"] or new["close"] != bars[-1]["c"]
            or digest and _fingerprint(past[-21:]) != digest
            or "active" in before and _signal_key(before["active"]) != _signal_key(old["signal"])):
        return dict(status="历史变化", summary="历史行情或重算信号不一致，保留原判断，暂停验证")
    if not path:
        return dict(status="无新交易日", summary="沿用同一交易日，未新增观察")
    change = pct(new["close"], old["close"])
    reasons = []
    bench = None
    if before.get("_benchmark_close") and path[-1].get("_benchmark_close"):
        bench = pct(path[-1]["_benchmark_close"], before["_benchmark_close"])
        if bench < 0 and change < 0:
            reasons.append("与基准同跌")
        if change < bench:
            reasons.append("表现落后基准")
    if old["environment"] != new["environment"]:
        reasons.append("环境切换")
    if old["stage"] != new["stage"]:
        reasons.append("阶段变化")
    origin = old["signal"]
    progress, terminal = _events(old, path) if origin else ([], None)
    if terminal:
        status = "到期" if terminal["reason"] == "观察到期" else "失效"
        reasons.append(terminal["reason"])
    elif progress:
        status = "推进"
    elif origin:
        status = "在途" if _signal_key(origin) == _signal_key(new["signal"]) else "待核"
    else:
        status = "新触发" if new["signal"] else "无在途信号"
    summary = [f"{base} 至 {end} 收盘 {change:+.2f}%"]
    if bench is not None:
        summary.append(f"相对基准 {change-bench:+.2f} 个百分点")
    if origin:
        summary.append(f"原 {origin['type']} 防线 {origin['line']:g}")
    summary.extend(f"{s['date']} 推进至 {s['type']}" for s in progress)
    if terminal:
        summary.append(f"{terminal['date']} {terminal['signal']['type']} {status}")
        if new["signal"]:
            summary.append("后续信号另计")
    elif status != "推进":
        summary.append(status)
    if reasons:
        summary.append("、".join(reasons))
    return dict(status=status, summary="，".join(summary), sessions=len(path),
                return_pct=change, benchmark_pct=bench, excess=change-bench if bench is not None else None,
                progress=progress, terminal=terminal, observations=reasons)


def compare(previous, report, histories):
    """按证券 ID 对照上次存档。缺席时仅携带未结束信号，恢复后沿旧线复查。"""
    current = _index(report)
    prior = previous or {}
    check(not previous or iso(previous["as_of"]) < iso(report["as_of"]), "前次报告须早于此次复盘")
    memory = prior.get("tracking", {})
    originals = dict(memory.get("pending", {}))
    if previous:
        originals.update(_index(previous))
    pending, snapshots, changes = {}, {}, []
    for key in sorted(set(originals) | set(current)):
        old, new = originals.get(key), current.get(key)
        digest = memory.get("snapshots", {}).get(key)
        if not new:
            if old["signal"]:
                pending[key] = old
                if digest:
                    snapshots[key] = digest
            result = dict(status="缺席", summary="本期未覆盖，不能判定为失效或清仓")
        else:
            bars = [x for x in histories.get(key, ()) if x["date"] <= new["date"]]
            if bars:
                snapshots[key] = _fingerprint(bars[-21:])
            if old:
                result = _assessment(old, new, bars, digest)
            else:
                result = dict(status="首见", summary="首次记录，暂无前次判断可检验")
        note = report.get("review_notes", {}).get(key)
        changes.append(dict(result, id=key, symbol=(new or old)["symbol"], original=old,
                            current=new, review_note=note))
    return dict(previous=prior.get("as_of"), changes=changes, pending=pending, snapshots=snapshots,
                counts=dict(Counter(x["status"] for x in changes)),
                observations=dict(Counter(o for x in changes for o in x.get("observations", ()))))


def _counts(counter):
    return "，".join(f"{k} {v} 次" for k, v in sorted(counter.items())) or "暂无记录"


def _text(value):
    # 人工备注只作为单行引用，屏蔽 Markdown 表格、链接和内嵌标签。
    return " ".join(str(value).split()).translate(str.maketrans("|[]<>", "｜［］＜＞"))


def account_checks(chosen):
    """只统计当期可见的持仓事实，不以触线推定已经交易。"""
    checks = []
    seen = set()
    for report in chosen:
        account = report.get("portfolio")
        if not account:
            continue
        day = report["as_of"]
        state = account["reconciliation"]["status"]
        if state != "matched":
            checks.append(dict(day=day, item="对账", detail="对账有差异" if state == "mismatch" else "未独立对账"))
        if state == "mismatch":
            continue
        for lot in account["lots"]:
            for key, reason in (("hit", "收盘触线"), ("deadline", "观察期未盈利"), ("back", "回到成本")):
                stamp = lot[key]
                token = (lot["id"], key, stamp)
                if stamp and stamp <= day and token not in seen:
                    seen.add(token)
                    checks.append(dict(day=day, item=lot["symbol"]+" "+lot["id"], detail=stamp+" "+reason))
        for currency, totals in account["currencies"].items():
            for detail in totals["alerts"]:
                checks.append(dict(day=day, item=currency, detail=detail))
    return checks


def period(reports, end, frequency):
    """按报告日期归入本周或本月，截点后的报告不参与。"""
    check(frequency in ("week", "month"), "周期仅支持 week 或 month")
    day = date.fromisoformat(end)
    start = str(day - timedelta(days=day.weekday()) if frequency == "week" else day.replace(day=1))
    chosen = sorted((r for r in reports if start <= iso(r["as_of"]) <= end), key=lambda r: r["as_of"])
    dates = [r["as_of"] for r in chosen]
    check(len(set(dates)) == len(dates), "同一日期存在多份报告")
    states, observations, markets = Counter(), Counter(), Counter()
    timeline, events, notes = [], [], []
    for report in chosen:
        d = report["as_of"]
        index = _index(report)
        markets.update((x["environment"] or "未知") for x in index.values())
        tracking = report.get("tracking", {})
        check(not tracking.get("previous") or tracking["previous"] < d, "前次报告日期异常")
        changes = tracking.get("changes", [])
        daily = Counter(x["status"] for x in changes)
        states.update(daily)
        failures = len(report.get("failures", []))
        timeline.append(dict(date=d, covered=len(index), failed=failures, changes=dict(daily),
                             partial=bool(report.get("partial") or failures)))
        for change in changes:
            observations.update(change.get("observations", []))
            if change["status"] in ("推进", "失效", "到期", "历史变化", "待核", "缺历史", "不可比"):
                events.append(dict(date=d, id=change["id"], symbol=change["symbol"],
                                   status=change["status"], summary=change["summary"]))
        notes.extend(dict(date=d, id=k, note=v) for k, v in sorted(report.get("review_notes", {}).items()))
    title = "周度" if frequency == "week" else "月度"
    checks = account_checks(chosen)
    result = dict(start=start, end=end, frequency=frequency, dates=dates, count=len(dates), account_checks=checks,
                  partial_days=sum(t["partial"] for t in timeline), timeline=timeline,
                  counts=dict(states), observations=dict(observations), environments=dict(markets),
                  events=events, review_notes=notes)
    lines = [f"# {title}判断复核　{start} 至 {end}", "",
             f"已有 {len(dates)} 份日报，其中 {result['partial_days']} 份覆盖不完整。"
             "只统计已存档报告，缺报日期不补值。", ""]
    if not dates:
        lines.append("本期没有可用日报，无法汇总。")
    else:
        lines.extend(["## 每日覆盖", "", "|日期|证券数|失败数|完整性|复核记录|", "|---|---|---|---|---|"])
        for t in timeline:
            flag = "部分" if t["partial"] else "完整"
            lines.append(f"|{t['date']}|{t['covered']}|{t['failed']}|{flag}|{_counts(t['changes'])}|")
        lines += ["", "## 变化与反证", "", "复核状态按证券及报告日计数，" + _counts(states) + "。",
                  "环境按证券截面计数，" + _counts(markets) + "。",
                  "可观察因素可同时出现，" + _counts(observations) + "。", ""]
        lines += [f"- {e['date']}　{_text(e['symbol'])}　{_text(e['summary'])}" for e in events]
        lines += ["", "## 持仓与执行核对", ""]
        lines += [f"- {x['day']}　{_text(x['item'])}　{_text(x['detail'])}" for x in checks] or ["没有可列示的持仓提醒。"]
        lines += ["", "## 人工复核", ""]
        lines += [f"- {n['date']}　{_text(n['id'])}　{_text(n['note'])}" for n in notes] or ["尚无人工归因记录。"]
        lines += ["", "按本期获知日归档，比较起点可能早于本期。相关变化不能证明因果关系，"
                  "收盘变动不含交易成本和可成交性。判断失效不等同于执行失误。"]
    return result, "\n".join(lines) + "\n"
