"""只用当前截点可见的版本，分开首发、预期和事后证据。"""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from math import isfinite

from quality_engine import _instant
import event_window
import quotes

LABELS = dict(announcement="公告", news="新闻", earnings="业绩", call="电话会",
              policy="政策", contract="合同", financing="再融资")
STATES = dict(release=("released", "已首发"), revision=("revised", "已修订"), withdrawn=("withdrawn", "已撤回"))


def _finite(value):
    result = float(value)
    if not isfinite(result):
        raise ValueError("预期差超出数值范围，请核对原始单位")
    return result


def _difference(left, right):
    return _finite(Decimal(str(left)) - Decimal(str(right)))


def _expectations(first, forecasts, strict):
    """只比较首发前最后一版。若该版撤去预期或换了口径，不回退到更早的数字。"""
    publication = _instant(first["known"])
    timeline, prior = [], []
    for raw in forecasts:
        reason = ""
        if _instant(raw["known"]) >= publication:
            reason = "首发同时或之后公布，不能回填"
        elif strict and (not raw.get("collected") or _instant(raw["collected"]) >= publication):
            reason = "首发前尚未采集，严格模式排除"
        elif raw["metric"] != first["metric"] or raw["unit"] != first["unit"]:
            reason = "指标或单位与首发不同"
        elif raw["value"] is None:
            reason = "缺预期值"
        row = dict(raw, eligible=not reason, reason=" · ".join(filter(None, (reason, raw.get("reason")))))
        timeline.append(row)
        if _instant(raw["known"]) < publication and (not strict or (
                raw.get("collected") and _instant(raw["collected"]) < publication)):
            prior.append(row)

    baseline = prior[-1] if prior and prior[-1]["eligible"] else None
    change = None
    notes = []
    if not baseline:
        notes.append("首发前最后一版预期不可用，未向前填值。" if prior else "未见首发前可用的市场预期。")
    else:
        if len(prior) > 1 and prior[-2]["eligible"]:
            change = _difference(baseline["value"], prior[-2]["value"])
        if not baseline.get("collected") or _instant(baseline["collected"]) >= publication:
            notes.append("预期虽已公开，但无法确认首发前已采集。请用严格模式对照。")
    actual = first["actual"]
    gap = ratio = None
    verdict = "缺少可比预期" if not baseline else "首发值未披露"
    if baseline and actual is not None:
        estimate = baseline["value"]
        gap = _difference(actual, estimate)
        if estimate > 0:
            ratio = _finite((Decimal(str(actual)) - Decimal(str(estimate))) / Decimal(str(estimate)))
        else:
            notes.append("预期为零或负数，仅列绝对差额，不计算相对百分比。")
        if gap == 0:
            verdict = "符合预期"
        elif first["direction"] == "neutral":
            verdict = "高于预期" if gap > 0 else "低于预期"
        else:
            better = (gap > 0) == (first["direction"] == "higher")
            verdict = "好于预期" if better else "弱于预期"
    return dict(expectations=timeline, baseline=baseline, expectation_change=change,
                gap=gap, surprise=ratio, verdict=verdict, warnings=notes)


def _interpret(item):
    """展示两侧证据和可推翻条件，不把价格路径解释成交易者动机。"""
    points = {p["offset"]: p for p in item["window"]["points"]}
    before, first = points[-5]["change"], points[1]["change"]
    positive = item["verdict"] == "好于预期"
    signals, counter = [], []
    if before is None:
        counter.append("缺前五个交易日的可比价格，无法核对是否提前上涨。")
    else:
        signals.append(f"披露前五个交易日复权价变化 {before:+.2%}。")
        pre_excess = points[-5]["excess"]
        if before > 0:
            if pre_excess is not None and pre_excess <= 0:
                counter.append("此前虽上涨但未跑赢基准，市场整体上涨也能解释这一表现。")
            else:
                signals.append("首发前已有上涨，需核对预期上调、同业行情和其他催化。")
        elif positive:
            counter.append("虽好于预期，前五日价格没有上涨，缺少提前上涨的证据。")
    if item["gap"] is None:
        counter.append("缺首发值或可比预期，不能把涨跌解释为超预期或低于预期。")
    if item["direction"] == "neutral":
        counter.append("指标没有单一利好方向，数值高低不自动代表利弊。")
    if first is None:
        counter.append("首个反应日价格不可用，不能断言消息兑现或反转。")
    else:
        signals.append(f"首个反应日相对基线 {first:+.2%}。")
        if positive and first <= 0:
            counter.append("首发好于预期但价格未上涨，需核对指引、估值及同日其他消息。")
        elif not positive and item["verdict"] == "弱于预期" and first > 0:
            counter.append("首发弱于预期但价格上涨，单项指标不足以解释定价。")
    reversals = []
    for n in (3, 5):
        later = points[n]["change"]
        if later is None or first is None:
            continue
        if (first > 0 > later) or (first < 0 < later):
            reversals.append(n)
            signals.append(f"第 {n} 个反应日相对基线 {later:+.2%}，与首日方向相反。")
    if reversals:
        if positive and before is not None and before > 0 and first > 0:
            signals.append("前期上涨、首日再涨后跌回基线以下。与预期提前反映的假设相容，仍需排除其他消息。")
        for offset in (1, *reversals):
            sample = points[offset]
            if sample["excess"] is None:
                counter.append(f"第 {offset} 个反应日缺同窗基准，不能排除市场整体反转。")
            elif sample["excess"] * sample["change"] <= 0:
                counter.append(f"第 {offset} 个反应日相对基准的变化不支持同方向反转，优先核查市场因素。")
        counter.append("若后续收盘重新回到首日方向，持续反转的判断不成立。")
    elif first is not None:
        if points[3]["change"] is None or points[5]["change"] is None:
            counter.append("后续窗口尚不完整，请等第三和第五个反应日收盘后复核。")
        else:
            counter.append("观察端点未见首日与后续收盘分处基线两侧，不能据此认定反转。")
    if item["overlaps"]:
        counter.append("同一观察区间还出现其他首发或更正，价格变化无法单独归因。")
    if item["window"]["session"] in ("during", "unknown"):
        counter.append("日线可能包含消息公布前的交易，需另查分时数据。")
    if item["status"] != "released":
        counter.append("后续修订或撤回可能影响价格，首发差额只用于历史复核。")
    if item["category"] in ("financing", "contract"):
        counter.append("另核约束力、定价、实际到账和新增股数。公告金额不能直接推算每股回报。")
    if item["category"] == "earnings":
        counter.append("另查下一期指引、现金流及非经常项目，单项业绩不能解释完整估值。")
    return dict(signals=signals, counter=counter, reversals=reversals)


