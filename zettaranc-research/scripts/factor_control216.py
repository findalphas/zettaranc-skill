"""V2.16.1 补充诊断。保留全部原篮子，另组等初始资金、等防线距离对照。"""
from collections import Counter
from statistics import mean

from factor_book216 import Account, N, pair_book
from universe215_sources import stamp, require

PAIRS = ("D-B","C-A","interaction")


def peers(group, orders):
    """只读当时可见的信息。一对一、当日不重用。不从后来的成交或盈亏挑选。"""
    def cell(row):
        return row["sector"],min(4,int(row["vol"]))
    used = set()
    pairs = []
    for code,weight,line in orders["H"]:
        row = group[code]
        choices = [s for s,x in group.items() if x["selected"] is not None and not x["b1"]
                   and s not in used and row["sector"] and cell(row)==cell(x)]
        if not choices:
            continue
        match = min(choices,key=lambda s:(abs(group[s]["vol"]-row["vol"]),s))
        used.add(match)
        other = group[match]
        pairs.append(((code,weight,line),(match,weight,other["last"]*(line/row["last"]))))
    return pairs


class Diagnostic:
    def __init__(self, scan):
        days=scan["days"]
        self.matches=scan["controls"]
        self.policy=Account(days)
        self.simple=Account(days)
        self.choose=[]
        self.n=Counter()

    def add(self, i, day, orders, price, index, detail):
        pairs = self.matches[day]
        left = [x[0] for x in pairs]
        right = [x[1] for x in pairs]
        if i+N < len(self.policy.span):
            self.choose.append(bool(orders["A"]))
            if not orders["A"]:
                self.n["no_comparable"]+=1
            elif not orders["B"]:
                self.n["no_selection"]+=1
            elif not orders["D"]:
                self.n["waiting"]+=1
            else:
                self.n["submitted"]+=1
        self.policy.add(i,left,price,index)
        self.simple.add(i,right,price,index)
        if detail:
            for a,b in pairs:
                detail(dict(kind="risk_pair",day=day,policy=a,control=b,
                            outcomes=[price(s,line)[0] for s,_,line in (a,b)]))

    def finish(self, books, stats):
        left,right = self.policy.finish(),self.simple.finish()
        pair = pair_book([a-b if a is not None and b is not None and self.matches[d] else None
                          for d,a,b in zip(self.policy.span, self.policy.deltas,self.simple.deltas)])
        opportunities={}
        for key in PAIRS:
            letters="ABCD" if key=="interaction" else key.replace("-","")
            deltas=[]
            involved=[books[l].deltas for l in letters]
            for known,x in zip(self.choose,zip(*involved)):
                if not known or None in x:
                    deltas.append(None)
                elif key=="interaction":
                    a,b,c,d=x
                    deltas.append((d-b)-(c-a))
                else:
                    deltas.append(x[0]-x[1])
            if any(not stats[l]["priced"] for l in letters):
                deltas=[None]*len(deltas)
            opportunities[key]=pair_book(deltas)
        return dict(opportunities=opportunities, reasons={k:self.n[k] for k in
                    ("no_comparable","no_selection","waiting","submitted")},
                    risk=dict(selection=stamp(self.matches),unmatched=stats["H"]["orders"]-left["orders"],
                              policy=left,control=right,comparison=pair))


def validate(p):
    """复核分母、持现与入选的划分及追加实验的可计价边界。"""
    groups = p["groups"]
    a,b,d,h = (groups[k] for k in "ABDH")
    f = p["diagnostic"]
    require(f["reasons"]==dict(no_comparable=a["no_order"],no_selection=a["entries"]-b["entries"],
                               waiting=b["entries"]-d["entries"],submitted=d["entries"]),
            "观察起点归类不一致")
    for key in PAIRS:
        here,full=f["opportunities"][key],p["differences"][key]
        require(here["days"]+here["absent"]==p["sessions"]-N and
                here["days"]==max(0,full["days"]-a["no_order"]),"可比起点计数不一致")
        require((here["days"]==0)==(here["mean"] is None) and
                abs((here["mean"] or 0)*here["days"]-(full["mean"] or 0)*full["days"])<1e-6,
                "持现分母或增量错误")
    r=f["risk"]
    left,right=r["policy"],r["control"]
    require(left["orders"]==right["orders"]==h["orders"]-r["unmatched"] and r["unmatched"]>=0 and
            r["comparison"]["days"]<=left["entries"]==right["entries"],"风险配对数量不符")
    for row in (left,right):
        require(row["orders"]==row["priced"]+row["pending"] and
                (row["net"] is None)==bool(row["pending"] or not row["priced"]),"配对缺口误报净值")
    calendar=p["calendar"]
    require(calendar["end"]==p["last"] and calendar["sessions"]>p["sessions"] and
            calendar["start"]<p["first"] and len(calendar["sha256"])==64,"日期证据不完整")


def summary(reports):
    parts=[p for experiment in reports.values() for p in experiment["parts"]]
    for p in parts:
        validate(p)
    return dict(parts=len(parts),
                candidates=sum(p["candidates"] for p in parts),
                comparable=sum(p["reasons"].get(k,0) for p in parts for k in ("筛选通过","筛选未过")),
                complete=sum(all(p["groups"][k]["net"] is not None for k in "ABCD") for p in parts),
                matched=sum(p["matched_interaction"]["cells"] for p in parts),
                matched_days=sum(p["matched_interaction"]["days"] for p in parts),
                groups={k:dict(orders=sum(p["groups"][k]["orders"] for p in parts),
                               priced=sum(p["groups"][k]["priced"] for p in parts),
                               pending=sum(p["groups"][k]["pending"] for p in parts),
                               complete=sum(p["groups"][k]["net"] is not None for p in parts))
                        for k in parts[0]["groups"]})
