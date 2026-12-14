"""只对同标的历史序列计算，排序不读取后续结果。"""
from engine import pct


def rank(rows, market):
    """距今至少20个交易日。排序与抽样完全不读结果列。"""
    q = rows[-1]
    if q["j"] is None: return []
    scale = {"r5":5,"r20":12,"bias":6,"dd":8,"j":30,"ratio":.7}
    if q["excess"] is not None: scale["excess"]=10
    out = []
    for i in range(119,len(rows)-20):
        x = rows[i]
        if any(x[k] is None for k in scale): continue
        delta = {k:abs(x[k]-q[k])/v for k,v in scale.items()}
        dist = sum(min(3,v) for v in delta.values())/len(delta)
        if x["stage"]!=q["stage"]: dist+=.25
        if x["env"][0]!=q["env"][0]: dist+=.25
        if (x["active"] or {}).get("step")!=(q["active"] or {}).get("step"): dist+=.35
        out.append((dist,i,max(delta,key=delta.get)))
    return sorted(out)


def analogues(rows,market,count=5):
    ordered = rank(rows,market)
    chosen = []
    def sample(item):
        dist,i,k = item
        x = rows[i]
        window = rows[i+1:i+21]
        results = {str(n):round(pct(window[n-1]["c"],x["c"]),2) for n in (5,10,20)}
        begin,end = market.get(x["date"]),market.get(window[-1]["date"])
        excess = round(pct(window[-1]["c"],x["c"])-pct(end["c"],begin["c"]),2) if begin and end else None
        return dict(date=x["date"],through=window[-1]["date"],distance=round(dist,3),
                    stage=x["stage"],environment=x["env"][0],signal=(x["active"] or {}).get("type","无"),
                    difference=f"{k} {x[k]:.2f} 对 {rows[-1][k]:.2f}",returns=results,
                    low=round(pct(min(y["l"] for y in window),x["c"]),2),
                    high=round(pct(max(y["h"] for y in window),x["c"]),2),excess20=excess)
    for item in ordered:
        if all(abs(item[1]-x[1])>20 for x in chosen):
            chosen.append(item)
            if len(chosen)==count: break
    cases = list(map(sample,chosen))
    adverse = None
    if cases and all(c["returns"]["20"]>=0 for c in cases):
        for item in ordered:
            if all(abs(item[1]-x[1])>20 for x in chosen) and rows[item[1]+20]["c"]<rows[item[1]]["c"]:
                adverse = sample(item)
                break
    step=(rows[-1]["active"] or {}).get("step")
    same=sum((rows[i]["active"] or {}).get("step")==step for _,i,_ in chosen) if step else None
    return dict(eligible=len(ordered),nearest=cases,adverse=adverse,same_step=same)
