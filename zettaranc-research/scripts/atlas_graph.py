"""把公开材料和可选的已审核增量编成可离线查询的有向图。"""
from collections import Counter, defaultdict
import re

import atlas_evidence
import atlas_terms
import evidence_layers
import views
from casebook import VERSION
from lookup import date, load, norm

KINDS = {"concept":"概念", "term":"术语", "topic":"主题", "event":"观点",
         "paragraph":"原段", "session":"日期页", "source":"来源", "index":"目录"}
# 以下仅供导航，禁止在默认的证据路径中用相同字样或共同分类搭桥。
WEAK = ("材料字面命中", "正文提及", "同名索引", "辨析", "相关主题", "汇编索引", "同址出处",
        "同场参照", "两库同列", "GitHub 链接", "网站链接", "同词主题", "目录收录")
LEVELS = {"明":"直接说明","强":"语境支持","歧":"多义","疑":"待核","外":"外部词表"}


def _add(nodes, uid, kind, label, detail, **fields):
    if uid in nodes:
        raise ValueError("编号重复 " + uid)
    nodes[uid] = dict({"id":uid, "kind":kind, "label":label, "detail":detail,
                       "day":"", "link":"", "cut":""}, **fields)


def _concepts(nodes, edges):
    graph = load("graph.json")
    cards = load("concept-cards.json")
    if set(graph) != set(cards):
        raise ValueError("概念卡片未与上游目录对齐")
    names = defaultdict(set)
    for key, item in graph.items():
        card = cards[key]
        uid = "C:" + key
        _add(nodes, uid, "concept", item["name"], card["hint"], warning=card["caution"],
             aliases=card["aliases"], group=item["group"], site=item["site"], git=item["git"] or "")
        for alias in [item["name"], key] + card["aliases"]:
            names[norm(alias)].add(uid)
        a, b = set(item["K"]), set(item["W"])
        for target in sorted(a | b):
            relation = "两库同列" if target in a & b else "GitHub 链接" if target in a else "网站链接"
            edges.append((uid,relation,"C:"+target))
        edges.extend((uid,"概念引文",ref) for ref in item["cited"])
        edges.extend((uid,"材料字面命中",ref) for ref in item["hits"])
        edges.extend((uid,"研读参照",ref) for ref in card["refs"] if ref not in item["cited"])
        edges.extend((uid,"相关主题","V:"+topic) for topic in card["topics"])
    return names


def _terms(nodes, edges, names):
    for item in atlas_terms.cards():
        uid = item["id"]
        _add(nodes,uid,"term",item["names"][0],item["meaning"],
             aliases=item["names"],codes=item["codes"],origin=LEVELS[item["level"]],
             level=item["level"],warning=item["warning"] or item["note"],note=item["note"],
             external={x:atlas_terms.EXTERNAL[x] for x in item["external"]},group=item["group"])
        edges.extend((uid,"释义依据",ref) for ref in item["refs"])
        edges.extend((uid,"辨析",ref) for ref in item["related"] if uid != ref)
        for alias in item["names"]:
            k = norm(alias)
            for other in sorted(names[k]):
                if other.startswith("C:"):
                    edges.append((uid,"同名索引",other))
            names[k].add(uid)


def _indexes(nodes, edges):
    # 目录关系只方便浏览。没有可核实原段的词条仍明确保留在所属词类。
    groups = defaultdict(list)
    for uid, n in nodes.items():
        kind = n["kind"]
        if kind in ("concept","term"):
            groups[kind,n["group"]].append(uid)
        elif kind=="source":
            groups[kind,n["author"]].append(uid)
        elif uid.startswith("词"):
            groups["paragraph","随附词表"].append(uid)
    count = Counter()
    for (kind,name), ids in groups.items():
        i = count[kind]
        count[kind]+=1
        if kind=="source":
            key, link = "group"+str(i), f"references/archive.md#group{i}"
        elif kind=="term":
            key = f"n{i+1:02d}"
            link = "references/glossary.md#"+key
        elif kind=="paragraph":
            key, link = "terms", "data/terms.md"
        else:
            key = "c"+(name[:2] if name[:2].isdigit() else "09")
            link = "references/concepts.md" if key!="c09" else "references/integration.md"
        index = "I:"+key
        _add(nodes,index,"index",name,f"收录 {len(ids)} 项。分类仅供浏览，同组内容不能互相佐证。",
             origin=KINDS[kind]+"目录",link=link)
        edges.extend((index,"目录收录",uid) for uid in ids)


