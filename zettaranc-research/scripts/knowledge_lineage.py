"""连接已采纳稿与审核档案。只允许从生效的批次走向已核对的候选，不读入候选原文。"""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit, unquote
from functools import lru_cache

import note_ledger
from lookup import load

ZONE=timezone(timedelta(hours=8))


def instant_day(at):
    return datetime.fromisoformat(note_ledger.utc(at).replace("Z","+00:00")).astimezone(ZONE).strftime("%Y%m%d")


def address(link):
    """仅处理已知的等价写法。保留大小写、语义查询参数和路径分段。"""
    u=urlsplit(link)
    host=u.netloc.lower()
    if host=="www.zknowledge.site":
        host="zknowledge.site"
    path=tuple(unquote(x) for x in u.path.rstrip("/").split("/"))
    return (u.scheme,host,path,u.query)


@lru_cache(None)
def _sources():
    ids=defaultdict(list)
    for item in load("sources.json"):
        ids[address(item["url"])].append(item["key"])
    return ids


def match_source(url, nodes):
    return [i for i in _sources().get(address(url),()) if i in nodes]


def reviewed(rows, home, at=None):
    """只关联已核准版本及有效归档的摘要字段。手动导入没有伪造的审核编号。"""
    from knowledge_store import history, decisions, read
    by_key={r["key"]:dict(r,receipts=[]) for r in rows}
    if not by_key:
        return []
    limit=note_ledger.utc(at) if at else None
    for area in ("live","inbox"):
        root=home/area
        accepted=[d for d in decisions(root).values() if d.get("action")=="accept"
                  and d.get("version") in by_key and (not limit or note_ledger.utc(d["utc"])<=limit)]
        if not accepted:
            continue
        runs={p.name:p for p in history(root)}
        reports={}
        for d in accepted:
            row=by_key[d["version"]]
            if (d["run"] not in runs or d["batch"]!=row["path"].parent.name
                    or address(d["source"])!=address(row["source"])):
                raise ValueError("审核记录与批次、来源或发现档案不符")
            if d["run"] not in reports:
                reports[d["run"]]=read(runs[d["run"]]/"result.json")
            report=reports[d["run"]]
            found=next((r for r in report["items"] if r["id"]==d["candidate"]),None)
            if not found or address(found["url"])!=address(d["source"]):
                raise ValueError("原始候选与审核记录不符")
            observation=note_ledger.utc(report["observed"])
            if limit and observation>limit:
                continue
            row["receipts"].append(dict(area=area,run=d["run"],candidate=d["candidate"],
                      discovered_at=observation,reviewed_at=note_ledger.utc(d["utc"]),
                      decision_sha256=d["digest"],source_id=found.get("source_id")))
    return list(by_key.values())


def select_local(root, home, at=None):
    if at:
        rows, meta=note_ledger.replay(at,root=root)
    else:
        rows, meta=note_ledger.records(root),None
    return reviewed(rows,home,at),meta


def explain(meta):
    return (f"按采纳时刻 {meta['at']} 重放本地批次。生效 {len(meta['included'])} 批，"
            f"停用 {len(meta['disabled'])} 批，无采纳时间排除 {len(meta['excluded_undated'])} 批，"
            f"依赖不完整排除 {len(meta['excluded_dependency'])} 批。"
            "另按资料日期筛选。公开部分基于当前发行版回看，无法证明当时已收录。")
