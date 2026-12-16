"""按当期股票池回放九组实验，分市场分别结算。"""
import argparse
import csv
from contextlib import nullcontext
from collections import Counter
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from casebook import VERSION, check, encoded, sha
from cohort_book import Book, factors, reference, simple_hold, window
import cohort_data as data
from cohort_data import demo
from engine import environment
from quotes import MARKETS

NAMES = {"A": "基准持有", "B": "行业龙头等权", "C": "低 J", "D": "完整 B1", "E": "加市场",
         "F": "加行业", "G": "加破位退出", "H": "加动态仓位", "I": "加质量估值"}
STATES = {"focus": "重点", "watch": "候选", "reject": "淘汰", "delist": "退市",
          "unconfirmed": "未证实", "expired": "已过期"}


def fingerprint(value):
    return sha(value.encode("utf8") if isinstance(value, str) else encoded(value))


def choice(row, state, signal, market, sector, mode):
    """只读截至判断日的资料；0 为明确过滤，None 表示资料不够。"""
    sizes = dict.fromkeys("BCDEFGHI", 0.)
    if state not in ("watch", "focus"):
        return sizes, STATES[state]
    sizes["B"] = None if row["leader"] is None else float(row["leader"])
    if not signal:
        sizes.update(dict.fromkeys("CDEFGHI"))
        return sizes, "缺日线或连续预热不足"
    sizes["C"] = None if signal["j"] is None else float(signal["j"] < 13)
    if signal["j"] is None:
        sizes.update(dict.fromkeys("DEFGHI"))
        return sizes, "J 未定义"
    if not signal["b1"]:
        return sizes, "未触发：" + "、".join(signal["failed"])
    sizes["D"] = 1.
    if not market:
        sizes.update(dict.fromkeys("EFGHI"))
        return sizes, "缺基准环境"
    if environment(market, None, mode)[0] == "防守":
        return sizes, "环境防守"
    sizes["E"] = 1.
    if not sector:
        sizes.update(dict.fromkeys("FGHI"))
        return sizes, "缺行业数据"
    if sector["r20"] <= market["r20"]:
        return sizes, "行业未跑赢基准"
    sizes["F"] = sizes["G"] = 1.
    # 单笔计划损失上限取分配金额的 1%，按已知收盘价与防线距离估算。
    gap = 1-signal["line"]/signal["c"]
    sizes["H"] = min(1., .01/gap) if gap > 0 else 0.
    if gap <= 0:
        return sizes, "防线距离为零"
    if row["quality"] is None or row["fair_value"] is None:
        sizes["I"] = None
        return sizes, "缺质量或当时估值"
    if not row["quality"] or signal["c"] > row["fair_value"]:
        return sizes, "质量或估值未通过"
    sizes["I"] = sizes["H"]
    return sizes, "全部通过"


def observed(panel, dates, costs, strict, delist):
    """未选中对象的同窗两端净变动，仅作反例检索，不进入成交或资金曲线。"""
    first, last = dates[0], dates[-1]
    x, y = panel.get(first), panel.get(last)
    if not x or not y or x["late"] or y["late"] or delist and last >= delist:
        return None
    if strict and (not x["status"] or not y["status"]):
        return None
    if x["status"] in ("halt", "limit_up") or y["status"] in ("halt", "limit_down"):
        return None
    return 100*(y["o"]*costs[1]/(x["o"]*costs[0])-1)


def compact(trade):
    return {k: v for k, v in trade.items() if k != "marks"}


def difference(a, b):
    return None if a is None or b is None else a-b


