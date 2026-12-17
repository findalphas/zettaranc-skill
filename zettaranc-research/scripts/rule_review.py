"""B2 量能门槛的配对复核。固定普通 B1 起点和退出日，只读本地样本。"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import study
from casebook import VERSION, check, encoded, sha
from engine import indicators, load_bars, signals
from execution import Simulator
from quotes import instant, localday
from study_stats import describe, mean, sign_test


def _examples(end):
    # 采集日期见 references/replay.md。原样本未记录盘中可见时刻。
    folder = study.DEFAULT.parent / "examples"
    for symbol in ("600362", "601138"):
        paths = {"stock": folder / ("sh" + symbol + ".csv"), "market": folder / "sh000300.csv"}
        bars = {k: load_bars(path, end) for k, path in paths.items()}
        meta = dict(id=symbol, symbol=symbol+".SH", benchmark="000300.SH", region="CN",
                    group="CN/EQUITY/qfq", delisted=None, observed_day="2026-12-14",
                    hashes={k: sha(path.read_bytes()) for k, path in paths.items()})
        yield meta, bars, {}


def _stage(rows, i, sim):
    """只跟踪原 B2 的两个确认日。B3 成立后不把其失效计回 B2。"""
    line = rows[i]["active"]["line"]
    step = 0
    for k in range(sim.index[rows[i]["date"]]+1, len(sim.days)):
        day = sim.days[k]
        if sim.flags.get(day) == "halt":
            continue
        step += 1
        if (i+step >= len(rows) or rows[i+step]["date"] != day or
                (sim.plan["require_flags"] and day not in sim.flags)):
            return "unknown", None
        r = rows[i+step]
        if r["c"] <= line or r["failed"] or r["danger"]:
            return "invalidated", day
        if r["b3"]:
            return "advanced", day
        if step == 2:
            return "unconfirmed", day
    return "unknown", None


def _branch(rows, i, market, sector, mode, sim, threshold):
    # 已按完整历史计算指标。用引擎的 90 根预热区从同一个普通 B1 重启，
    # 防止前一轮确认或失效的差异改变下一批可比起点。
    if threshold:
        segment = [r.copy() for r in rows[i-90:i+8]]
        signals(segment, market, sector, mode, volume_floor=(100 + threshold)/100)
        check(segment[90]["b1"], "未复现普通 B1 起点")
    else:
        segment = rows
    origin = 90 if threshold else i
    outcome = study.waiting(sim, segment, origin)
    if outcome.get("confirm"):
        j = next(k for k in range(origin+1, origin+6)
                 if segment[k]["date"] == outcome["confirm"])
        stage, day = _stage(segment, j, sim)
        outcome.update(ratio=segment[j]["dayvol"], line=segment[j]["active"]["line"],
                       next_stage=stage, stage_day=day)
    return outcome


def _replay(meta, bars, flags, plan, thresholds):
    days = {role: [r.copy() for r in series if r["date"] <= plan["end"] and
                   not (role == "stock" and flags.get(r["date"]) == "halt")]
            for role, series in bars.items()}
    rows = days["stock"]
    market, sector = indicators(days["market"]), indicators(days.get("sector", []))
    check(len(rows) >= 91 and market, "截点内需至少 91 根标的日线及 61 根基准日线")
    mode = "cn" if meta["region"] == "CN" else "other"
    indicators(rows)
    signals(rows, market, sector, mode)
    sim = Simulator(days, flags, plan, meta["delisted"])
    gaps = [r["date"] for r in rows if r["date"] not in sim.index]
    for i in range(90, len(rows)):
        bar = rows[i]
        day = bar["date"]
        if not bar["b1"] or day < plan["test_start"]:
            continue
        status = sim.window(day, "B1") if day in market else "no_calendar"
        if not status and plan["require_flags"] and day not in flags:
            status = "unknown_origin"
        if not status and any(day < d <= sim.days[sim.reserved["B1"]] for d in gaps):
            status = "no_calendar"
        row = dict(group=meta["group"], id=meta["id"], date=day, status=status or "eligible")
        if not status:
            row["base"] = _branch(rows, i, market, sector, mode, sim, 0)
            row["variants"] = {str(t): _branch(rows, i, market, sector, mode, sim, t)
                               for t in thresholds}
            row["planned"] = sim.days[sim.index[day]+1+plan["horizon"]]
        yield row


def _compare(events, group, threshold, plan, family):
    pairs, changes = [], []
    loss = Counter()
    for row in events:
        if row["group"] != group:
            continue
        if row["status"] != "eligible":
            loss[row["status"]] += 1
            continue
        left, right = row["base"], row["variants"][str(threshold)]
        if any(x["status"] not in ("filled", "cash") for x in (left, right)):
            loss[left["status"] + "/" + right["status"]] += 1
            continue
        item = dict(id=row["id"], date=row["date"], base=left.get("confirm"),
                    candidate=right.get("confirm"), delta=right["net"]-left["net"])
        pairs.append((item, left, right))
        if item["base"] != item["candidate"]:
            changes.append(item)

    def details(idx):
        values = [dict(p[idx], id=p[0]["id"]) for p in pairs]
        return dict(describe(values), strategy_net=mean(v["net"] for v in values),
                    cash=sum(v["status"] == "cash" for v in values),
                    stages=dict(Counter(v["next_stage"] for v in values if "next_stage" in v)))

    delta = mean(p[0]["delta"] for p in pairs)
    months = defaultdict(list)
    for item, _, _ in pairs:
        months[item["date"][:7]].append(item["delta"])
    n, positive, prob = sign_test(map(mean, months.values()))
    adjusted = min(1., prob*family) if n else None
    ids = len({c["id"] for c in changes})
    years = len({c["date"][:4] for c in changes})
    label, reason = "证据不足", "分歧样本、标的、年度或非平局月份未达门槛"
    if (len(changes) >= plan["min_trades"] and ids >= plan["min_ids"]
            and years >= plan["min_folds"] and n >= plan["min_months"]):
        reason = "配对差异的方向与校正后月度检验未共同支持结论"
        if adjusted <= plan["alpha"] and delta * (2*positive - n) > 0:
            label = "探索性改善" if delta > 0 else "探索性落后"
            reason = "仅限所选计划与样本，需用独立数据复核"
    return dict(group=group, threshold=threshold, n=len(pairs), excluded=dict(loss),
                changed=len(changes), ids=ids, years=years, months=n, positive=positive,
                adjusted=adjusted, label=label, reason=reason, delta=delta,
                base=details(1), candidate=details(2),
                best=max((c for c in changes if c["delta"] > 0), key=lambda c:c["delta"], default=None),
                worst=min((c for c in changes if c["delta"] < 0), key=lambda c:c["delta"], default=None))


def evaluate(end, thresholds=(10, 20), *, manifest=None, plan=None, strict=False):
    """end 为 YYYYMMDD，thresholds 为相对昨日的整数增量百分数。"""
    check(isinstance(end, str) and len(end) == 8 and end.isascii() and end.isdigit(),
          "截止日应为 YYYYMMDD")
    cutoff = datetime.strptime(end, "%Y%m%d").date()
    check(isinstance(thresholds, (tuple, list)) and 1 <= len(thresholds) <= 20 and
          all(type(x) is int and 0 < x <= 1000 for x in thresholds) and
          len(set(thresholds)) == len(thresholds), "请提供 1 至 20 个互异的整数增量百分数，范围 1 至 1000")
    check(type(strict) is bool, "strict 应为布尔值")
    path = Path(plan) if plan is not None else study.DEFAULT
    manifest_hash = None
    if manifest is None:
        p, datasets = study.read_plan(path), _examples(cutoff)
    else:
        lock, datasets = study.prepare(Path(manifest), path, cutoff=cutoff)
        p = lock["plan"]
        manifest_hash = lock["manifest"]
    plan_hash = sha(encoded(p))
    p = dict(p, end=min(p["end"], cutoff.isoformat()), require_flags=p["require_flags"] or strict)
    check(p["test_start"] <= p["end"], "截止日早于计划的检验起点")
    events, inputs = [], []
    for meta, bars, flags in datasets:
        observed = meta.get("observed_day") or str(localday(meta["region"], instant(meta["observed_at"])))
        if strict:
            check(observed <= str(cutoff), "历史快照晚于请求截止日")
            check(flags, "严格核验需要本地交易状态表")
        # 保留全文件指纹供复算，不能把检验期之后的退市信息带入报告。
        if meta["delisted"] and meta["delisted"] > p["end"]:
            meta = dict(meta, delisted=None)
        meta_view = {k:meta[k] for k in ("id","symbol","group","benchmark","hashes","delisted")}
        last = {k:max((r["date"] for r in series if r["date"] <= p["end"]), default=None)
                for k, series in bars.items()}
        inputs.append(dict(meta_view, observed_day=observed, last=last))
        events.extend(_replay(meta, bars, flags, p, thresholds))
    groups = sorted({m["group"] for m in inputs})
    family = len(groups) * len(thresholds)
    stats = [_compare(events, g, t, p, family) for g in groups for t in thresholds]
    files = [Path(__file__)] + [study.HERE / (x+".py") for x in
                                ("study","engine","price_math","execution","study_stats","casebook","metrics","quotes")]
    result = dict(version=VERSION, rule="B2", end=end, thresholds=list(thresholds), plan=p, inputs=inputs,
                  manifest_sha256=manifest_hash, plan_sha256=plan_hash,
                  strict=strict, teaching=manifest is None, events=events, comparisons=stats,
                  code={f.name:sha(f.read_bytes()) for f in files})
    result["fingerprint"] = sha(encoded(result))
    return result


def _num(value):
    return "—" if value is None else f"{value:+.3f}"


def render(result):
    p = result["plan"]
    lines = ["## B2 量能门槛复核", "",
             f"请求截止 {result['end']}，检验区间 {p['test_start']} 至 {p['end']}。"
             f"共 {len(result['inputs'])} 个标的，最后有效标的日线最晚到 "
             f"{max(x['last']['stock'] for x in result['inputs'])}。",
             "固定同一个普通 B1，只改变 B2 相对昨日的量能要求。基线要求增量大于零。"
             "最多等五根，确认后下一开盘买入，无确认或无持有期按现金零回报。"
             f"统一在 B1 次日开盘后第 {p['horizon']} 个基准交易日开盘退出，最多延卖 {p['max_delay']} 日。"
             f"单边费用 {p['fee_bps']}、滑点 {p['slippage_bps']}、卖出税 {p['sell_tax_bps']} 个基点。",
             "", "|分组|增量至少|有效配对|分歧|基线成交|候选成交|基线均值 %|候选均值 %|净差（百分点）|证据|",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for x in result["comparisons"]:
        a, b = x["base"], x["candidate"]
        lines.append(f"|{x['group']}|{x['threshold']}%|{x['n']}|{x['changed']}|{a['n']}|{b['n']}|"
                     f"{_num(a['strategy_net'])}|{_num(b['strategy_net'])}|{_num(x['delta'])}|{x['label']}|")
    lines.extend(["", "均值包含未确认的现金窗口。净差为候选减基线。忽略重叠起点，跨年、留出不足或无法确认成交的窗口不计入配对。"
                  "B2 失效只观察后两根的收盘触线与结构风险，推进至 B3 后停止跟踪。此处按期退出，不以失效日代替卖出日。", ""])
    for x in result["comparisons"]:
        a, b = x["base"], x["candidate"]
        losses = "、".join(f"{k} {v}" for k,v in sorted(x["excluded"].items())) or "无"
        lines.append(f"- {x['group']} 增量至少 {x['threshold']}%。{x['reason']}。分歧覆盖 {x['ids']} 个标的、"
                     f"{x['years']} 年、{x['months']} 个非平局月。基线与候选失效分别为 "
                     f"{a['stages'].get('invalidated',0)}、{b['stages'].get('invalidated',0)} 次。排除项为 {losses}。")
        for name, key in (("改善案例","best"), ("反面案例","worst")):
            e = x[key]
            if e:
                lines.append(f"  - {name}　{e['id']} 的 {e['date']}。基线 {e['base'] or '现金'}，"
                             f"候选 {e['candidate'] or '现金'}，配对差 {_num(e['delta'])} 个百分点。")
            else:
                lines.append(f"  - {name}　样本内未观察到。")
    lines.append("")
    if result["teaching"]:
        lines.append("内置教学样本是工业富联、江西铜业与沪深 300。采集于 2026-12-14，标的前复权数据截至 2026-10-30。案例经过挑选，不能推算全市场表现。")
    if result["strict"]:
        lines.append("已核对快照不晚于请求日，并要求逐日交易状态。采集时间按市场当地日期判断。")
    if any(item["observed_day"] > p["end"] for item in result["inputs"]):
        lines.append("包含检验终点之后采集的快照，仅按历史日线回算。")
    if not p["require_flags"]:
        lines.append("未提供交易状态的日期按有价可成交估算。")
    lines.extend(["按日线截断不能还原当时可见的复权因子。按 B1 月份计算配对差符号，按分组和门槛个数校正。"
                  "分歧门槛沿用研究计划。多次试验仍有选择偏差，仅用于探索，不修改现行规则。",
                  "", f"复算指纹　{result['fingerprint']}"])
    return "\n".join(lines)+"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    parser.add_argument("--end", required=True, help="YYYYMMDD")
    parser.add_argument("--thresholds", nargs="+", type=int, default=[10,20], help="整数百分数")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = vars(parser.parse_args())
    output_json = args.pop("json")
    try:
        result = evaluate(**args)
    except (ValueError, TypeError, KeyError, OSError, IndexError, csv.Error) as exc:
        parser.error(str(exc))
    print(encoded(result).decode() if output_json else render(result), end="\n" if output_json else "")


if __name__ == "__main__":
    main()
