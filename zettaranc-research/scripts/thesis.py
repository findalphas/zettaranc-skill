"""按资料日复核决策、战法和提及历史。仅读取随版本发布的资料。"""
import argparse
from datetime import date
from functools import lru_cache
import json
import re

from lookup import load, norm
from views import archive, dataset, locate, paragraphs


def _cutoff(value, strict):
    if not isinstance(strict, bool):
        raise ValueError("strict 只能为布尔值")
    if value is None:
        if strict:
            raise ValueError("严格核对需要明确截至日期")
        return None
    if type(value) is date:
        return value.isoformat().replace("-", "")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("日期用 YYYYMMDD 或 YYYY-MM-DD")
    d = value.replace("-", "")
    date(int(d[:4]), int(d[4:6]), int(d[6:]))
    return d


def _visible(cut, day, local, end, strict):
    if strict and local:
        return False
    return end is None or bool(cut and cut <= end and (not day or day <= end))


@lru_cache(maxsize=1)
def _index():
    # 循环按日期页进行。只索引 L/W 段，避免附录中的转载重复计数。
    pages = []
    for day, session in archive()[0].items():
        cut = None if "待核" in session["status"] else session["cut"]
        rows = tuple((day + ":" + k, norm(v)) for k, v in paragraphs(day).items())
        pages.append((cut, day, session["local"], rows))
    return tuple(sorted(pages, key=lambda x: (x[0] or "", x[1])))


@lru_cache(maxsize=1)
def _catalog():
    body = load("thesis.json")
    nodes = load("graph.json")
    rules = {r["id"]: r for r in load("rule-registry.json")["rules"]}
    if set(rules) != {r["id"] for r in body["registered"]}:
        raise ValueError("战法对照表与规则目录不一致")
    tactics = []
    for item in body["registered"]:
        rule = rules[item["id"]]
        parent = rules.get(rule.get("parent"))
        chain = [parent, rule] if parent else [rule]
        refs = list(dict.fromkeys(ref for r in chain for ref in r["refs"]))
        tactics.append(dict(item, node=rule["scope"][2:], profile=rule["profile"],
                            layer="实验规则" if parent else "量化代理",
                            parent=rule.get("parent"), condition=rule["condition"],
                            failure=rule["failure"], reason=rule["reason"], refs=refs))
    for item in body["additional"]:
        t = dict(item, profile=None, parent=None, layer="体系归纳", reason="对读材料，未新增自动信号")
        if item["id"] == "B2-BREAK":
            t.update(parent="B2-01", layer="量化代理", reason="B2 的子型")
            t["refs"] = list(dict.fromkeys(item["refs"] + rules["B2-01"]["refs"]))
        elif item["mode"] == "位置":
            t.update(layer="量化代理", reason="仅标示位置，不能生成序列信号")
        tactics.append(t)
    for item in body["decisions"] + tactics:
        if item["node"] not in nodes:
            raise ValueError("未找到概念节点 " + item["node"])
    # 指定空增量，不将本机研究日志、笔记、未审核更正混入公开版复核。
    return body["decisions"], tactics, dataset(extra=[]), load("originals.json")


def _source(ref, end, strict, term=""):
    loc = locate(ref)
    if not _visible(loc["cut"], loc["day"], loc["kind"] == "来稿日期", end, strict):
        return None
    if loc["day"]:
        kind = "纪要转述" if loc["kind"] == "来稿日期" else "编辑摘要"
        if loc["cut"] is None:
            kind += "（日期待核）"
        link = loc["link"]
    else:
        original = _catalog()[3][ref]
        kind = "整理材料标题"
        link = "data/" + original["path"] + "#src-" + ref
    text = loc["excerpt"]
    # 展示短上下文，保留回原段的坐标。允许检索词含全角字符和空格。
    start = 0
    if term and len(text) > 120:
        at = norm(text).find(term)
        if at >= 0:
            start = max(0, at - 34)
            while start and len(norm(text[:start])) > at:
                start -= 1
            while start < len(text) and len(norm(text[:start])) < at - 34:
                start += 1
    excerpt = ("…" if start else "") + text[start:start+120] + ("…" if len(text) > start+120 else "")
    return dict(ref=ref, day=loc["day"], cut=loc["cut"], kind=kind, link=link, excerpt=excerpt)