def evaluate(days, group, panels, signals, refs, region, plan, detail, archive, part):
    """先决定每个子账户的名单与权重，再按相同时间窗口计算个体路径。"""
    benchmark = panels[group["benchmark"]]
    horizon, strict, costs = plan["horizon"], plan["require_flags"], factors(plan)
    members = group["members"]
    mode = "cn" if region == "CN" else "other"
    books = {g: Book(days, horizon) for g in "BCDEFGHI"}
    benchmark_result = reference(simple_hold(benchmark, days, costs, strict))
    archives, failures, missing, rejections = [], [], [], []
    states, reasons = Counter(), Counter()
    triggers = candidates = observed_n = matured_b1 = b1_losses = 0
    delisting = {k: min((max(v["since"], v["known_on"]) for v in history
                         if v["decision"] == "delist"), default=None) for k, history in members.items()}
    for i, d in enumerate(days):
        period = days[i+1:i+2+horizon]
        valid = len(period) == horizon+1
        selections, forward = {g: {} for g in books}, {}
        market = refs[group["benchmark"]].get(d)
        for ident, history in members.items():
            row, state = data.at(history, d)
            if not row:
                continue
            states[state] += 1
            symbol = row["symbol"]
            signal = signals[ident].get(d)
            sector = refs.get(row["sector"], {}).get(d)
            sizes, reason = choice(row, state, signal, market, sector, mode)
            reasons[reason] += 1
            active = state in ("watch", "focus")
            candidates += int(active)
            b1 = bool(active and signal and signal["b1"])
            triggers += int(b1)
            matured_b1 += int(valid and b1)
            panel = panels.get(symbol, {})
            result = None
            trades = {}
            if valid and (active or state == "reject" or detail or archive):
                result = observed(panel, period, costs, strict, delisting[ident])
                if active:
                    forward[ident] = result
                    observed_n += int(result is not None)
                    for g, scale in sizes.items():
                        if scale is None:
                            books[g].missing_signal += 1
                        elif scale:
                            style = "stop" if g in "GHI" else "hold"
                            if style not in trades:
                                line = signal["line"] if style == "stop" else None
                                trades[style] = window(panel, period, costs, line, strict, delisting[ident])
                            selections[g][ident] = (scale, trades[style])
            failed = b1 and result is not None and result < 0
            b1_losses += int(failed)
            gap = active and (not signal or any(t["status"] == "unknown" for t in trades.values()))
            take_reject = state == "reject" and result is not None
            if (detail or archive or (failed and len(failures) < 12) or (gap and len(missing) < 12)
                    or (take_reject and len(rejections) < 12)):
                audit = dict(market=region, split=part, date=d, id=ident, symbol=symbol, state=state, reason=reason,
                             record=row, sizes=sizes, signal=signal, b1=b1,
                             environment=environment(market, sector, mode)[0],
                             sector_excess=sector["r20"]-market["r20"] if sector and market else None,
                             after=dict(complete_window=valid, start=period[0] if valid else None,
                                        end=period[-1] if valid else None, endpoint_pct=result,
                                        trades={k: compact(t) for k, t in trades.items()}))
                if archive:
                    archive(audit)
                if detail:
                    archives.append(audit)
                for ok, target in ((failed, failures), (gap, missing), (take_reject, rejections)):
                    if ok and len(target) < 12:
                        target.append(audit)
        if valid:
            controls = {}
            for g, book in books.items():
                for _, trade in selections[g].values():
                    n = trade.get("sessions")
                    if n and n not in controls:
                        controls[n] = window(benchmark, period[:n+1], costs, strict=strict)
                book.step(i, selections[g], forward, controls)
    groups = {"A": benchmark_result}
    for g, book in books.items():
        groups[g] = book.report(days, horizon, benchmark_result["net_pct"], detail)
    contributions = {}
    for current, previous in zip("DEFGHI", "CDEFGH"):
        before, after = groups[previous], groups[current]
        contributions[current+"-"+previous] = {
            k: difference(after[k], before[k]) for k in
            ("net_pct", "drawdown_pct", "cash_pct", "turnover", "costs_pct", "trades")}
    return dict(first=days[0] if days else None, last=days[-1] if days else None,
                sessions=len(days), windows=max(0, len(days)-horizon-1), candidates=candidates,
                b1=triggers, mature_b1=matured_b1, b1_losses=b1_losses, observed=observed_n,
                states=dict(states), reasons=dict(reasons), groups=groups, contributions=contributions,
                failures=failures, missing=missing, rejections=rejections, archive=archives)


def analyze_market(region, group, panels, plan, detail, archive):
    benchmark = group["benchmark"]
    check(panels.get(benchmark), "缺少基准日线 " + benchmark)
    calendar = list(panels[benchmark])
    refs = {benchmark: data.features(panels[benchmark], calendar, region)}
    signals = {}
    extras = absent = assumed = late = 0
    for ident, history in group["members"].items():
        panel = panels.get(history[0]["symbol"], {})
        absent += int(not panel)
        extras += len(panel.keys()-panels[benchmark].keys())
        signals[ident] = data.features(panel, calendar, region, refs[benchmark])
        for row in history:
            sec = row["sector"]
            if sec and sec not in refs:
                refs[sec] = data.features(panels.get(sec, {}), calendar, region)
    used = set(refs) | {history[0]["symbol"] for history in group["members"].values()}
    for sym in used:
        for r in panels.get(sym, {}).values():
            assumed += int(not r["status"])
            late += int(r["late"])
    result = dict(benchmark=benchmark, currency=MARKETS[region][1], ids=len(signals), absent=absent,
                  outside_calendar=extras, assumed=assumed, late=late, pool=group["members"])
    days = [d for d in calendar if d >= plan["start"]]
    for key in ("train", "test"):
        split = [d for d in days if (d < plan["test_start"]) == (key == "train")]
        result[key] = evaluate(split, group, panels, signals, refs, region, plan, detail, archive, key)
    return result