def analyze(history, records, identity, benchmark, day, strict):
    notices, forecasts = defaultdict(list), defaultdict(list)
    for row in history:
        if row["kind"] == "event":
            notices[row["event"]].append(row)
        elif row["kind"] == "expectation":
            forecasts[row["event"]].append(row)
    firsts = {r["event"]: r for seq in notices.values() for r in seq if r["role"] == "release"}
    pending = sorted((set(notices) | set(forecasts)) - firsts.keys())
    # 用可见首发、后续更正和撤回查找时间重叠。转载不产生独立催化。
    dates = sorted((_instant(r["known"]), r["event"]) for rows in notices.values() for r in rows
                   if r["role"] != "repost" and r["event"] in firsts)
    keys = [d for d, _ in dates]
    closes = {}
    for r in records:
        if r["kind"] == "calendar" and r["market"] == identity["market"] and r["open"]:
            local = datetime.fromisoformat(r["date"] + "T" + r["close"])
            closes[r["date"]] = local.replace(tzinfo=quotes.zone(identity["market"], local.date()))
    items = []
    for key, first in sorted(firsts.items(), key=lambda x: (_instant(x[1]["known"]), x[0]), reverse=True):
        rows = notices[key]
        official = [r for r in rows if r["role"] != "repost"]
        latest = official[-1]
        withdrawn = any(r["role"] == "withdrawn" for r in official)
        status, status_label = STATES["withdrawn" if withdrawn else latest["role"]]
        info = _expectations(first, forecasts[key], strict)
        warnings = info["warnings"]
        if status == "withdrawn":
            warnings.append("本事件已撤回。保留历史首发差额，停止引用该结论。")
            if latest["role"] != "withdrawn":
                warnings.append("撤回后又见更正，需核实新公告，不能自动恢复原结论。")
            info["verdict"] = "已撤回"
        if len(official) > 1:
            warnings.append("后续版本单独展示，首发时刻、原始实际值和预期基准保持不变。")
        def consistent(r):
            return all(r[f] == first[f] for f in ("metric", "unit", "direction", "category"))
        if any(not consistent(r) for r in official[1:]):
            warnings.append("后续版本更换指标、单位、方向或类别，不能作同口径修订比较。")
        if info["gap"] is not None and any(
                r["role"] == "revision" and consistent(r) and r["actual"] is not None and
                (r["actual"] - info["baseline"]["value"]) * info["gap"] < 0 for r in official[1:]):
            warnings.append("后续修订已跨过事前预期，原差额方向被推翻。请核对更正原因。")
        if any(r["role"] == "repost" and (r["actual"], r["unit"], r["metric"]) !=
               (first["actual"], first["unit"], first["metric"]) for r in rows):
            warnings.append("有转载与首发数值或口径不一致，需核对原始出处。")
        window = event_window.analyze(records, identity, first, day, benchmark)
        # 按实际收盘时刻开左闭右。末端收盘后才公开的消息不能解释此前的变化。
        covered = [closes[p["date"]] for p in window["points"] if p["date"]]
        overlaps = []
        if len(covered) >= 2 and window["base_day"]:
            left, right = bisect_right(keys, min(covered)), bisect_right(keys, max(covered))
            overlaps = sorted({k for _, k in dates[left:right] if k != key})
        else:
            warnings.append("窗口缺少可对照的收盘端点，不能核验其他事件是否重叠。")
        related = sorted({k for r in official for k in r["related"] if k in firsts})
        if any(k not in firsts for r in official for k in r["related"]):
            warnings.append("部分关联事件尚无可见首发，未作为独立证据。")
        item = {f: first[f] for f in ("event", "category", "headline", "detail", "actual", "metric", "unit", "direction")}
        item.update(label=LABELS[first["category"]], release=first, latest=latest, status=status,
                    status_label=status_label, reposts=len(rows)-len(official), revisions=len(official)-1,
                    disclosures=rows, related=related, overlaps=overlaps, window=window, **info)
        item.update(_interpret(item))
        items.append(item)
    return items, pending
