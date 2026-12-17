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
from cohort_controls import Controls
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
    diagnostics = Controls(days, horizon)
    delisting = group["delistings"]
    for i, d in enumerate(days):
        period = days[i+1:i+2+horizon]
        valid = len(period) == horizon+1
        selections, forward = {g: {} for g in books}, {}
        gaps = {g: set() for g in books}
        market = refs[group["benchmark"]].get(d)
        for ident, history in members.items():
            row, state = data.at(history, d)
            if not row:
                continue
            # 当时的选股只能使用已获知事件。回查实际成交时用生效日，退市后不沿用残余报价。
            exits = delisting.get(ident, ())
            last_trade_cut = exits[0]["since"] if exits else None
            if exits and any(x["since"] <= d and x["known_on"] <= d for x in exits):
                state = "delist"
                if row["decision"] != "delist":
                    row = next(x for x in reversed(history) if x["decision"] == "delist"
                               and x["since"] <= d and x["known_on"] <= d)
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
                result = observed(panel, period, costs, strict, last_trade_cut)
                if active:
                    diagnostics.inspect(row, sizes)
                    forward[ident] = result
                    observed_n += int(result is not None)
                    for g, scale in sizes.items():
                        if scale is None:
                            gaps[g].add(ident)
                        elif scale:
                            style = "stop" if g in "GHI" else "hold"
                            if style not in trades:
                                line = signal["line"] if style == "stop" else None
                                trades[style] = window(panel, period, costs, line, strict, last_trade_cut)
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
                                        delisting=exits[0] if valid and exits and last_trade_cut <= period[-1] else None,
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
                book.step(i, selections[g], forward, controls, gaps[g])
            diagnostics.step(i, selections, controls, forward, gaps)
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
                diagnostics=diagnostics.report(groups, detail),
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
                  outside_calendar=extras, assumed=assumed, late=late, pool=group["members"],
                  delistings=group["delistings"])
    days = [d for d in calendar if d >= plan["start"]]
    for key in ("train", "test"):
        split = [d for d in days if (d < plan["test_start"]) == (key == "train")]
        result[key] = evaluate(split, group, panels, signals, refs, region, plan, detail, archive, key)
    return result


def protocol(pool, *, start, test_start, end, horizon=20, fee_bps=5, slippage_bps=5,
             sell_tax_bps=0, source="用户 CSV", basis="adjusted", require_flags=False):
    """不需要行情便能固定名单、规则、分段、成本和交易状态要求。"""
    check(data.day(start) < data.day(test_start) <= data.day(end), "请检查校准、留出与截止日期")
    check(type(horizon) is int and 1 <= horizon <= 250, "窗口须为 1 至 250 个交易日")
    for x in (fee_bps, slippage_bps, sell_tax_bps):
        check(type(x) in (float, int) and 0 <= x <= 1000, "每项成本须为 0 至 1000 基点")
    check(type(require_flags) is bool, "交易状态开关必须为布尔值")
    check(isinstance(source, str) and source.strip() and isinstance(basis, str) and basis.strip(),
          "请说明来源和价格口径")
    check(isinstance(pool, (list, str)), "需要名单 CSV 或记录数组")
    fingerprint_files = ("cohort.py", "cohort_data.py", "cohort_book.py", "cohort_controls.py",
                         "engine.py", "price_math.py", "metrics.py", "quotes.py")
    plan = dict(start=start, test_start=test_start, end=end, horizon=horizon, fee_bps=float(fee_bps),
                slippage_bps=float(slippage_bps), sell_tax_bps=float(sell_tax_bps), source=source, basis=basis,
                require_flags=require_flags, version=VERSION, pool_sha256=fingerprint(pool),
                rules={f: sha(Path(__file__).with_name(f).read_bytes()) for f in fingerprint_files})
    return plan


def check_frozen(pool, test_start):
    check(all(row["known_on"] < test_start for row in data.records(pool)),
          "预先固定的名单含留出期或更晚才知道的资料，只能回放或重新划分时段")


