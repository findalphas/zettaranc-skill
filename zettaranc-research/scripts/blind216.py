"""离线双人独立标注。只有两份可配对的答卷才进入揭晓步骤。"""
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets

from engine import indicators, load_bars, signals
from blind216_form import render, RESEARCH, TRIAL, TASKS, VERSION


# 刻意抽取不相邻的确认、失败、到期和无信号截面。不能据此估计发生率。
DAYS = {
    "601138": ("2023-12-06","2024-05-30","2025-06-24","2026-06-15","2026-08-31"),
    "600362": ("2023-09-26","2024-05-24","2025-08-13","2025-10-29","2026-07-02")
}
# 左侧为不含后文的情景转述。引文与核对只会进入揭晓页。
NOTES = (
    ("20250105","L153","一项旗形整理的交易设想押注向上突破。资料只给出这个设想，没有图形、具体价位与成交记录。",
     "小微顺子那个案例赌他旗形整理向上突破，结果突破失败之后马上平出来，还赚了一个点。",
     "突破未兑现与账面亏损分开判断。该段是事后转述，不能还原当天买点。"),
    ("20250522","L50","两只股票的 J 值都已降到 8。一只历次低位多在 6 至 8，另一只以往常跌到负值。试判断第二只。",
     "大负值没有一定之规要看每个票的个性","纪要强调个股历史差异。J 的绝对位置不能补足量价、环境与风险证据。"),
    ("20250629","L5","一只股票此前连续七八次涨停，随后回调。只有前期涨幅和回调描述，未提供具体日期、成交量或换手。",
     "买前期温和放量，回调回来的B1。","原段对温和放量与过热后的回撤作了区分，否定后者。未给出可计算的日线阈值。"),
    ("20251207","L11","一份组合讨论把调整与下一周活跃市值及市场走势相联系。当前没有新一周的观测，也没有调整后的持仓记录。",
     "可能下一周，咱们会根据未来一周活跃市值和市场里的具体走势情况","讨论调整意向不代表已经交易。另见 2025-12-14 L4 的后续转述。")
)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def market_rows(data,code,day):
    end=date.fromisoformat(day)
    bars=load_bars(data/"examples"/("sh"+code+".csv"),end)
    check(len(bars)>=100 and bars[-1]["date"]==day,"缺少题目行情，检查随版样本")
    bench=indicators(load_bars(data/"examples"/"sh000300.csv",end))
    indicators(bars)
    signals(bars,bench,{},"cn")
    return bars


def stimulus(bars):
    now=bars[-1]
    base=bars[-2]["c"]
    def index(x):
        return f"{x/base*100:.4f}"
    def yn(value):
        return "是" if value else "否"
    prior=now["prior"]
    previous="没有已登记的前序信号。"
    if prior:
        days=len(bars)-1-prior["i"]
        previous=(f"前序 {prior['type']}，距今 {days} 个交易日，"
                  f"原防线 {index(prior['line'])}，前序收盘 {index(bars[prior['i']]['c'])}。")
    facts=(f"{previous} 参照市场为{now['env'][0]}，行业与宽度缺失。"
           f"推进涨幅 {now['rise']:.2f}%，有量推进{yn(now['move'])}，"
           f"回撤缩量{yn(now['dry'])}，守住起涨低点{yn(now['held'])}，"
           f"距近期高点 {now['dd']:.2f}%，过热{yn(now['hot'])}。"
           f"风险形态警报{yn(now['danger'])}，高位放量{yn(now['s1'])}，突破后阴线警报{yn(now['trap'])}。")
    rows=[[str(i-5) if i<5 else "当日",*(index(v[k]) for k in ("o","h","l","c")),
           f"{v['chg']:.3f}",f"{v['dayvol']:.3f}",f"{v['ratio']:.3f}",f"{v['j']:.3f}"]
          for i,v in enumerate(bars[-6:])]
    return dict(kind="行情截面",text=facts,rows=rows)


def prompts(data):
    cards=[]
    for code, days in DAYS.items():
        for day in days:
            bars=market_rows(data,code,day)
            cards.append((stimulus(bars),(code,day,bars[-1])))
    for entry in NOTES:
        cards.append((dict(kind="纪要情景",text=entry[2]),entry))
    return cards