def run(prices, pool, *, start, test_start, end, horizon=20, fee_bps=5, slippage_bps=5,
        sell_tax_bps=0, source="用户 CSV", basis="adjusted", detail=False, require_flags=False, archive=None):
    check(data.day(start) < data.day(test_start) <= data.day(end), "请检查校准、留出与截止日期")
    check(type(horizon) is int and 1 <= horizon <= 250, "窗口须为 1 至 250 个交易日")
    for x in (fee_bps, slippage_bps, sell_tax_bps):
        check(type(x) in (float, int) and 0 <= x <= 1000, "每项成本须为 0 至 1000 基点")
    check(type(require_flags) is bool and type(detail) is bool, "明细和交易状态开关必须为布尔值")
    check(isinstance(source, str) and source.strip() and isinstance(basis, str) and basis.strip(),
          "请说明来源和价格口径")
    check(isinstance(prices, (list, str)) and isinstance(pool, (list, str)), "需要两份 CSV 或记录数组")
    groups = data.pool_records(pool, end)
    panels = data.prices(prices, end)
    fingerprint_files = ("cohort.py", "cohort_data.py", "cohort_book.py", "engine.py", "metrics.py", "quotes.py")
    plan = dict(start=start, test_start=test_start, end=end, horizon=horizon, fee_bps=float(fee_bps),
                slippage_bps=float(slippage_bps), sell_tax_bps=float(sell_tax_bps), source=source, basis=basis,
                require_flags=require_flags, version=VERSION, pool_sha256=fingerprint(pool),
                prices_sha256=fingerprint(prices), rules={f:sha(Path(__file__).with_name(f).read_bytes())
                                                        for f in fingerprint_files})
    markets = {k: analyze_market(k, groups[k], panels, plan, detail, archive) for k in sorted(groups)}
    warnings = ["时间留出与事前独立验证有区别。名单、行情修订和交易状态的真实性须另核。",
                "资料不足按对应条件留现金，无法结算则不报该组累计指标。全程持现不能证明策略有效。",
                "相邻窗口可能重叠。贡献受筛选、仓位和路径共同影响，不是因果估计。"]
    return dict(version=VERSION, plan=plan, sha256=sha(encoded(plan)), markets=markets, warnings=warnings)


def fmt(x):
    return "—" if x is None else f"{x:.2f}"


def label(value):
    return " ".join(str(value).split()).replace("|", "｜").replace("<", "＜").replace(">", "＞").replace("[", "［")


