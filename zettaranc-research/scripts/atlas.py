"""离线知识图谱。查术语、追原段、比较观点和反证，保留关联方向。"""
import argparse
from collections import defaultdict
import json
import sys
import webbrowser

sys.dont_write_bytecode = True
from atlas_graph import VERSION, KINDS, WEAK, audit, compile_graph, neighbors, path, resolve, search
from lookup import data, date
from note_ledger import records, escape
from note_ledger import ROOT
import knowledge_lineage as lineage


def describe(graph, uid, limit=20, weak=True):
    """直接关系、上下段与上游出处各自列示。分页上限只限制邻接清单。"""
    nodes = graph["nodes"]
    node = nodes[uid]
    direct = neighbors(graph,uid,weak)
    visible = direct[:limit]
    result = dict(node=node, total=len(direct), neighbors=visible, context=[], evidence=[],
                  titles={x["id"]:nodes[x["id"]]["label"] for x in visible})
    if node["kind"]=="paragraph":
        result["context"] = [nodes[node[key]] for key in ("prev","next") if node.get(key)]
    # 有限的证据链。只沿明确的出处关系下钻，不把同场参考当作原始引用。
    index = defaultdict(list)
    for a,rel,b in graph["edges"]:
        if rel in ("释义依据","研读参照","概念引文","观点依据","所属日期页","摘要依据",
                   "汇编索引","同场参照","收录观点","相关主题","同址出处"):
            index[a].append((rel,b))
    visited = {uid}
    queue = [uid]
    for start in queue:
        for rel,b in index[start]:
            if b not in visited:
                queue.append(b)
                visited.add(b)
            result["evidence"].append(dict(start=start,relation=rel,node=nodes[b],weak=rel in WEAK))
    return result


def _node_line(row):
    info = [KINDS[row["kind"]]]
    if not row["label"].startswith(row["id"]+"　"):
        info.append(row["id"])
    info.append(row["label"])
    if row.get("origin"):
        info.append(row["origin"])
    if row.get("layer"):
        info.append(row["layer"])
    if row["day"]:
        info.append("讨论 "+row["day"])
    if row["cut"]:
        proxy = row.get("proxy") or row.get("origin")=="微博纪要"
        info.append(("来稿日期 " if proxy else "资料日 ")+row["cut"])
    return "　".join(escape(x) for x in info)


def _body(row):
    out = [row["detail"]]
    if row.get("aliases"):
        out.append("检索词　"+"、".join(row["aliases"]))
    if row.get("codes"):
        out.append("历史例码　"+"、".join(row["codes"]))
    if row.get("note") and row.get("note")!=row.get("warning"):
        out.append(row["note"])
    if row.get("warning"):
        out.append(("反证　" if row["kind"]=="event" else "辨析　")+row["warning"])
    if row.get("author"):
        out.append("整理者　"+row["author"])
    if row.get("batch"):
        out.append("批次 "+row["batch"]+"　采纳时间 "+(row.get("imported_at") or "旧稿未记录"))
    for receipt in row.get("receipts",()):
        out.append("候选 "+receipt["candidate"]+"　发现 "+receipt["discovered_at"]+
                   "　审核 "+receipt["reviewed_at"]+"　归档 "+receipt["run"])
    for rule in row.get("rules",()):
        out.append(rule["layer"]+" "+rule["id"]+"　"+rule["condition"]+rule["failure"]+
                   rule["reason"]+"　参照 "+"、".join(rule["refs"]))
    yield from map(escape,out)
    for name, field in (("查看出处","link"),("来源地址","source"),("知识库","site"),("固定版本","git")):
        if row.get(field):
            yield f"[{name}]({row[field]})"
    for k,v in row.get("external",{}).items():
        yield f"[{k} 上游目录，未定位单篇]({v})"


def report(result, command):
    lines=["# 知识图谱　"+("截至 "+result["end"] if result["end"] else "全期回顾"),""]
    if result.get("adoption"):
        lines.append(lineage.explain(result["adoption"]))
    if result["strict"]:
        lines.append("仅纳入有可见日期的材料，排除仅有来稿日期的整理稿。")
    lines.append("线索、释义和编辑归纳均须回原段核对。关系数量不代表证据强度。")
    if command=="search":
        lines.append(f"匹配 {result['total']} 项，列出 {len(result['items'])} 项。")
        for row in result["items"]:
            lines.append("- "+_node_line(row))
            if row["kind"]=="term":
                lines.append("  - "+escape(row["detail"])+"　"+escape(row["warning"]))
    elif command=="show":
        lines += ["", "## "+_node_line(result["node"]),"",*_body(result["node"])]
        if result["context"]:
            lines += ["","## 相邻段落",""]
            lines.extend("- "+escape(row["id"])+"　"+escape(row["detail"]) for row in result["context"])
        lines += ["","## 逐级查证",""]
        for entry in result["evidence"]:
            row=entry["node"]
            mark = "（仅为线索）" if entry["weak"] else ""
            lines += [f"- {entry['start']} → {entry['relation']}{mark} → "+_node_line(row)]
            lines.extend("  - "+item for item in _body(row))
        lines += ["",f"## 直接关联　共 {result['total']} 项",""]
        for rec in result["neighbors"]:
            arrow = "←" if rec["reverse"] else "→"
            lines.append(f"- {arrow} {rec['relation']}　{rec['id']}　"+escape(result["titles"][rec["id"]]))
    elif command=="path":
        steps = result["steps"]
        if steps is None:
            lines.append("指定范围内未找到路径。可另加 --loose 查看字面提及和主题关联。")
        elif not steps:
            lines.append("起点与终点相同。")
        else:
            lines += ["路径只解释如何查到材料，不能推出因果或讲者认同。"]
            for step in steps:
                arrow = "←" if step["reverse"] else "→"
                mark = "（线索）" if step["weak"] else ""
                lines.append(f"- {step['start']} {arrow} {step['relation']}{mark} {arrow} {step['end']}")
            for row in result["nodes"]:
                lines += ["", "## "+_node_line(row),"",*_body(row)]
    return "\n".join(lines)


