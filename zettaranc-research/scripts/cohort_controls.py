"""不改变九组基线的附加对照。名单和资金分配沿用原判断，事后挑窗仅作敏感性检查。"""
from collections import Counter
from statistics import fmean

from cohort_book import Book


class Stress:
    """对未结订单假设若干期末净变动，不补价格或回撤。"""
    shocks = (-100, -50, 50, 100)

    def __init__(self, horizon):
        self.balances = {x: [1/horizon]*horizon for x in self.shocks}
        self.horizon = horizon

    def step(self, i, selected):
        if not selected:
            return
        k = i % self.horizon
        settled = unresolved = 0.
        for scale, trade in selected.values():
            if trade["status"] == "unknown":
                unresolved += scale
            elif trade["status"] == "filled":
                settled += scale*(trade["factor"]-1)
        for shock, balances in self.balances.items():
            balances[k] *= 1+(settled+unresolved*shock/100)/len(selected)

    def report(self):
        return {str(shock): 100*(sum(values)-1) for shock, values in self.balances.items()}


class Paired:
    """仅取 C、D 同时有订单且全部可结算的起点。相同资金份额、持有期、基准和成本。"""
    def __init__(self, days, horizon):
        self.books = {g: Book(days, horizon) for g in "CD"}
        self.days, self.horizon = days, horizon
        self.reasons = dict.fromkeys(("eligible", "excluded_no_pair", "excluded_unknown",
                                     "excluded_blocked", "excluded_unmatched"), 0)
        self.spreads = []

    def step(self, i, selected, controls):
        a, b = selected["C"], selected["D"]
        flags = {t["status"] for pairs in (a, b) for _, t in pairs.values()}
        if not a or not b:
            reason = "excluded_no_pair"
        elif "unknown" in flags:
            reason = "excluded_unknown"
        elif "blocked" in flags:
            reason = "excluded_blocked"
        elif controls[self.horizon]["status"] != "filled":
            reason = "excluded_unmatched"
        else:
            reason = "eligible"
            for g, book in self.books.items():
                book.step(i, selected[g], {}, controls)
            spread = (fmean(t["factor"] for _, t in b.values()) -
                      fmean(t["factor"] for _, t in a.values()))
            self.spreads.append((i, 100*spread))
        self.reasons[reason] += 1

    def report(self, detail):
        # 每个起点余数对应一组无重叠的持有期。各组之间可能重叠，不解释为独立重复。
        stats = dict(self.reasons)
        means = []
        for k in range(self.horizon):
            bucket = [x for i, x in self.spreads if i % self.horizon == k]
            if bucket:
                means.append(dict(offset=k, observations=len(bucket), mean_pp=fmean(bucket)))
        stats["offsets"] = means
        stats["wins"] = sum(x > 0 for _, x in self.spreads)
        stats["losses"] = sum(x < 0 for _, x in self.spreads)
        stats["ties"] = len(self.spreads)-stats["wins"]-stats["losses"]
        stats["mean_pp"] = fmean(x for _, x in self.spreads) if self.spreads else None
        for group, book in self.books.items():
            stats[group] = book.report(self.days, self.horizon, None, detail) if self.spreads else None
        return stats


class Controls:
    def __init__(self, days, horizon):
        self.days, self.horizon = days, horizon
        self.coverage = Book(days, horizon)
        self.paired = Paired(days, horizon)
        self.stress = {g: Stress(horizon) for g in "CD"}
        self.fields = Counter()

    def inspect(self, row, sizes):
        if sizes["H"]:
            missing = [name for name in ("quality", "fair_value") if row[name] is None]
            self.fields["+".join(missing) or ("pass" if sizes["I"] else "filtered")] += 1

    def step(self, i, selected, controls, forward, gaps):
        # H 确认入选且 I 不缺资料时，直接沿用 H 的权重和退出路径，不要求通过 I 的门槛。
        complete = {k: item for k, item in selected["H"].items() if k not in gaps["I"]}
        self.coverage.step(i, complete, forward, controls, gaps["I"])
        for g, stress in self.stress.items():
            stress.step(i, selected[g])
        self.paired.step(i, selected, controls)

    def report(self, groups, detail):
        summary = self.coverage.report(self.days, self.horizon, groups["A"]["net_pct"], detail)
        stress = {g: s.report() for g, s in self.stress.items() if groups[g]["unknown"]}
        failures = [dict(group=g, reason=reason, count=count)
                    for g, book in groups.items() for reason, count in book.get("unsettled", {}).items()]
        return dict(coverage=summary, fields=dict(self.fields), paired=self.paired.report(detail),
                    stress=stress, failures=failures)