def run(prices, pool, *, start, test_start, end, horizon=20, fee_bps=5, slippage_bps=5,
        sell_tax_bps=0, source="用户 CSV", basis="adjusted", detail=False, require_flags=False, archive=None,
        expected_protocol=None):
    check(type(detail) is bool, "明细开关必须为布尔值")
    check(isinstance(prices, (list, str)), "需要行情 CSV 或记录数组")
    plan = protocol(pool, start=start, test_start=test_start, end=end, horizon=horizon, fee_bps=fee_bps,
                    slippage_bps=slippage_bps, sell_tax_bps=sell_tax_bps, source=source, basis=basis,
                    require_flags=require_flags)
    digest = sha(encoded(plan))
    check(expected_protocol is None or digest == expected_protocol, "预先固定的规则、名单或参数已改变")
    plan.update(protocol_sha256=digest, prices_sha256=fingerprint(prices))
    groups = data.pool_records(pool, end)
    if expected_protocol is not None:
        check_frozen(pool, test_start)
    panels = data.prices(prices, end)
    markets = {k: analyze_market(k, groups[k], panels, plan, detail, archive) for k in sorted(groups)}
    warnings = ["时间留出与事前独立验证有区别。名单、行情修订和交易状态的真实性须另核。",
                "资料不足按对应条件留现金，无法结算则不报该组累计指标。全程持现不能证明策略有效。",
                "相邻窗口可能重叠。筛选、仓位和路径会共同影响差额，无法直接推断因果。",
                "共同成交窗口是事后筛选。未结压力假设与共同窗口均不能替代完整净收益。"]
    return dict(version=VERSION, plan=plan, sha256=sha(encoded(plan)), markets=markets, warnings=warnings)


def fmt(x):
    return "—" if x is None else f"{x:.2f}"


def label(value):
    return " ".join(str(value).split()).replace("|", "｜").replace("<", "＜").replace(">", "＞").replace("[", "［")


