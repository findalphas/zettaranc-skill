"""按预先约定的检验族统计，参数与止损比较只作探索。"""
from collections import Counter, defaultdict
from math import comb
from statistics import fmean

from execution import STOPS

SIGNALS = ("B1", "SB1", "超级B1", "B2", "B3")


def mean(values):
    values = list(values)
    return fmean(values) if values else None


def describe(rows):
    ok = [r for r in rows if r["status"] == "filled"]
    wins = [r["net"] for r in ok if r["net"] > 0]
    losses = [-r["net"] for r in ok if r["net"] < 0]
    return dict(events=len(rows), n=len(ok), ids=len({r["id"] for r in ok}),
                status=dict(Counter(r["status"] for r in rows)),
                assumed=sum(bool(r["assumed"]) for r in ok),
                delayed=sum(bool(r["delayed"]) for r in ok),
                win=100 * len(wins) / len(ok) if ok else None,
                payoff=mean(wins) / mean(losses) if wins and losses else None,
                worst_dd=min((r["drawdown"] for r in ok), default=None),
                **{k: mean(r[k] for r in ok) for k in ("gross", "net", "benchmark", "excess", "giveback")})


def sign_test(values):
    signs = [x > 0 for x in values if abs(x) > 1e-10]
    n, up = len(signs), sum(signs)
    tail = sum(comb(n, k) for k in range(min(up, n - up) + 1))
    return n, up, min(1., 2 * tail / (1 << n))


def verdict(rows, plan, family, quality):
    stats = describe(rows)
    months, folds = defaultdict(list), defaultdict(list)
    for r in rows:
        if r["status"] == "filled":
            months[r["entry"][:7]].append(r["excess"])
            folds[r["fold"]].append(r["excess"])
    n, up, p = sign_test(map(mean, months.values()))
    adj = min(1., p * family)
    label, reason = "证据不足", "有效样本、证券数、年度或非平局月份不足"
    if (stats["n"] >= plan["min_trades"] and stats["ids"] >= plan["min_ids"]
            and len(folds) >= plan["min_folds"] and n >= plan["min_months"]):
        reason = "月度符号与净收益未共同支持方向"
        if up * 2 < n and stats["excess"] < 0 and adj <= plan["alpha"]:
            label, reason = "验证失败", "校正后显著落后基准"
        elif up * 2 > n and stats["excess"] > 0 and stats["net"] > 0 and p <= plan["alpha"]:
            label, reason = "初步有效", "仍须核对多重比较、年度一致性及数据完整性"
            excluded = set(stats["status"]) - {"purged", "overlap", "filled", "buy_halt", "buy_limit_up"}
            if (adj <= plan["alpha"] and all(mean(v) > 0 for v in folds.values())
                    and not excluded and not stats["assumed"] and quality):
                label, reason = "已验证", "仅限声明经复核的样本及冻结规则"
    return dict(stats, months=n, positive=up, p=p if n else None, adjusted=adj if n else None,
                fold_excess={k: mean(v) for k, v in folds.items()}, label=label, reason=reason)


def paired(rows, method):
    pairs = [(r, r["alternatives"][method]) for r in rows
             if r["status"] == "filled" and r["alternatives"][method]["status"] in ("filled", "cash")]
    return dict(n=len(pairs), cash=sum(b["status"] == "cash" for a, b in pairs),
                hold=mean(a["net"] for a, b in pairs), alternative=mean(b["net"] for a, b in pairs),
                delta=mean(b["net"] - a["net"] for a, b in pairs),
                status=dict(Counter(r["alternatives"][method]["status"] for r in rows)))


def summarize(events, groups, variants, plan):
    buckets = defaultdict(list)
    for row in events:
        buckets[row["group"], row["signal"], row["variant"]].append(row)
    family = len(groups) * len(SIGNALS)
    out = dict(family=family, primary=[], splits=[], sensitivity=[], comparisons=[], controls=[], rolling=[])
    for group, quality in sorted(groups.items()):
        control = buckets[group, "无触发", "base"]
        out["controls"].append(dict(group=group, **describe([r for r in control if r["fold"] != "train"])))
        for signal in SIGNALS:
            tag = dict(group=group, signal=signal)
            rows = buckets[group, signal, "base"]
            oos = [r for r in rows if r["fold"] != "train"]
            out["primary"].append(dict(tag, **verdict(oos, plan, family, quality)))
            history = [r for r in rows if r["fold"] == "train"]
            for year in range(int(plan["test_start"][:4]), int(plan["end"][:4]) + 1):
                test = [r for r in oos if r["fold"] == str(year)]
                prior, current = describe(history), describe(test)
                out["rolling"].append(dict(tag, year=year, train_n=prior["n"], train_net=prior["net"],
                                           n=current["n"], net=current["net"], excess=current["excess"]))
                history.extend(test)
            for key, pool in (("fold", rows), ("trend", oos), ("liquidity", oos), ("environment", oos)):
                for val in sorted({r[key] for r in pool}):
                    out["splits"].append(dict(tag, axis=key, value=val,
                                              **describe([r for r in pool if r[key] == val])))
            for variant in variants:
                pool = [r for r in buckets[group, signal, variant] if r["fold"] != "train"]
                out["sensitivity"].append(dict(tag, variant=variant, **describe(pool)))
            for method in list(STOPS[1:]) + (["wait_B2"] if signal == "B1" else []):
                subset = [r for r in oos if "alternatives" in r]
                comp = paired(subset, method)
                if method != "wait_B2":
                    comp["performance"] = describe([dict(r["alternatives"][method], id=r["id"]) for r in subset])
                out["comparisons"].append(dict(tag, method=method, **comp))
    return out
