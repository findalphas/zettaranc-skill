"""按资料可见日建立正文、日期页及外部出处。不会主动读取本地增量。"""
from functools import lru_cache
from pathlib import Path
import re

from lookup import data, date, entries, load
from note_ledger import PROFILE, url, visible
from knowledge_lineage import match_source


@lru_cache(maxsize=180)
def _body(path):
    # 固定发行稿可复用，只缓存原始文本，不缓存可变节点或个人稿。
    return tuple(entries(path))


def _put(nodes, key, kind, label, detail, day, cut, link, **attrs):
    if key in nodes:
        raise ValueError("重复的出处坐标 " + key)
    nodes[key] = dict(id=key, kind=kind, label=label, detail=detail,
                      day=day, cut=cut, link=link, **attrs)


def _paragraphs(nodes, edges, items, page=None):
    # 段号沿用原件，空行和删节会使编号不连续。前后段按实际位置查。
    session = page["id"] if page else ""
    keys = [session + ":" + a if page else "词" + a[1:] for a, _ in items]
    base = page["link"] if page else "data/terms.md"
    for i, (anchor, text) in enumerate(items):
        key = keys[i]
        brief = text if len(text) <= 24 else text[:23] + "…"
        _put(nodes, key, "paragraph", key + "　" + brief, text,
             page["day"] if page else "", page["cut"] if page else "",
             base + "#" + anchor if base else "", session=session,
             origin=page["origin"] if page else "随附词表",
             prev=keys[i-1] if i else "", next=keys[i+1] if i+1 < len(keys) else "")
        if page:
            edges.append((key, "所属日期页", session))


def _extra_link(row):
    # 有效增量的路径只写出相对于技能目录的最后两级，避免泄露机器路径。
    if not row.get("path"):
        return ""
    path = Path(row["path"])
    if (not re.fullmatch("[0-9a-f]{24}", path.parent.name)
            or path.name != row["key"] + ".md"):
        raise ValueError("增量来源路径不符")
    return "../local/updates/" + path.parent.name + "/" + path.name


def compile_evidence(end=None, strict=False, extra=()):
    """返回按原编号索引的节点和有向边。extra 由调用者传入已生效的版本。"""
    if end is not None:
        if not isinstance(end, str) or not re.fullmatch("[0-9]{8}", end):
            raise ValueError("截止日须为 YYYYMMDD")
        date(end)
    nodes, edges = {}, []
    bounded = end is not None or strict
    for source in load("sources.json"):
        key, cut = source["key"], source["date"]
        if end and cut > end:
            continue
        origin = {"W": "知识库资料页", "S": "新浪公开条目", "B": "哔哩哔哩专栏"}[key[0]]
        detail = ("汇编索引可关联多场讨论。索引条目只提供检索线索，不能还原每场原话。"
                  if key == "W224" else
                  "资料日按页面标示或路径日期编目。署名指资料整理者，标题不能证明原话。")
        _put(nodes, key, "source", key + "　" + source["title"], detail,
             "", cut, source["url"], author=source["speaker"], origin=origin)

    for day, row in load("sessions.json").items():
        local = row["local"]
        uncertain = "待核" in row["status"]
        if ((strict and local) or (bounded and uncertain)
                or (end and max(day, row["cut"]) > end)):
            continue
        sources = [k for k in row["ids"] if k in nodes]
        if not local and len(sources) != len(row["ids"]):
            raise ValueError("摘要关联的资料缺失或晚于截止日 " + day)
        if local:
            detail = "日期按来稿记录。微博链接仅指整理者主页，单篇发布时间未核实。关联网页只供交叉核对。"
        elif uncertain:
            detail = "讨论日期待核，暂按页面日期编目。限时查询排除此页。"
        elif row["status"] == "汇编摘要":
            detail = "本页仅据汇编索引编写，按索引资料日纳入。不能据此确定原话或当时已知条件。"
        else:
            detail = "编辑依据所列网页概述，按最晚资料日纳入。来源对应整页，单段需另查原文。"
        _put(nodes, day, "session", day + "　" + row["name"], detail, day,
             "" if uncertain else row["cut"], "data/notes/" + day + ".md",
             origin=row["status"], sources=sources, source=PROFILE if local else "",
             author="嗨大了大叔ZGNB" if local else "")
        for key in sources:
            relation = "汇编索引" if key == "W224" else "同场参照" if local else "摘要依据"
            edges.append((day, relation, key))
        _paragraphs(nodes, edges, _body(data/"notes"/(day+".md")), nodes[day])

    if not bounded:
        _paragraphs(nodes, edges, _body(data/"terms.md"))
    for row in extra:
        if row.get("disabled") or not visible(row, end) or (strict and not row["published"]):
            continue
        key, published = row["key"], row["published"] or ""
        local = row["kind"] == "local"
        detail = "本地生效稿，来源和作者按导入记录保存。"
        if row["source"] == PROFILE:
            detail += "链接仅指整理者主页。"
        if not published:
            detail += "资料日待核，限时查询排除此稿。"
        sources=match_source(row["source"],nodes)
        if sources:
            detail += "同址只证明来源地址相同，原页可能已修订。"
        receipts=[{**r,"source_id":r["source_id"] if r.get("source_id") in nodes else None}
                  for r in row.get("receipts",[])]
        _put(nodes, key, "session", row["date"] + "　" + row["title"], detail,
             row["date"], published, _extra_link(row), source=url(row["source"]),
             author=row["author"], sources=sources, origin="增量来稿" if local else "增量摘要",
             imported_at=row.get("imported_at"),receipts=receipts,
             batch=Path(row["path"]).parent.name if row.get("path") else "",
             index_sha256=row.get("index_sha256"))
        edges.extend((key,"同址出处",s) for s in sources)
        _paragraphs(nodes, edges, list(row["paragraphs"].items()), nodes[key])
    return nodes, edges