def _matches(term, *values):
    return not term or any(term in norm(v) for v in values if v)


def _tactics(term, end, strict):
    out = []
    for t in _catalog()[1]:
        if term in ("b1", "sb1", "超级b1", "b2", "b3", "s1") and term not in norm(t["name"]):
            continue
        if not _matches(term, t["name"], t["node"], t["mode"], t["id"], t["profile"],
                        t["condition"], t["failure"], t["scope"], *t["refs"]):
            continue
        evidence = [_source(ref, end, strict) for ref in t["refs"]]
        # 引用含父项。源材料未齐时不能把整条现行规则倒贴到资料日。
        if all(evidence):
            out.append(dict(t, refs=t["refs"][:], evidence=evidence, cut=max(r["cut"] for r in evidence)))
    return out


def _decisions(term, end, strict):
    result = []
    for item in _catalog()[0]:
        src = _source(item["ref"], end, strict)
        if src and _matches(term, *item.values(), src["excerpt"]):
            result.append({**item, **src, "layer": "体系归纳"})
    return sorted(result, key=lambda r: (r["cut"] or "", r["day"]))


def _changes(term, end, strict):
    out = []
    for group in _catalog()[2].values():
        current = []
        for row in group["events"]:
            src = _source(row["ref"], end, strict)
            if not src:
                continue
            current.append(dict(src, topic=group["title"], id=row["id"], prior=row["prior"],
                                claim=row["claim"], trigger=row["condition"], relation=row["relation"],
                                counter=row["counter"], layer="体系归纳"))
        if term and not any(_matches(term, e["topic"], e["ref"], e["claim"], e["trigger"],
                                     e["counter"], e["excerpt"]) for e in current):
            continue
        available = {t["id"] for t in current}
        for e in current:
            if e["prior"] and e["prior"] not in available:
                e.update(prior=None, gap=True)
            out.append(e)
    return sorted(out, key=lambda row: row["cut"] or "")


def _history(term, end, strict, limit):
    history = []
    dates = set()
    cuts = set()
    notes = blocks = 0
    marks = {v["ref"]: v["relation"] for v in _catalog()[0]
             if v.get("subject") and term == norm(v["subject"])}
    for cut, day, local, rows in _index():
        if not _visible(cut, day, local, end, strict):
            continue
        notes += 1
        blocks += len(rows)
        if cut:
            cuts.add(cut)
        if not term:
            continue
        for ref, text in rows:
            if term in text:
                history.append((cut, ref))
                dates.add(day)
    last = max((c for c, _ in history if c), default=None)
    after = sum(c > last for c in cuts) if last else None
    mentions = []
    for cut, ref in history[-limit:]:
        item = _source(ref, end, strict, term)
        item["status"] = marks.get(ref, "字面提及")
        mentions.append(item)
    coverage = dict(notes=notes, paragraphs=blocks, dates=len(dates), mentions=len(history),
                    undated=sum(c is None for c, _ in history), last=last, after=after)
    return coverage, mentions