def render(result):
    p = result["plan"]
    labels = ["# 历史股票池与九组对照实验", "",
              f"来源 {label(p['source'])}　·　价格 {label(p['basis'])}　·　V{p['version']}",
              f"校准从 {p['start']} 开始，留出从 {p['test_start']} 开始，截至 {p['end']}。"
              f"收盘判断，次开进入，{p['horizon']} 个交易日后开盘退出，防线组可提前退出。"
              f"单边手续费和滑点分别为 {p['fee_bps']}、{p['slippage_bps']} 基点，卖出另计 {p['sell_tax_bps']} 基点。",
              ("要求完整交易状态。" if p["require_flags"] else "未提供交易状态时假定可成交。"),
              "标的和基准采用同一成本。金额指标按市场本币分别累计，禁止跨市场直接相加。", ""]
    for region, market in result["markets"].items():
        labels += [f"## {region} · {market['currency']} · {market['benchmark']}", "",
                   f"{market['ids']} 个身份，其中 {market['absent']} 个没有价格。"
                   f"未提供交易状态 {market['assumed']} 行，迟录 {market['late']} 行，"
                   f"标的落在基准日历外 {market['outside_calendar']} 行。", ""]
        for part, title in (("test", "留出"), ("train", "校准")):
            split = market[part]
            labels += [f"### {title} · {split['first'] or '无'} 至 {split['last'] or '无'}", "",
                       f"{split['sessions']} 个基准日，{split['windows']} 个完整窗口，"
                       f"{split['candidates']} 个候选证券日，{split['b1']} 次 B1，"
                       f"其中 {split['mature_b1']} 次窗口已满，端点净亏损 {split['b1_losses']} 次。", "",
                       "　".join(f"{STATES[k]} {n}" for k, n in sorted(split["states"].items())),
                       "", "|组别|成交笔数|净收益 %|超额 %|最大回撤 %|持现 %|双边换手倍|摩擦 %|同仓基准 %|缺信号资料|未结|",
                       "|---|---|---|---|---|---|---|---|---|---|---|"]
            for group, stats in split["groups"].items():
                cells = [group+" "+NAMES[group], str(stats["trades"])]
                cells += [fmt(stats.get(k)) for k in ("net_pct", "excess_pct", "drawdown_pct", "cash_pct",
                                                       "turnover", "costs_pct", "matched_pct")]
                cells += [str(stats.get("missing_signal", "—")), str(stats["unknown"])]
                labels.append("|"+"|".join(cells)+"|")
            labels += ["", "同仓基准按相同的进出日期、仓位比例和费用换持基准。"
                       "超额相对 A 组计算。破折号表示不可算或不适用。", "",
                       "|增量|净收益差（百分点）|回撤差（百分点）|持现差（百分点）|交易笔数差|错过上涨|避开下跌|端点未知|",
                       "|---|---|---|---|---|---|---|---|"]
            for pair, delta in split["contributions"].items():
                obs = split["groups"][pair[0]]
                cells = [pair]+[fmt(delta[k]) for k in ("net_pct", "drawdown_pct", "cash_pct")]
                cells += [str(delta["trades"]), str(obs["missed"]), str(obs["avoided"]), str(obs["unobserved"])]
                labels.append("|"+"|".join(cells)+"|")
            labels += ["", "后三列按增量左侧组未入选的证券日统计，重叠样本不能相加为收益。", ""]
            for name, key in (("B1 亏损样例", "failures"), ("淘汰后走势", "rejections"), ("待查缺口", "missing")):
                if split[key]:
                    samples = []
                    for entry in split[key][:3]:
                        pct = entry["after"]["endpoint_pct"]
                        samples.append(f"{entry['date']} {entry['symbol']} {fmt(pct)}" + ("%" if pct is not None else ""))
                    labels.append(f"- {name}　"+"，".join(samples))
            labels.append("")
    return "\n".join(labels+["## 复核边界", ""]+["- "+line for line in result["warnings"]]+[
        "", "口径与输入 SHA-256　"+result["sha256"], ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--prices", type=Path)
    parser.add_argument("--pool", type=Path)
    for key in ("start", "test-start", "end", "source", "basis"):
        parser.add_argument("--"+key)
    parser.add_argument("--horizon", type=int, default=20)
    for key, default in (("fee-bps", 5), ("slippage-bps", 5), ("sell-tax-bps", 0)):
        parser.add_argument("--"+key, type=float, default=default)
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--require-flags", action="store_true")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--archive", type=Path, help="将逐日档案流式追加到新建 JSONL，不覆盖已有文件")
    parser.add_argument("--expect", help="复算时核对输入、代码与计划的合并指纹")
    opts = parser.parse_args()
    try:
        args = {k: getattr(opts, k) for k in ("prices", "pool", "start", "test_start", "end", "source", "basis")}
        if opts.demo:
            check(not any(args.values()), "演示不得与个人参数混合")
            args = demo()
        else:
            check(all(args.values()), "请给出两份 CSV、三个日期、来源和价格口径")
            for k in ("prices", "pool"):
                args[k] = args[k].read_text(encoding="utf-8-sig")
        with (opts.archive.open("xb") if opts.archive else nullcontext()) as stream:
            sink = (lambda row: stream.write(encoded(row)+b"\n")) if stream else None
            result = run(**args, horizon=opts.horizon, detail=opts.detail, fee_bps=opts.fee_bps,
                         slippage_bps=opts.slippage_bps, sell_tax_bps=opts.sell_tax_bps,
                         require_flags=opts.require_flags, archive=sink)
            check(opts.expect is None or result["sha256"] == opts.expect, "输入、规则或计划已变更，请另存为新实验")
            if stream:
                sink(dict(complete=True, sha256=result["sha256"], plan=result["plan"]))
        if opts.format == "json":
            print(encoded(result).decode("utf8"))
        else:
            print(render(result))
    except (ValueError, OSError, TypeError, KeyError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
