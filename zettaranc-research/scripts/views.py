"""检索观点演变、反面证据与原始段落。日期均为 YYYYMMDD。"""
import argparse
import json
import re
from functools import lru_cache
from lookup import load, data, entries, norm, date
from note_ledger import records, RELATIONS


@lru_cache(None)
def archive():
    return load("sessions.json"),{s["key"]:s for s in load("sources.json")}


@lru_cache(None)
def paragraphs(day):
    return dict(entries(data/"notes"/(day+".md")))


def locate(ref):
    sessions,sources=archive()
    if ref in sources:
        s=sources[ref]
        return dict(day=None,cut=s["date"],kind="材料",link=s["url"],sources=[ref],excerpt=s["title"])
    day,anchor=ref.split(":")
    s=sessions[day]
    return dict(day=day,cut=None if "待核" in s["status"] else s["cut"],
                kind="来稿日期" if s["local"] else "摘要",link=f"data/notes/{day}.md#{anchor}",
                sources=s["ids"],excerpt=paragraphs(day)[anchor])


def dataset(extra=None):
    topics=load("views.json")
    ids={}
    for key,t in topics.items():
        for e in t["events"]:
            e.update(locate(e["ref"]))
    for row in records() if extra is None else extra:
        for i,c in enumerate(row["changes"],1):
            topic=c["topic"]
            if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",topic) and topic not in topics:
                raise ValueError("新主题使用小写英文标识")
            t=topics.setdefault(topic,dict(title=topic,keywords=[topic],events=[]))
            anchor=("L" if row["kind"]=="local" else "W")+str(c["line"])
            path=row["path"].as_posix()
            t["events"].append(dict(c,id=row["key"]+"."+str(i),ref=row["key"]+":"+anchor,
                         day=row["date"],cut=row["published"],kind="增量",sources=[row["source"]],
                         link="../local/updates/"+"/".join(path.split("/")[-2:])+"#"+anchor,
                         excerpt=row["paragraphs"][anchor]))
    for k,t in topics.items():
        for e in t["events"]:
            if e["id"] in ids or e["relation"] not in RELATIONS or not all(e[f] for f in ("claim","condition","counter")):
                raise ValueError("观点编号或字段异常 "+e["id"])
            ids[e["id"]]=(k,e)
        t["events"].sort(key=lambda e:(e["cut"] or "99999999",e["day"] or "",e["id"]))
    for key,(topic,item) in ids.items():
        seen={key}
        current=item
        while current["prior"]:
            prev=current["prior"]
            if prev not in ids or prev in seen or ids[prev][0]!=topic:
                raise ValueError("原观点缺失、主题不匹配或关系成环 "+prev)
            parent=ids[prev][1]
            if current["cut"] and parent["cut"] and current["cut"]<parent["cut"]:
                raise ValueError("修订早于所关联观点 "+prev)
            current=parent
            seen.add(prev)
    return topics


def select(term="",end=None,strict=False,only_conflict=False,extra=None):
    result={}
    for k,t in dataset(extra).items():
        events=[e for e in t["events"] if (not end or (e["cut"] and e["cut"]<=end))
                and (not strict or e["cut"] and e["kind"]!="来稿日期")]
        allowed={e["id"] for e in events}
        for e in events:
            if e["prior"] and e["prior"] not in allowed:
                e["prior"]=None
                e["gap"]=True
        corpus=[k,t["title"],*t["keywords"]]
        corpus.extend(e[f] for e in events for f in ("id","ref","claim","condition","counter"))
        if term and not any(norm(term) in norm(s) for s in corpus):continue
        if only_conflict:
            events=[e for e in events if e["relation"] in ("分歧","反例","失效","修正")]
        if events:result[k]=dict(t,events=events)
    return result


def render(groups,full=False,prefix=""):
    out=["# 观点与规则演变","按资料可见日排序。来稿只按原文件日期，摘要按关联页最晚资料日。独立材料只列资料日。条件与反证属于编辑提炼，分歧并列保留。"]
    for key,t in groups.items():
        out.append(f"## {t['title']}　·　{key}")
        for e in t["events"]:
            link=e["link"] if e["link"].startswith("https://") else prefix+e["link"]
            parent=" ← "+e["prior"] if e["prior"] else "　前项未纳入" if e.get("gap") else ""
            d=e["day"] or "讨论日未知"
            out.append(f"**{e['id']}　{e['relation']}**{parent}　[{e['ref']}]({link})　{d}　·　{e['kind']} {e['cut'] or '可见日待核'}")
            out.append(f"{e['claim']}。\\\n适用条件　{e['condition']}。\\\n反面证据　{e['counter']}。")
            if full:out.append("> "+e["excerpt"])
    if not groups:out.append("没有符合条件的观点记录。")
    return "\n\n".join(out)+"\n"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("term",nargs="?",default="")
    p.add_argument("--end",type=date)
    p.add_argument("--strict",action="store_true",help="排除发布日期未知或仅有来稿文件日期的材料")
    p.add_argument("--conflicts",action="store_true")
    p.add_argument("--json",action="store_true")
    p.add_argument("--full",action="store_true")
    a=p.parse_args()
    groups=select(a.term,a.end,a.strict,a.conflicts)
    if not a.full:
        for t in groups.values():
            for e in t["events"]:e.pop("excerpt")
    print(json.dumps(groups,ensure_ascii=False,indent=2) if a.json else render(groups,a.full))


if __name__=="__main__":
    main()