def diagnostics_report(split):
    """终端、工作台导出和公开批次检查共享这些统计表。"""
    diag, groups = split["diagnostics"], split["groups"]
    lines = ["#### 未入选原因与端点结果", "",
             "|组别|过滤后涨|过滤后跌|平|端点未知|资料不足后涨|资料不足后跌|平|端点未知|旧口径涨|旧口径跌|",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name in "BCDEFGHI":
        result = groups[name]
        cells = [str(result[k][sign]) for k in ("filtered", "missing")
                 for sign in ("up", "down", "flat", "unknown")]
        cells += [str(result["legacy"][k]) for k in ("up", "down")]
        lines.append("|"+"|".join([name]+cells)+"|")
    lines += ["", "按有完整窗口的证券日统计。筛选资料不足单列，旧口径含两类。"
              "端点仅表示同窗净变动，不能代替可实现收益。", "",
              "#### 资料覆盖与估值筛选", "",
              "|组别|订单|成交|未结|净收益 %|同仓基准 %|持现 %|回撤 %|",
              "|---|---|---|---|---|---|---|---|"]
    for label_, book in (("H 动态仓位", groups["H"]), ("仅要求两项资料齐全", diag["coverage"]),
                         ("I 再加门槛", groups["I"])):
        cells = [label_, str(book["orders"]), str(book["trades"]), str(book["unknown"])]
        cells += [fmt(book[k]) for k in ("net_pct", "matched_pct", "cash_pct", "drawdown_pct")]
        lines.append("|"+"|".join(cells)+"|")
    fields = diag["fields"]
    lines += ["", f"H 订单中，仅缺质量 {fields.get('quality', 0)}，仅缺估值 {fields.get('fair_value', 0)}，"
              f"两项均缺 {fields.get('quality+fair_value', 0)}，资料已齐但未通过 {fields.get('filtered', 0)}，"
              f"通过 {fields.get('pass', 0)}。各组重新等分额度，笔数差与收益差分开解释。", ""]
    pair = diag["paired"]
    lines += ["#### 低 J 与 B1 的共同窗口", "",
              f"按顺序排除至少一组无订单 {pair['excluded_no_pair']} 日、订单未结 {pair['excluded_unknown']} 日、"
              f"入场受阻 {pair['excluded_blocked']} 日及基准未结 {pair['excluded_unmatched']} 日。"
              f"剩余 {pair['eligible']} 日。此处使用了事后成交信息，不能用作可执行策略。", ""]
    if pair["eligible"]:
        lines += ["|组别|成交|累计净收益 %|同仓基准 %|持现 %|回撤 %|",
                  "|---|---|---|---|---|---|"]
        for g in "CD":
            cells = [g, str(pair[g]["trades"])]
            cells += [fmt(pair[g][k]) for k in ("net_pct", "matched_pct", "cash_pct", "drawdown_pct")]
            lines.append("|"+"|".join(cells)+"|")
        means = [bucket["mean_pp"] for bucket in pair["offsets"]]
        lines += ["", f"同日起点的 D 减 C，均值 {fmt(pair['mean_pp'])} 个百分点。"
                  f"领先 {pair['wins']} 日，落后 {pair['losses']} 日，持平 {pair['ties']} 日。"
                  f"按持有期错开起点，{len(means)} 组各自均值从 {fmt(min(means))} 到 {fmt(max(means))} 个百分点。"
                  "各组之间仍会重叠，范围不能解读为置信区间。", ""]
    if diag["failures"]:
        lines += ["#### 未结路径与压力假设", ""]
        for row in diag["failures"]:
            lines.append(f"- {row['group']} 组　{row['reason']}　{row['count']} 笔")
        if diag["stress"]:
            lines += ["", "下表假设该组每笔未结订单在原定到期日都取得列示的净变动。仅重算期末净值，不补写实际成交。",
                      "", "|全组累计净收益 %|未结 −100%|未结 −50%|未结 +50%|未结 +100%|",
                      "|---|---|---|---|---|"]
            for name, items in diag["stress"].items():
                lines.append("|"+name+"|"+"|".join(fmt(items[str(k)]) for k in (-100, -50, 50, 100))+"|")
        lines.append("")
    return lines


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
                       "|增量|净收益差（百分点）|回撤差（百分点）|持现差（百分点）|交易笔数差|",
                       "|---|---|---|---|---|"]
            for pair, delta in split["contributions"].items():
                cells = [pair]+[fmt(delta[k]) for k in ("net_pct", "drawdown_pct", "cash_pct")]
                cells.append(str(delta["trades"]))
                labels.append("|"+"|".join(cells)+"|")
            labels += [""]+diagnostics_report(split)
            for name, key in (("B1 亏损样例", "failures"), ("淘汰后走势", "rejections"), ("待查缺口", "missing")):
                if split[key]:
                    samples = []
                    for entry in split[key][:3]:
                        pct = entry["after"]["endpoint_pct"]
                        samples.append(f"{entry['date']} {entry['symbol']} {fmt(pct)}" + ("%" if pct is not None else ""))
                    labels.append(f"- {name}　"+"，".join(samples))
            labels.append("")
    return "\n".join(labels+["## 复核边界", ""]+["- "+line for line in result["warnings"]]+[
        "", "规则与名单 SHA-256　"+p["protocol_sha256"], "",
        "口径与输入 SHA-256　"+result["sha256"], ""])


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
    exclusive = parser.add_mutually_exclusive_group()
    exclusive.add_argument("--freeze", action="store_true", help="仅读名单与参数，打印不含行情的计划指纹")
    exclusive.add_argument("--protocol", help="运行前核对 --freeze 固定的规则与名单指纹")
    opts = parser.parse_args()
    try:
        args = {k: getattr(opts, k) for k in ("prices", "pool", "start", "test_start", "end", "source", "basis")}
        if opts.demo:
            check(not any(args.values()), "演示不得与个人参数混合")
            args = demo()
        else:
            check(all(v for k, v in args.items() if k != "prices"), "请给出名单 CSV、三个日期、来源和价格口径")
            args["pool"] = opts.pool.read_text(encoding="utf-8-sig")
            if not opts.freeze:
                check(opts.prices, "请给出行情 CSV")
                args["prices"] = opts.prices.read_text(encoding="utf-8-sig")
        args.update(horizon=opts.horizon, fee_bps=opts.fee_bps, slippage_bps=opts.slippage_bps,
                    sell_tax_bps=opts.sell_tax_bps, require_flags=opts.require_flags)
        if opts.freeze:
            check(not (opts.prices or opts.demo or opts.archive or opts.expect or opts.detail),
                  "固定计划时仅需真实名单和参数，不接收行情、演示、归档或完整实验指纹")
            del args["prices"]
            data.pool_records(args["pool"], args["end"])
            plan = protocol(**args)
            check_frozen(args["pool"], opts.test_start)
            print(sha(encoded(plan)))
            return
        with (opts.archive.open("xb") if opts.archive else nullcontext()) as stream:
            sink = (lambda row: stream.write(encoded(row)+b"\n")) if stream else None
            result = run(**args, detail=opts.detail, archive=sink, expected_protocol=opts.protocol)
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