def parse(argv):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    sub=p.add_subparsers(dest="command",required=True)
    for name,title in (("search","检索词条和正文"),("show","查看一个条目的释义、反证及出处"),
                       ("path","按编号或名称找两点间的关系"),("audit","统计可见范围"),
                       ("export","生成本地单文件交互图谱")):
        q=sub.add_parser(name,help=title)
        q.add_argument("--end",type=date,help="可见日期 YYYYMMDD。限定日期时不引入全期名词和概念卡")
        q.add_argument("--strict",action="store_true",help="另排除仅有来稿日期的纪要")
        q.add_argument("--include-local",action="store_true",help="加入本地已生效的增量稿")
        q.add_argument("--as-known-at",help="本地采纳时间截点，须配合 --include-local 和带时区 ISO 时间")
        if name in ("search","show","path"):
            q.add_argument("query")
        if name in ("search","show"):
            q.add_argument("--limit",type=int,default=20)
        if name=="search":
            q.add_argument("--kind",choices=KINDS)
        elif name=="show":
            q.add_argument("--direct",action="store_true",help="邻接列表隐藏弱关系")
        elif name=="path":
            q.add_argument("target")
            q.add_argument("--loose",action="store_true",help="允许字面提及和主题线索")
            q.add_argument("--depth",type=int,default=6,choices=range(1,11))
        if name=="export":
            q.add_argument("--open",action="store_true",help="打开本机文件")
            q.add_argument("--json",action="store_true",help="生成完整 JSON 图数据")
        else:
            q.add_argument("--json",action="store_true")
    a=p.parse_args(argv)
    if not 1<=getattr(a,"limit",1)<=500:
        p.error("返回条数应在 1 至 500 之间")
    if a.as_known_at:
        if not a.include_local:
            p.error("按本地采纳时刻重放须指定 --include-local")
        try:
            day=lineage.instant_day(a.as_known_at)
        except ValueError as exc:
            p.error(str(exc))
        if a.end and a.end>day:
            p.error("资料日不得晚于采纳截点所在的北京时间日期")
        a.end=a.end or day
    if a.strict and not a.end:
        p.error("严格截断须指定 --end")
    return a


def main(argv=None):
    a=parse(argv)
    try:
        extra,adoption=lineage.select_local(ROOT,ROOT.parent/"knowledge",a.as_known_at) if a.include_local else ([],None)
        graph=compile_graph(end=a.end,strict=a.strict,extra=extra)
        if adoption:
            graph.update(adoption=adoption,adoption_note=lineage.explain(adoption))
        if a.command=="export":
            from atlas_page import export
            output = export(graph, data.parent.parent/"local"/"atlas", private=a.include_local, as_json=a.json)
            print("本机导出",output)
            if a.open:
                webbrowser.open(output.as_uri())
            return 0
        if a.command=="audit":
            result=audit(graph)
        elif a.command=="search":
            ids=search(graph,a.query,a.kind)
            result=dict(total=len(ids),items=[graph["nodes"][i] for i in ids[:a.limit]])
        elif a.command=="show":
            result=describe(graph,resolve(graph,a.query),a.limit,not a.direct)
        else:
            start, goal = resolve(graph,a.query), resolve(graph,a.target)
            steps=path(graph,start,goal,a.loose,a.depth)
            ids=[start]+[s["end"] for s in steps or []]
            result=dict(start=start,goal=goal,steps=steps,nodes=[graph["nodes"][i] for i in ids])
        result.update(version=VERSION,end=a.end or "",strict=a.strict,local=graph["local"])
        if adoption:
            result.update(adoption=adoption)
        print(json.dumps(result,ensure_ascii=False,indent=2) if a.json or a.command=="audit"
              else report(result,a.command))
        return 0
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print("图谱查询未完成　"+str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