def note_at(data,key,ref,fragment):
    path="notes/"+key+".md"
    pattern='<a id="'+ref+'"></a>'
    body=(data/path).read_text("utf-8")
    check(any(x.startswith(pattern) and fragment in x for x in body.splitlines()),"纪要段落已变化，请核对原文版本")
    return "zettaranc-research/data/"+path+"#"+ref


def reveal(data,entry):
    if len(entry)==5:
        key,ref,_,quote,why=entry
        path=note_at(data,key,ref,quote)
        extra=""
        if key=="20251207":
            extra=note_at(data,"20251214","L4","拿住不动")
            why+=" 原文说「拿住不动」。"
        return dict(source=key+" "+ref,path=path,extra=extra,program=None,
                    explanation="纪要摘录「"+quote+"」"+why,after="没有独立的逐日行情对照。")
    code,day,r=entry
    signal=next((k.upper() for k in ("b1","b2","b3") if r[k]),"无新增")
    events=[x["event"] for x in r["today"]]
    status=("失效" if any(e.endswith("失效") for e in events) else
            "到期" if any(e.endswith("到期") for e in events) else
            "仍有效" if r["prior"] else "无前序")
    # 观察口径独立于量价信号，不能推定可成交。
    view=("否决" if status=="失效" or r["danger"] else "信息不足" if r["env"][0]=="未知"
          else "等待" if signal=="无新增" or r["env"][0]=="防守" else "关注")
    program=dict(signal=signal,status=status,view=view)
    reason="、".join(events) if events else "当日未产生新事件"
    detail=f"{reason}。收盘 {r['c']:.3f}，J 为 {r['j']:.2f}，环境{r['env'][0]}。"
    if r["active"]:
        detail+=f" 当前防线 {r['active']['line']:.3f}。"
    # 揭晓时才读到后面五日，并独立重算。不得据后见收益标注原判断。
    bars=load_bars(data/"examples"/("sh"+code+".csv"),date.max)
    i=next(i for i,x in enumerate(bars) if x["date"]==day)
    future=bars[i+1:i+6]
    after="不足五个交易日。"
    if len(future)==5:
        later=market_rows(data,code,future[-1]["date"])[-5:]
        changes=[x["date"]+" "+e["event"] for x in later for e in x["today"]]
        after=(f"第 5 日 {future[-1]['date']}，较题目日收盘变化 "
               f"{(future[-1]['c']/r['c']-1)*100:+.2f}%。"+("、".join(changes) or "期间无新序列事件。"))
    return dict(source=code+".SH · "+day,path="zettaranc-research/data/examples/sh"+code+".csv",
                extra="zettaranc-research/references/replay.md",program=program,
                explanation=detail,after=after)


def pairing(cards,batch,slot):
    spec=TRIAL if slot=="T" else RESEARCH
    items=[x[0] for x in cards]
    ids=[digest([VERSION,batch,slot,i])[:12] for i in range(len(items))]
    keys=sorted(range(len(items)),key=ids.__getitem__) if slot!="T" else list(range(len(items)))
    pack=dict(schema=VERSION,batch=batch,slot=slot,stamp=digest([VERSION,batch,slot,spec,items]))
    return pack,ids,keys


def generate(data,trial):
    cards=[(x,None) for x in TASKS] if trial else prompts(data)
    batch=secrets.token_hex(12)
    result=[]
    for slot in ("T" if trial else "AB"):
        meta,ids,keys=pairing(cards,batch,slot)
        items=[(ids[i],cards[i][0]) for i in keys]
        doc=render(meta,items,TRIAL if trial else RESEARCH)
        result.append(dict(slot=slot,name=f"blind-{batch[:8]}-{slot}.html",html=doc))
    return dict(files=result,batch=batch,count=len(cards))


def unique(pairs):
    v=dict(pairs)
    check(len(v)==len(pairs),"答卷存在重名字段")
    return v