def _mentions(nodes, edges, names):
    # 一字词、纯数字和单字母不扩大召回。英文缩写保留词界，SB1 不作为 B1。
    keys = sorted((k for k in names if len(k) >= 2 and not k.isdigit()), key=lambda k:(-len(k),k))
    def word(k):
        left = "(?<![a-z0-9])" if k[0].isascii() and k[0].isalnum() else ""
        right = "(?![a-z0-9])" if k[-1].isascii() and k[-1].isalnum() else ""
        return left+re.escape(k)+right
    match = re.compile("|".join(map(word,keys)))
    for uid, row in nodes.items():
        if row["kind"] == "paragraph":
            for k in sorted(set(match.findall(norm(row["detail"])))):
                edges.extend((i,"正文提及",uid) for i in sorted(names[k]))


def _events(nodes, edges, end, strict, extra, names):
    selected = views.select(end=end,strict=strict,extra=extra)
    for key, topic in selected.items():
        records = [e for e in topic["events"] if e["ref"] in nodes]
        if not records:
            continue
        parent = "V:"+key
        _add(nodes,parent,"topic",topic["title"],"按资料日回读观点、适用条件与反证。",
             aliases=topic["keywords"],origin="项目归纳")
        for word in topic["keywords"]:
            for other in sorted(names.get(norm(word),())):
                edges.append((other,"同词主题",parent))
        known = {e["id"] for e in records}
        for e in records:
            uid = e["id"]
            _add(nodes,uid,"event",e["claim"],e["condition"],warning=e["counter"],
                 group=topic["title"],origin=e["relation"],ref=e["ref"],day=e["day"] or "",
                 cut=e["cut"] or "",link=e["link"],proxy=e["kind"]=="来稿日期")
            edges.append((parent,"收录观点",uid))
            edges.append((uid,"观点依据",e["ref"]))
            if e["prior"] in known:
                edges.append((uid,e["relation"],e["prior"]))


def compile_graph(end=None, strict=False, extra=()):
    if end is not None:
        date(end)
    if strict and not end:
        raise ValueError("严格截断须指定 --end")
    nodes, edges = atlas_evidence.compile_evidence(end=end,strict=strict,extra=extra)
    edges = list(edges)
    # 完整词表、编者概念解释和关系只适于回顾，不能暗示在历史截面已知。
    names = {}
    if not end:
        names = _concepts(nodes,edges)
        _terms(nodes,edges,names)
        _indexes(nodes,edges)
        _mentions(nodes,edges,names)
    _events(nodes,edges,end,strict,extra,names)
    evidence_layers.annotate(nodes,bool(end))
    edges = list(dict.fromkeys(edges))
    for a, rel, b in edges:
        if not rel or a not in nodes or b not in nodes or a == b:
            raise ValueError(f"关系端点待核 {a} {rel} {b}")
    return dict(version=VERSION, end=end or "", strict=strict, local=bool(extra),
                kinds=KINDS, weak=list(WEAK), nodes=nodes, edges=edges)


def audit(graph):
    nodes, edges = graph["nodes"], graph["edges"]
    return dict(version=VERSION, end=graph["end"],strict=graph["strict"],local=graph["local"],
                nodes=len(nodes),edges=len(edges),types=dict(Counter(r["kind"] for r in nodes.values())),
                relations=dict(Counter(rel for _,rel,_ in edges)))


