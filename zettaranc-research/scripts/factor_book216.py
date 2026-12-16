"""四组选择与择时实验的逐日资金账。所有权重在取用未来价格前确定。"""
from collections import Counter
from math import isfinite
from statistics import mean, median

HORIZON = 20
N = HORIZON + 1
LABELS = {
    "A": "资料可比 · 固定节奏", "B": "加基本面 · 固定节奏",
    "C": "资料可比 · B1", "D": "基本面 + B1",
    "E": "D 加市场", "F": "E 加行业", "G": "F 加防线退出", "H": "G 加风险限额",
    "I": "基本面 + B2 确认", "J": "基本面 + B3 确认",
    "K": "仅 J < 13", "L": "基本面 + B1 · J < 10", "M": "基本面 + B1 · J < 16",
    "U": "不限基本面资料 · B1",
}
PAIRS = ("B-A", "C-A", "D-B", "D-C", "E-D", "F-E", "G-F", "H-G", "I-D", "J-D", "C-K", "L-D", "M-D")
BLOCK = 21


def legs(series, days, loss_line, cost, tax, strict, end_date):
    """隔日开盘入场、破位次开退出。失去交易证据时不凭空补价或推定卖出。"""
    if len(days) != N:
        return "young", None
    out = N-1
    for i, d in enumerate(days):
        if end_date and end_date <= d:
            return "delist", None
        row = series.get(d)
        if not row or row.get("late"):
            return "gap", None
        state = row.get("status")
        if state in ("halt", "delist"):
            return "blocked", None
        if i in (0,out):
            if strict and not state:
                return "unknown", None
            if row["h"] == row["l"] or state in (("limit_up","no_buy") if i==0 else ("limit_down","no_sell")):
                return "blocked", None
        if i == out:
            break
        if loss_line and row["c"] <= loss_line:
            out = i + 1
    first = series[days[0]]["o"]
    fee = cost / 20000
    price = (1+fee)/(1-fee)
    buy = first * price
    sell = (1-fee)/(1+fee) * (1-tax/10000)
    def mark(s):
        path = [s[d]["c"]/(s[days[0]]["o"]*price) for d in days[:out]]
        last = s[days[out]]["o"]*sell/(s[days[0]]["o"]*price)
        return path + [last]*(N-out)
    path = mark(series)
    worst = min(series[d]["l"] for d in days[:out])/buy-1
    return "done", (path, out, min(0, worst, path[-1]-1))


def average(xs):
    return mean(xs) if xs else None


def pair_book(deltas):
    # 每个分块含连续 21 个市场观察起点。同块内和跨块的交易可能相关。
    blocks = []
    for start in range(0, len(deltas), BLOCK):
        part = [x for x in deltas[start:start+BLOCK] if x is not None]
        if part:
            blocks.append(mean(part))
    values = [x for x in deltas if x is not None]
    return dict(days=len(values), absent=len(deltas)-len(values), mean=average(values),
                median=median(values) if values else None, blocks=len(blocks),
                positive=sum(x > 0 for x in blocks), low=min(blocks,default=None),
                high=max(blocks,default=None), by_block=blocks)