def research(term="", as_of=None, strict=False, limit=12):
    """返回可序列化的研究材料。limit 只裁剪所展示的命中段，不改变总体统计。"""
    end = _cutoff(as_of, strict)
    if not isinstance(term, str) or len(term) > 80 or any(not (c.isprintable() or c == "　") for c in term):
        raise ValueError("检索词应为不超过 80 字的单行文字")
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("展示条数须在 1 至 10000 之间")
    text = norm(term)
    coverage, mentions = _history(text, end, strict, limit)
    decisions = _decisions(text, end, strict)
    tactics = _tactics(text, end, strict)
    changes = _changes(text, end, strict)
    n = coverage["mentions"]
    last = coverage["last"]
    summary = f"纳入 {coverage['notes']} 个日期页。"
    if text:
        summary += f"正文命中 {coverage['dates']} 页 {n} 段。"
        if last:
            summary += f"最近可定日提及为 {last}。"
            if coverage["after"]:
                summary += f"此后已纳入的 {coverage['after']} 个资料日未再见同一字样。"
        if coverage["undated"]:
            summary += "另有日期待核的命中，已计入段数，未参与先后排序。"
        if not n:
            summary += "没有字面命中，不能据此判为未研究或放弃。"
    summary += f"检得 {len(decisions)} 条决策分析、{len(tactics)} 项战法与 {len(changes)} 个关联观点。"
    warnings = [
        "只查本版公开资料。L 为纪要转述，W 段为编辑摘要，独立材料编号只显示标题。均未核为讲者逐字原话。",
        "按资料日回看，不证明盘中可得或本机已采集。决策、反证、概念对应和参数为后续整理，禁止用作历史交易输入。",
        "只按正文同一字样计数，未合并昵称。暂不看、淘汰转述、未再提及与真实交易分开，持仓去向未知。",
        "战法须全部引用可见才展示。规则在各自序列内判定，形态出现不能证明环境适配或仓位可执行。"
    ]
    if not strict:
        warnings.append("此口径允许仅有文件日期的微博整理稿。严格模式排除此类资料和未核日期。")
    return dict(term=term, as_of=end, strict=strict, coverage=coverage, summary=summary,
                decisions=decisions, tactics=tactics, changes=changes, mentions=mentions, warnings=warnings)


def _escape(value):
    return re.sub(r"([\\*_\[\]<>#|"+chr(96)+r"])", r"\\\1", value)


def _link(row):
    return f"[{row['ref']}]({row['link']})（{row['kind']}，{row['cut'] or '日期待核'}）"


def render(report):
    """Markdown 中的本地链接以 Skill 根目录为基准。"""
    query = _escape(report["term"]) or "完整体系"
    when = report["as_of"] or "全库"
    mode = "严格资料日" if report["strict"] else "允许文件日期"
    out = [f"# 决策与战法复核 · {query}", f"{when} · {mode}", report["summary"]]
    out.extend("> " + s for s in report["warnings"])
    if report["decisions"]:
        out.append("## 决策依据与反证")
        for d in report["decisions"]:
            out.extend([f"**{d['topic']}**　{d['claim']}。{_link(d)}",
                        f"核查　{d['trigger']}。反证与限制　{d['counter']}。"])
    if report["tactics"]:
        out.append("## 战法定义与失效")
        for t in report["tactics"]:
            parent = f" · 继承 {t['parent']}" if t["parent"] else ""
            out.extend([f"**{t['name']}**　{t['id']} · {t['layer']} · {t['mode']}{parent}",
                        t["condition"].rstrip("。") + "。" + t["scope"] + "。",
                        "不通过或失效　" + t["failure"].rstrip("。") + "。",
                        "　".join(_link(src) for src in t["evidence"])])
    if report["changes"]:
        out.append("## 观点对读")
        for e in report["changes"]:
            prior = " ← " + e["prior"] if e["prior"] else "（前项未纳入）" if e.get("gap") else ""
            out.append(f"**{e['topic']}**　{e['id']}{prior} · {e['relation']}　{_link(e)}\n\n"
                       f"{e['claim']}。核查　{e['trigger']}。反证　{e['counter']}。")
    if report["mentions"]:
        out.append(f"## 正文字面命中 · 展示 {len(report['mentions'])} 段")
        for e in report["mentions"]:
            out.append(f"{_link(e)}　{e['status']}\n\n> {_escape(e['excerpt'])}")
    return "\n\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("term", nargs="?", default="", help="例如 曼城、铜、B2 或完整段号")
    p.add_argument("--as-of", help="截至资料日 YYYY-MM-DD 或 YYYYMMDD")
    p.add_argument("--strict", action="store_true", help="排除只有文件日期或日期未核的纪要")
    p.add_argument("--limit", type=int, default=12, help="显示最近命中段数，不影响总计")
    p.add_argument("--json", action="store_true", help="输出结构化结果")
    args = p.parse_args()
    try:
        result = research(args.term, args.as_of, args.strict, args.limit)
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render(result), end="\n" if args.json else "")


if __name__ == "__main__":
    main()
