"""只给候选资料标注可复查的线索。机器提取不更改信号或观点。"""
import re
from collections import defaultdict
from urllib.parse import unquote, urlsplit

import views
from lookup import norm
from note_history import articles, graph
from note_ledger import digest


def identity(url):
    parts = urlsplit(url)
    return (parts.hostname, unquote(parts.path).rstrip("/"), parts.query)


def extract(summary):
    """仅解析肯定的同句陈述。百分比、倍数、前一日比较与均量必须区分。"""
    result = []
    for raw in re.split(r"(?<=[。！？!?\n；;])", summary):
        if "?" in raw or "？" in raw:
            continue
        sentence = norm(raw)
        if not sentence or re.search("未必|否定|不必|无需|不要求|不需要|不能|不应|是否|不是|并非|取消|不再|不足|不到|未达到|反例|例如|假设|或者|不一定|不可|未确认", sentence):
            continue
        marks = set(re.findall(r"(?<![a-z0-9])b[123](?![0-9])", sentence))
        if len(marks) != 1:
            continue
        signal = next(iter(marks))
        if signal == "b2":
            if re.search("均量|均值|均线|周量|周线|换手率|成交额|(?<!成交)量比|五日|5日|近几日|前五", sentence):
                continue
            if not re.search("昨日|昨量|昨天|前一日|前一天|前日", sentence):
                continue
            value = sentence.replace("两成", "20%").replace("二成", "20%").replace("一成", "10%")
            if not re.search("增加|增长|放量|量增|增幅|放大|多|提升|增量|成交量(?:大于|超过|高于|>)", value):
                continue
            m = re.search(r"(?:成交量|量能|放量|量增|昨量)(?:要|须|必须|需|应|为|比|相比|较|相对|前一日|前日|昨天|昨日|昨量|前一天|增加|增长|增幅|增|放大|多|提升|的|，|,){0,8}(至少|不低于|>=|≥|超过|高于|大于|>)(?:多|放大|增加|增长|提升)?(\d{1,3}(?:\.\d+)?)%", value)
            if not m:
                m = re.search(r"(?:成交量|量能|放量|量增|昨量)(?:较|比|昨日|昨天|前日|前一日|增加|增长|增){0,6}(\d{1,3}(?:\.\d+)?)%以上", value)
                if m:
                    op, number = ">=", float(m[1])
                elif re.search(r"(?:较|比|相对)?(?:昨日|昨量|前一日|前日)(?:量|成交量)?(?:有|略有)?(?:增加|多|放大|增量)即可|成交量(?:大于|超过|高于|>)(?:昨日|昨量|前一日|前日)", value):
                    op, number = ">", 0
                else:
                    continue
            else:
                op = ">" if m[1] in ("超过","高于","大于",">") else ">="
                number = float(m[2])
            if not 0 <= number <= 300:
                continue
            rule = dict(field="B2 量增", op=op, value=number, unit="%", topic="volume",
                        current="较前日 > 0%", baseline=op == ">" and number == 0)
        elif signal == "b1":
            m = re.search(r"j(?:值)?(?:要求|需要|须|应|要)?(?:低于|小于|<)(\d{1,2})(?![\d.%])", sentence)
            if not m:
                continue
            rule = dict(field="B1 的 J 值", op="<", value=int(m[1]), unit="", topic="entry",
                        current="J < 13", baseline=int(m[1]) == 13)
        elif "实体" in sentence:
            m = re.search(r"实体(?:涨幅|幅度)?(?:不超过|至多|不超|<=|≤)(\d{1,2}(?:\.\d+)?)%", sentence)
            if not m:
                continue
            rule = dict(field="B3 实体幅度", op="<=", value=float(m[1]), unit="%", topic="sequence",
                        current="实体 ≤ 3%", baseline=float(m[1]) == 3)
        else:
            continue
        rule["text"] = raw.strip()[:150]
        rule["verdict"] = "与基线相符" if rule["baseline"] else "与基线有差异"
        result.append(rule)
    return result


