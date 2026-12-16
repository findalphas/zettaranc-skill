"""本机工作台的知识查询、发现、审核和版本操作。使用原 CLI 的账本与证据口径。"""
from datetime import datetime
from functools import lru_cache
import re

import atlas
import discovery
import knowledge
import knowledge_lineage
import note_ledger
import note_versions
from lookup import date, load


@lru_cache(maxsize=1)
def _archive():
    return load("originals.json")


def original_link(uid):
    record = _archive().get(uid)
    if record:
        return "/reader/pages/" + record["path"].split("/")[-1][:-3] + ".html#src-" + uid
    day = uid.partition(":")[0]
    if re.fullmatch(r"\d{8}", day) and day in _public_graph()["nodes"]:
        return f"/reader/pages/{day}.html#offline-sources"
    return ""


def _value(data, key, maximum=300, *, optional=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > maximum or "\0" in value:
        raise ValueError("输入格式或长度不符 " + key)
    value = value.strip()
    if not value and not optional:
        raise ValueError("缺少必填内容 " + key)
    return value


def _day(value):
    if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        value = value.replace("-", "")
    try:
        return date(value)
    except ValueError:
        raise ValueError("请提供有效的日历日期") from None


def _clock(data):
    raw = _value(data, "at", 40, optional=True)
    return note_ledger.utc(raw) if raw else None


def _offset(data):
    offset = data.get("offset", 0)
    if type(offset) is not int or offset < 0:
        raise ValueError("起始位置应为非负整数")
    return offset


@lru_cache(maxsize=1)
def _public_graph():
    # 只缓存发行版的公开图。个人批次和历史截面按请求重新校验。
    return atlas.compile_graph()


def _query(data, home, updates):
    query = _value(data, "q", 120)
    kind = _value(data, "kind", 20, optional=True)
    if kind and kind not in atlas.KINDS:
        raise ValueError("未知检索分类")
    at = _clock(data)
    if at and data["demo"]:
        raise ValueError("请切换到个人模式查看本地采纳记录")
    final_day = knowledge_lineage.instant_day(at) if at else None
    end = _value(data, "end", 10, optional=True)
    end = _day(end) if end else final_day
    if at and end > final_day:
        raise ValueError("资料日不能晚于采纳截点所在的北京时间日期")
    strict = data.get("strict", False)
    if type(strict) is not bool or (strict and not end):
        raise ValueError("严格查证时请先选择截止日")
    extra, meta = ([], None) if data["demo"] else knowledge_lineage.select_local(updates, home, at)
    graph = atlas.compile_graph(end=end, strict=strict, extra=extra) if end or extra else _public_graph()
    hits = atlas.search(graph, query, kind or None)
    index = _offset(data)
    page = hits[index:index+20]
    nodes = graph["nodes"]

    def brief(uid):
        node = nodes[uid]
        return dict(id=uid, label=node["label"], kind=atlas.KINDS[node["kind"]],
                    cut=node["cut"], layer=node["layer"])

    result = dict(items=[brief(uid) for uid in page], total=len(hits), offset=index,
                  kinds=atlas.KINDS, end=end, local=bool(extra), selected=None,
                  adoption=knowledge_lineage.explain(meta) if meta else "")
    if page:
        uid = _value(data, "selected", 120, optional=True) or page[0]
        if uid not in page:
            raise ValueError("检索范围已变化，请重新搜索")
        info = atlas.describe(graph, uid, limit=60)
        # 日期页保留全部段号，长篇补充材料也能查到最后一段。
        links = info["neighbors"]
        if info["total"] > len(links) and nodes[uid]["kind"] == "session":
            links = atlas.neighbors(graph, uid)
        related = [dict(brief(item["id"]), **item) for item in links]
        result.update(selected=info["node"], context=info["context"],
                      original=original_link(uid) if not end and uid in _public_graph()["nodes"] else "",
                      in_public_graph=not end and uid in _public_graph()["nodes"],
                      related=related, linked=info["total"])
    return result


def _queue(data, home):
    at = _clock(data)
    if data["demo"] and at:
        raise ValueError("演练不读取个人审批历史")
    today = (knowledge_lineage.instant_day(at) if at else
             datetime.now(knowledge.ZONE).strftime("%Y%m%d"))
    items, latest = [], []
    areas = ("demo",) if data["demo"] else ("inbox", "live")
    for area in areas:
        target = home/area
        rows = knowledge.pending(target, today, at)
        items.extend(dict(i, area=area) for i in rows)
        for run in reversed(knowledge.history(target)):
            summary = knowledge.read(run/"result.json")
            if at and note_ledger.utc(summary["observed"]) > at:
                continue
            latest.append(dict(area=area, observed=summary["observed"], counts=summary["counts"],
                               found=len(summary["items"]), errors=summary["errors"]))
            break
    index = _offset(data)
    return dict(total=len(items), items=items[index:index+20], latest=latest, offset=index, at=at)


def _collect(action, data, home, updates):
    now = datetime.now(knowledge.ZONE)
    if action == "demo":
        if not data["demo"]:
            raise ValueError("离线演练只在模拟模式运行")
        config = dict(items=load("knowledge-demo.json"))
    elif action == "live":
        if data.get("confirmed") is not True:
            raise ValueError("联网前请明确确认来源与范围")
        config = load("knowledge.json")
    else:
        item = dict(title=_value(data,"title"), summary=_value(data,"summary",800),
                    url=_value(data,"url",4096), published=_day(_value(data,"published",10)))
        if item["published"] > now.strftime("%Y%m%d"):
            raise ValueError("资料日不能晚于今天")
        try:
            discovery.normalize_item(item)
        except (ValueError, TypeError, AssertionError, IndexError) as exc:
            raise ValueError("请检查线索文字或公开网页地址") from exc
        config = dict(items=[item])
    # 地址只能来自发行版内置配置。手工录入的 URL 仅作来源字段，不发请求。
    result, _ = knowledge.collect(home/action, action, config, now, updates=updates,
                                  fetch=discovery.fetch_bytes if action == "live" else None)
    return dict(found=len(result["items"]), counts=result["counts"], errors=result["errors"],
                observed=result["observed"])


def _versions(data, updates):
    at = _clock(data)
    if not at:
        status = note_versions.status(updates)
        status.update(at=None, note="")
        rows = note_ledger.read_batches(updates)
    else:
        rows, meta = note_ledger.replay(at, root=updates)
        events, inactive = note_versions.history(updates, note_ledger.read_batches(updates), at=at)
        batches = [dict(info, batch=key, active=key in meta["included"],
                        replacement=inactive.get(key), excluded=key in meta["excluded_dependency"])
                   for key, info in meta["batches"].items()]
        status = dict(batches=batches, events=events, at=at, note=knowledge_lineage.explain(meta))
    status["titles"] = {r["key"]:r["title"] for r in rows}
    status["batches"].sort(key=lambda b:b["imported_at"] or "", reverse=True)
    return status


def _approve(data, home, updates):
    area = _value(data, "area")
    if area not in ("live", "inbox"):
        raise ValueError("只能审核个人模式下的正式候选")
    root = home/area
    key = _value(data, "candidate", 20)
    decision = _value(data, "decision")
    if decision not in ("accept", "reject"):
        raise ValueError("请选择采纳或驳回")
    now = datetime.now(knowledge.ZONE).strftime("%Y%m%d")
    row = next((r for r in knowledge.pending(root, now) if r["id"] == key), None)
    if not row:
        raise ValueError("候选已处理或发生修订，请刷新待核资料")
    doc = dict(candidate=key, action=decision, source=row["url"], title=row["title"],
               reason=_value(data,"reason",500))
    if decision == "accept":
        doc.update(author=_value(data,"author",120), text=_value(data,"text",10000),
                   published=_day(_value(data,"published",10)), date=_day(_value(data,"date",10)),
                   changes=[])
        if doc["date"] > doc["published"]:
            raise ValueError("讨论日不能晚于资料日")
        if data.get("topic"):
            doc["changes"].append(dict(topic=_value(data,"topic",40), line=1,
                     relation=_value(data,"relation",10), claim=_value(data,"claim",500),
                     condition=_value(data,"condition",500), counter=_value(data,"counter",500),
                     prior=_value(data,"prior",120,optional=True) or None))
    preview = knowledge.review(root, doc, updates=updates)
    if "expect" not in data:
        return dict(preview=preview, expect=preview["expect"], written=False)
    if _value(data,"expect",64) != preview["expect"]:
        raise ValueError("审核单已变化，请重新预览")
    return dict(written=True, receipt=knowledge.review(root, doc, apply=True,
                expect=preview["expect"], updates=updates))


def _change(data, updates):
    change = _value(data, "change", 10)
    batch = _value(data, "batch", 24)
    reason = _value(data, "reason", 500)
    replacement = _value(data, "replacement", 24, optional=True) or None
    preview = note_versions.change(change, batch, reason, replacement=replacement, root=updates)
    expected = knowledge.digest([preview, note_versions.status(updates)])
    if "expect" not in data:
        return dict(written=False, preview=preview, expect=expected)
    if _value(data,"expect",64) != expected:
        raise ValueError("批次状态或操作已变化，请重新预览")
    return note_versions.change(change, batch, reason, replacement=replacement, root=updates, apply=True)


_FIELDS = {
    "library.query": "q end at strict kind selected offset",
    "library.queue": "offset at",
    "library.live": "confirmed",
    "library.demo": "",
    "library.inbox": "title published url summary",
    "library.versions": "at",
    "library.approve": "area candidate decision reason text author date published topic relation "
                       "prior claim condition counter expect",
    "library.change": "change batch reason replacement expect"
}


def handle(action, data, root):
    if not isinstance(data,dict) or type(data.get("demo")) is not bool:
        raise ValueError("请指定模拟或个人模式")
    if action not in _FIELDS or set(data)-{"demo"}-set(_FIELDS[action].split()):
        raise ValueError("不支持此知识操作或附加参数")
    if data["demo"] and action not in ("library.query","library.demo","library.queue"):
        raise ValueError("请切换到个人模式。模拟资料不可采纳或管理私人档案")
    home, updates = root/"local"/"knowledge", root/"local"/"updates"
    if action == "library.query":
        return _query(data,home,updates)
    if action == "library.queue":
        return _queue(data,home)
    if action == "library.versions":
        return _versions(data,updates)
    if action == "library.approve":
        return _approve(data,home,updates)
    if action == "library.change":
        return _change(data,updates)
    return _collect(action.split(".")[1],data,home,updates)