class Account:
    """初始本金 21 份。第 i 个信号日支配第 i%21 份。每个篮子独立复投。"""
    def __init__(self, span):
        self.span = span
        self.outcomes = Counter()
        self.slots = [[1., 1.] for _ in range(N)]
        self.marked = [0.] * len(span)
        self.reference = [0.] * len(span)
        self.invested = [0.] * len(span)
        self.events = []
        self.baskets = self.orders = self.turnover = self.missed = self.wins = 0
        self.worst = 0.
        self.deltas = []
        self.opportunity = []

    def add(self, i, orders, price, full_ref):
        if i+N >= len(self.span):
            self.outcomes["young"] += len(orders)
            return
        slot = self.slots[i % N]
        base, against = slot
        self.orders += len(orders)
        self.baskets += bool(orders)
        path, index, exposed = [[0.] * N for _ in range(3)]
        turnover = 0.
        pending = False
        total = sum(x[1] for x in orders)
        if not 0 <= total <= 1+1e-9:
            raise ValueError("篮子权重越界")
        for key, weight, line in orders:
            result, leg, ref = price(key,line)
            self.outcomes[result] += 1
            if result != "done":
                pending = True
                continue
            levels, n, worst = leg
            self.worst = min(self.worst, worst)
            turnover += weight*(1 + levels[-1])
            self.events.append((levels[-1]-ref[-1])*100)
            self.wins += levels[-1]>1
            for j in range(N):
                path[j] += weight*(levels[j]-1)
                index[j] += weight*(ref[j]-1)
                if j < n:
                    exposed[j] += weight*levels[j]
        if pending:
            self.deltas.append(None)
            return
        self.deltas.append((path[-1]-index[-1])*100)
        if full_ref is not None:
            self.opportunity.append((1-total)*(full_ref[-1]-1)*100)
            if not orders and full_ref[-1] > 1:
                self.missed += 1
        self.turnover += base*turnover/N
        # 每个子账户通过每日相邻差额叠加。再次轮转时已有资金保留在上一期尾值。
        for j, x in enumerate(path):
            self.marked[i+1+j] += base*(x-(path[j-1] if j else 0.))/N
            self.reference[i+1+j] += against*(index[j]-(index[j-1] if j else 0.))/N
            self.invested[i+1+j] += base*exposed[j]/N
        slot[0] *= 1+path[-1]
        slot[1] *= 1+index[-1]

    def finish(self):
        n = self.outcomes["done"]
        result = dict(orders=self.orders, priced=n, pending=self.orders-n, reasons=dict(self.outcomes),
                      entries=self.baskets, no_order=len(self.deltas)-self.baskets,
                      wins=self.wins, event=average(self.events), event_median=median(self.events) if n else None,
                      worst=self.worst*100 if n else None, missed=self.missed,
                      missed_ref=average(self.opportunity), complete_ref=len(self.opportunity),
                      net=None, reference=None, excess=None, drawdown=None, cash=None, turnover=None)
        if result["pending"] or not n:
            return result
        level = high = ref = 1.
        drawdown = 0.
        cash = []
        for i, change in enumerate(self.marked):
            level += change
            ref += self.reference[i]
            high = max(high, level)
            drawdown = min(drawdown, level/high-1)
            cash.append((1-self.invested[i]/level)*100)
        if abs(level-mean(x[0] for x in self.slots))>1e-7 or abs(ref-mean(x[1] for x in self.slots))>1e-7:
            raise ValueError("逐日估值与复投余额不一致")
        result.update(net=(level-1)*100, reference=(ref-1)*100, excess=(level-ref)*100,
                      drawdown=drawdown*100, cash=mean(cash), turnover=self.turnover)
        return result


def supported(stats, differences):
    """无成交的一侧不能作为规则有效性对照。保留账本中的空仓与拒绝计数。"""
    for key,value in differences.items():
        names = "ABCD" if key=="interaction" else key.split("-")
        empty = [k for k in names if not stats[k]["priced"]]
        if empty:
            value.update(pair_book([None]*(value["absent"]+value["days"])))
            value["empty"]=empty
    return differences


def compare(books, stats):
    result = {}
    for key in PAIRS:
        i,j = key.split("-")
        delta = [a-b if a is not None and b is not None else None
                 for a,b in zip(books[i].deltas,books[j].deltas)]
        r = pair_book(delta)
        for field in ("net","reference","excess","drawdown","turnover","cash"):
            x,y = stats[i][field], stats[j][field]
            r[field] = None if x is None or y is None else x-y
        result[key] = r
    joint=[]
    for a,b,c,d in zip(*(books[k].deltas for k in "ABCD")):
        joint.append(None if None in (a,b,c,d) else (d-b)-(c-a))
    result["interaction"] = pair_book(joint)
    return supported(stats, result)