def parse(raw,cards,trial):
    check(isinstance(raw,str) and len(raw)<100000,"答卷须来自离线任务文件，每份少于 100 KB")
    obj=json.loads(raw,object_pairs_hook=unique)
    check(isinstance(obj,dict) and set(obj)=={"schema","batch","slot","stamp","answers","sha256"},
          "不是可识别的答卷，请重新导出")
    supplied=obj.pop("sha256")
    check(isinstance(supplied,str) and supplied==digest(obj),"答卷校验不符，请重新导出")
    answers=obj.pop("answers")
    slot,batch=obj["slot"],obj["batch"]
    check(slot in (("T",) if trial else ("A","B")) and re.fullmatch("[a-f0-9]{24}",batch),
          "答卷类型或批次不匹配")
    expected,ids,_=pairing(cards,batch,slot)
    check(obj==expected,"答卷与任务版本或样本不符")
    check(isinstance(answers,dict) and set(answers)==set(ids),"题号不完整，不能揭晓")
    spec=TRIAL if trial else RESEARCH
    for row in answers.values():
        check(isinstance(row,dict) and set(row)==set(spec),"答卷字段不完整")
        for key,(_,choices) in spec.items():
            check(row[key] in choices,"答卷中有未定义选项")
        if trial:
            check(all((row["outcome"]=="未尝试")==(v=="未尝试") for v in row.values()),"未尝试项目需统一选择未尝试")
    return batch,slot,[answers[k] for k in ids],supplied


def agreement(left,right):
    n=len(left)
    check(n==len(right),"判读项目不齐")
    pairs=Counter(zip(left,right))
    same=sum(a==b for a,b in zip(left,right))
    l,r=Counter(left),Counter(right)
    expected=sum(v*r[k] for k,v in l.items())
    den=n*n-expected
    return dict(n=n,same=same,rate=100*same/n if n else None,
                kappa=(n*same-expected)/den if den else None,
                matrix=[dict(left=a,right=b,count=k) for (a,b),k in sorted(pairs.items())])


def review(data,papers):
    check(isinstance(papers,list) and len(papers)==2,"请先收齐同一批两份独立答卷")
    cards=prompts(data)
    entries=[parse(p,cards,False) for p in papers]
    check({e[1] for e in entries}=={"A","B"} and entries[0][0]==entries[1][0],
          "需要同一批的 A、B 两份答卷")
    entries.sort(key=lambda e:e[1])
    results=[]
    for i,(question,entry) in enumerate(cards):
        a,b=(e[2][i] for e in entries)
        verdict=reveal(data,entry)
        diff=[label for key,(label,_) in RESEARCH.items() if a[key]!=b[key]]
        results.append(dict(number=i+1,question=question,A=a,B=b,diff=diff,**verdict))
    comparisons=[]
    for kind in ("行情截面","纪要情景"):
        block=[x for x in results if x["question"]["kind"]==kind]
        for key in ("signal","status","view"):
            for left,right in (("A","B"),("A","program"),("B","program")):
                if right=="program" and not block[0]["program"]:
                    continue
                a,b=([x[axis][key] for x in block] for axis in (left,right))
                comparisons.append(dict(kind=kind,axis=RESEARCH[key][0],left=left,right=right,**agreement(a,b)))
    return dict(schema=VERSION,batch=entries[0][0],receipts={e[1]:e[3] for e in entries},
                comparisons=comparisons,results=results)


def trials(papers):
    check(isinstance(papers,list) and 1<=len(papers)<=40,"每次导入 1 至 40 份独立试用记录")
    cards=[(x,None) for x in TASKS]
    reports=[parse(p,cards,True) for p in papers]
    check(len({r[0] for r in reports})==len(reports),"同一批次的试用记录不能重复统计，请为每人单独生成")
    stats=[]
    for i,task in enumerate(TASKS):
        group=[r[2][i] for r in reports]
        independent=[r for r in group if r["outcome"]=="独立完成"]
        stats.append(dict(task=task["kind"],attempts=sum(r["outcome"]!="未尝试" for r in group),
                          independent=len(independent),
                          counts={k:dict(Counter(r[k] for r in group)) for k in TRIAL}))
    return dict(schema=VERSION,count=len(reports),stats=stats,
                records=[dict(batch=r[0],sha256=r[3],answers=r[2]) for r in reports])


def dispatch(root, action, obj):
    data=Path(__file__).resolve().parents[1]/"data"
    try:
        if action=="blind216.info":
            return dict(schema=VERSION,market=sum(map(len,DAYS.values())),notes=len(NOTES),
                        tasks=[x["kind"] for x in TASKS])
        if action=="blind216.pack":
            check(obj.get("kind") in ("research","trial"),"请选择任务类型")
            return generate(data,obj["kind"]=="trial")
        if action=="blind216.review":
            return review(data,obj.get("papers"))
        if action=="blind216.trials":
            return trials(obj.get("papers"))
        raise ValueError("未知盲测操作")
    except (TypeError,KeyError,UnicodeError,AttributeError,RecursionError,IndexError) as exc:
        raise ValueError("无法核对答卷，请检查导出文件") from exc