def canonical(q):
    q = norm(q)
    return re.sub(r"^(\d{8}):(\d+)$",r"\1:l\2",q)


def rank(item, q, terms):
    if q == norm(item["id"]):
        return 0
    kind = item["kind"]
    if q == norm(item["label"]):
        return 1 if kind == "concept" else 3
    if any(norm(k)==q for k in item.get("aliases",())):
        return {"concept":2,"term":3}.get(kind,5)
    if item["id"] in terms:
        return 4 + terms[item["id"]]*0.001
    if q in norm(item["label"]) or any(q in norm(k) for k in item.get("aliases",())):
        return 6
    if q in norm(" ".join(str(item.get(k,"")) for k in ("detail","warning","note","author","group"))):
        return 7
    return None


def search(graph, query, kind=None):
    q = canonical(query)
    if not q:
        raise ValueError("请输入关键词或编号")
    terms = {t:i for i,t in enumerate(atlas_terms.search(query))} if not graph["end"] else {}
    found = []
    for k,row in graph["nodes"].items():
        if kind and row["kind"]!=kind:
            continue
        score = rank(row,q,terms)
        if score is not None:
            found.append((score,-int(row["cut"] or 0),k))
    return [k for _,_,k in sorted(found)]


def resolve(graph, query):
    ids = search(graph,query)
    if not ids:
        raise ValueError("当前范围无匹配，请核对关键词、资料日与来源类型")
    nodes = graph["nodes"]
    q = canonical(query)
    if norm(ids[0]) == q:
        return ids[0]
    exact = [i for i in ids if q in {norm(t) for t in [nodes[i]["label"]]+nodes[i].get("aliases",[])}]
    for category in ("concept","term","topic"):
        group = [i for i in exact if nodes[i]["kind"] == category]
        if len(group) == 1:
            return group[0]
        if group:
            ids = group
            break
    else:
        direct = [i for i in ids if any(norm(c)==atlas_terms.security_key(q) for c in nodes[i].get("codes",()))]
        if len(direct)==1:
            return direct[0]
        if len(ids)==1:
            return ids[0]
    raise ValueError("存在多种匹配，请用 search 查证后指定编号　"+"、".join(ids[:8]))


def neighbors(graph, origin, loose=True):
    nodes = graph["nodes"]
    links = []
    for a,rel,b in graph["edges"]:
        if origin not in (a,b) or (not loose and rel in WEAK):
            continue
        target = a if origin==b else b
        links.append(dict(id=target,relation=rel,reverse=origin==b,weak=rel in WEAK))
    return sorted(links,key=lambda x:(x["weak"],x["relation"] in ("正文提及","材料字面命中"),
                    -int(nodes[x["id"]]["cut"] or 0),x["id"]))


def path(graph, start, goal, loose=False, depth=6):
    """按邻接关系双向找最短路径，保留实际边的方向。"""
    if start==goal:
        return []
    adj = defaultdict(list)
    for a,rel,b in graph["edges"]:
        if loose or rel not in WEAK:
            adj[a].append((b,rel,False))
            adj[b].append((a,rel,True))
    # 同样长度优先选择线索少、逆向少的路径，避免绕过原段走共同引用。
    layer = {start:(0,0,[])}
    visited = {start}
    for _ in range(depth):
        following = {}
        for here, (weak_count,back,steps) in layer.items():
            for nxt,rel,reverse in adj[here]:
                if nxt in visited:
                    continue
                cost = (weak_count+(rel in WEAK),back+reverse)
                if nxt in following and following[nxt][:2]<=cost:
                    continue
                new = steps+[dict(start=here,end=nxt,relation=rel,reverse=reverse,weak=rel in WEAK)]
                following[nxt] = (*cost,new)
        if goal in following:
            return following[goal][2]
        if not following:
            break
        visited.update(following)
        layer = following
    return None
