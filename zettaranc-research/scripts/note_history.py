"""按日期截断检索纪要、观点沿革及其来源。行情近邻由 history.py 独立计算。"""
from lookup import load, entries, data, norm, date
import argparse
import json
import re
from functools import lru_cache


@lru_cache(None)
def graph():
    return load("graph.json")


@lru_cache(None)
def sessions():
    return load("sessions.json")


def eligible(day, end, strict=False):
    s = sessions()[day]
    return (day <= end and s["cut"] <= end and "待核" not in s["status"]
            and not (strict and s["local"]))


# 依据为相关语境，不能用来背书编辑参数。
BOOK = {
    "环境":("知行交易模块 活跃市值 指数贡献策略","20250105:L69 20250831:L4 20260322:L36 20260408:W2"),
    "强弱":("去弱留强 绝对主线","20260308:L3 20260315:L7 20260322:L4"),
    "建仓":("异动选股法 筹码三段论","20250629:L4 20260111:L86"),
    "洗盘":("n型结构 b1完美图","20250522:L62 20250629:L5 20260208:L25"),
    "拉升":("关键k实战心法 量价关系四类","20250824:L23 20260325:W1 20260325:W3"),
    "出货":("主力出货五种经典方式 s1信号 四分之三阴量线","20251012:L4 20251228:L8 20260322:L16"),
    "B1":("b1建仓波 两个30原则 kdj b1补丁","20250105:L66 20250522:L50 20250629:L5 20260208:L25"),
    "再入":("sb1假摔战法 超级b1","20250522:L62 20260208:L25 20260322:L33"),
    "B2":("b2战法 b2突破 双枪战法","20250824:L23 20260325:W1 20260415:W2"),
    "B3":("b3买点 七层应对","20260322:L33 20260415:W2 20260415:W3"),
    "位置版":("黄金坑三大分类 单针下20 单针下30","20250127:L168 20260412:W2"),
    "防线":("双线战法 知行趋势线 bbi","20250518:L11 20251012:L4 20260322:L16"),
    "持仓":("底仓与动态仓 七层应对 止损","20250119:L46 20251012:L4 20260125:L13 20260322:L15"),
    "比较":("交易闭环 盈亏比与胜率","20250522:L50 20260322:L35"),
}


MATERIALS={
    "环境":"W271 W274", "强弱":"W143 W247","建仓":"W308 W381","洗盘":"W381",
    "拉升":"W365","出货":"W076 W119","B1":"W605 W606 W381","再入":"W389 W510",
    "B2":"W362 W365","B3":"W362 W274","位置版":"W273 W372","防线":"W119",
    "持仓":"W591 W274","比较":""
}


@lru_cache(None)
def articles():
    return {x["key"]:x for x in load("sources.json")}


def proof(topic, end, strict=False):
    """按可见日筛选材料与段落。全期概念只作分类，不能证明当日可见。"""
    date(end)
    concepts,ids = BOOK[topic]
    ids2=[k for k in MATERIALS[topic].split() if articles()[k]["date"]<=end]
    return dict(concepts=concepts.split(),materials=ids2,
                notes=[q for q in ids.split() if eligible(q[:8],end,strict)])


def timeline(end, query, term=None, strict=False):
    """前两项匹配主题与最近五个有原词的稿件。term 为空时不检索正文。"""
    from views import select
    from note_ledger import refs
    date(end)
    ranked=[]
    for key,t in select(end=end,strict=strict).items():
        matches=[w for w in t["keywords"] if norm(w) in norm(query)]
        exact=bool(term and (norm(term) in norm(t["title"]) or
                          any(norm(term) in norm(e["claim"]) for e in t["events"])))
        if exact and term not in matches: matches.append(term)
        if not matches: continue
        visible=[(e["ref"],e["relation"]+" · "+e["claim"]+"。条件为"+e["condition"]+"。反证为"+e["counter"]+"。") for e in t["events"]]
        priority=len(matches)+3*any(w in ("B2","B3") for w in matches)+4*bool(term and term in matches)
        ranked.append((priority,dict(title=t["title"],match=matches,steps=visible,topic=key,
                                     ids=[e["id"] for e in t["events"]])))
    out=[x for _,x in sorted(ranked,key=lambda a:-a[0])[:2]]
    if term:
        found=[]
        for day in sorted(sessions()):
            if not eligible(day,end,strict): continue
            for a,t in entries(data/"notes"/(day+".md")):
                if norm(term) in norm(t):
                    found.append((day,day+":"+a,"含检索词，需查看上下文核实对象"))
                    break
        for key,r in refs(end).items():
            for a,t in r["paragraphs"].items():
                if norm(term) in norm(t):
                    found.append((r["date"],key+":"+a,r["date"]+" 增量稿，需核实语境与版本"))
                    break
        title="原词命中，需另查交易记录" if found else "截止日内未找到原词，以下主题不可归为该股观点"
        out.insert(0,dict(title=title,match=[term],steps=[(q,s) for _,q,s in sorted(found)[-5:]]))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("term", nargs="?", help="检索概念，指定截止日时查询原词和主题沿革")
    p.add_argument("--topic", choices=BOOK, help="列出指定判断的研究概念和截至当日可见的依据")
    p.add_argument("--end", type=date, help="YYYYMMDD，排除日期待核或尚未发布的材料")
    p.add_argument("--strict", action="store_true", help="排除只有文件日期的来稿")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if bool(a.term) == bool(a.topic):
        p.error("关键词和 --topic 请选择一项")
    if (a.strict or a.topic) and not a.end:
        p.error("--topic 和 --strict 需要截止日期 --end")
    if a.term and not norm(a.term):
        p.error("关键词不能为空")
    if a.topic:
        result = proof(a.topic, a.end, a.strict)
    elif a.end:
        result = timeline(a.end, a.term, a.term, a.strict)
    else:
        term = re.sub(r"[\W_]+","",norm(a.term))
        if not term:
            p.error("请输入概念名")
        result = {k:n for k,n in graph().items() if term in k}
    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif a.topic:
        print(a.topic, a.end, "全期概念索引", *result["concepts"])
        print("可见材料", *(result["materials"] or ["无"]))
        print("纪要段落", *(result["notes"] or ["无"]))
    elif a.end:
        for x in result:
            print(x["title"])
            for ref, note in x["steps"]:
                print(ref, note)
    else:
        if not result:
            print("未找到同名概念，请用 lookup.py 检索正文。")
        for n in result.values():
            print(n["name"],n["group"],n["site"],n["git"] or "网站增补")
            print("GitHub 关联",*n["K"],"\n网站关联",*n["W"])
            hits=[i for i in n["hits"] if i not in n["cited"]]
            for name,items in [("日期同题",n["cited"]),("字面检索",hits)]:
                for i in items[:4]:
                    x=articles()[i]
                    print(name,i,x["date"],x["speaker"],x["title"],x["url"])


if __name__ == "__main__":
    main()