def content_key(item):
    body = norm(item["summary"])
    # 无正文或极短描述只按原地址对照，避免把不同报道误合并。
    return digest(body if len(body) >= 15 else [item["url"], item["title"], body])


def relevance(item):
    return item["kind"] != "search" or bool(re.search(
        r"zettaranc|z哥|z家军|z家兵法|知行交易|知行战法|知行老师|zknowledge",
        norm(item["title"] + " " + item["summary"] + " " + unquote(item["url"]))))


def classify(items, previous, day, extra):
    """同文仅计一条线索。仍留转载链接和同 URL 前版，便于复核版本归属。"""
    archive = {identity(s["url"]): s for s in articles().values()}
    active = {identity(s["source"]): s["key"] for s in extra}
    topics = views.select(end=day, strict=True, extra=extra)
    groups, revisions, rows, stats = {}, dict(previous), [], defaultdict(int)
    for item in items:
        if not relevance(item):
            stats["irrelevant"] += 1
            continue
        if item["published"] and item["published"] > day:
            stats["future"] += 1
            continue
        url = item["url"]
        uid = digest([url, item["title"], item["summary"], item["published"], item.get("object")])[:20]
        old = previous.get(url)
        if old and old["id"] == uid:
            stats["unchanged"] += 1
            continue
        key = content_key(item)
        if key in groups:
            row = groups[key]
            if url != row["url"]:
                row["mirrors"].append(url)
            revisions[url] = dict(id=uid, body=key, candidate=row["id"])
            stats["duplicates"] += 1
            continue
        echo = next((r for r in previous.values() if r["body"] == key and (not old or r != old)), None)
        label = "修订" if old else "同文另见" if echo else "首次发现"
        source = archive.get(identity(url))
        if not old and source:
            label = "已有索引"
        if identity(url) in active:
            label = "已入库，复核版本"
        content = norm(item["title"] + " " + item["summary"])
        rules = extract(item["summary"])
        names = {r["topic"] for r in rules}
        concepts = {k for k, v in graph().items() if len(k) >= 2 and
                    (norm(k) in content or source and source["key"] in v["cited"])}
        names.update(k for k,v in topics.items() if any(norm(word) in content
                     for word in v["keywords"] if len(word) >= 2))
        refs = []
        for topic in sorted(names):
            for event in topics.get(topic, {}).get("events", [])[-3:]:
                refs.append({k:event[k] for k in ("id","ref","claim","relation","counter","cut","link")})
        if item["kind"] == "search" or not item["summary"]:
            grade, reason = "C", "检索摘要或仅有标题，须回原页"
        elif not item["published"]:
            grade, reason = "C", "资料日待核，限时判断排除"
        elif source and source["date"] == item["published"]:
            grade, reason = "A", "原链接和资料日均与来源目录吻合"
        else:
            grade, reason = "B", "有地址、日期与摘要，仍需核对原文及转引"
        if source and source["date"] != item["published"]:
            grade, reason = "C", "资料日与原目录不符，先核对修订或转载日期"
        row = dict(item, id=uid, status=label, before=old["candidate"] if old else None,
                   echo=echo["candidate"] if echo else None, mirrors=[], grade=grade, reason=reason,
                   source_id=source["key"] if source else None, local_id=active.get(identity(url)),
                   topics=sorted(names), concepts=sorted(concepts), references=refs, rules=rules)
        rows.append(row)
        groups[key] = row
        revisions[url] = dict(id=uid, body=key, candidate=uid)
    return rows, revisions, dict(stats)


def edges(rows):
    """保留有向关系与重复出处，避免把转引当成独立投票。"""
    links = []
    for row in rows:
        for relation, targets in (
            ("来自", [row["url"]]), ("相同正文", row["mirrors"]), ("前版", [row["before"]]),
            ("重复", [row["echo"]]), ("材料", [row["source_id"], row["local_id"]]),
            ("主题", row["topics"]), ("概念", row["concepts"]),
            ("复核", [r["id"] for r in row["references"]])):
            links.extend(dict(candidate=row["id"], relation=relation, target=x) for x in targets if x)
    return links
