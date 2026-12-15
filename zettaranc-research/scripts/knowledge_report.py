"""把扫描结果、待核来源、基线与历史验证分开呈现。"""
from datetime import datetime, timedelta
from html import escape as html

from lookup import norm
from note_ledger import escape
import rule_review
import views
from note_history import eligible, sessions
from note_ledger import visible


def safe(value):
    return escape(str(value)).replace("|", "｜").replace("\n", " ")


def reference(value, prefix):
    link = value["link"]
    url = link if link.startswith(("https://", "http://")) else prefix + link
    return f"[{value['ref']}]({url})"


def label(rule):
    return f"{rule['field']} {rule['op']} {rule['value']:g}{rule['unit']}"


def render(result, prefix="../../../../../zettaranc-research/"):
    counts = result["counts"]
    lines = ["# 知识更新日志　"+result["day"], "",
             "演示数据，未联网，不能导入研究库。" if result["mode"] == "demo" else
             "本次有未完成的来源，请先查缺项。" if result["errors"] else "已完成本次配置范围内的检查。",
             "", f"收到 {counts['received']} 条去重后的资料，留下 {len(result['items'])} 条候选。"
             f"其中原地址修订 {counts['revised']} 条，规则差异 {counts['differences']} 条。"
             f"跳过未变 {counts.get('unchanged',0)} 条、不相关 {counts.get('irrelevant',0)} 条、"
             f"未来日期 {counts.get('future',0)} 条，合并重复正文 {counts.get('duplicates',0)} 条。",
             "", "候选只供核对。A 表示原链接与资料日匹配，B 表示有时间、出处和摘要，C 表示线索仍不完整。"
             "该等级只反映可追溯程度。多处转载不能证明有独立来源，提及一项条件也不能证明讲者修订了规则。"]
    if result["coverage"]:
        lines += ["", "## 来源覆盖", "", "|来源|读取|去重后新增地址|异常|达到上限|", "|---|---|---|---|---|"]
        for item in result["coverage"]:
            lines.append(f"|{safe(item['name'])}|{item['processed']}|{item['unique']}|"
                         f"{item['skipped']}|{'是' if item['capped'] else '否'}|")
    if result["errors"]:
        lines += ["", "## 缺项", ""] + ["- " + safe(e) for e in result["errors"]]
    upstream = result.get("upstream")
    if upstream:
        lines += ["", "## 两个知识库的变化", "",
                  f"GitHub　{upstream['github_after'] or '未取得'}　·　网站目录 {upstream['site_pages']} 页，"
                  f"本次核对正文 {upstream['checked_bodies']} 页。目录不再列出时保留旧证据。"]
        for origin, changes in upstream["changes"].items():
            lines.append(f"- {origin}　{len(changes)} 项变化")
            for change in changes:
                lines.append(f"- {change['status']}　{safe(change['key'])}　关联 " +
                             ("、".join(change["review"]) or "待核"))
    lines += ["", "## 需要核对的规则", ""]
    notes = [(i, r) for i in result["items"] for r in i["rules"]]
    if not notes:
        lines.append("本次未提取到可比较的数值条件。尚未覆盖的表述需查看原页。")
    for row, rule in notes:
        lines += [f"- {row['id']}　{label(rule)}　{rule['verdict']}，现行口径为 {rule['current']}。"
                  f"核对片段　{safe(rule['text'])}"]
    if result["conflicts"]:
        lines += ["", "同批存在不同表述，请先检查比较对象、前态和日期。"]
        for k, members in result["conflicts"].items():
            lines.append(f"- {k}　" + "、".join(members))
    if result["validation"]:
        lines += ["", rule_review.render(result["validation"]).rstrip()]
    lines += ["", "## 资料与反证", ""]
    for row in result["items"]:
        lines += [f"### {safe(row['title'])}", "",
                  f"{row['id']}　·　{row['status']}　·　[{safe(row['origin'])}]({row['url']})　·　"
                  f"{row['published'] or '资料日未知'}　·　{row['grade']}　{row['reason']}", ""]
        if row["summary"]:
            lines += ["> " + safe(row["summary"][:220]), ""]
        if row["before"] or row["echo"]:
            lines.append("前版或同文候选　"+(row["before"] or row["echo"]))
        if row["mirrors"]:
            lines.append("相同正文　"+"　".join(f"[另见 {n}]({u})" for n,u in enumerate(row["mirrors"],1)))
        if row["topics"] or row["concepts"]:
            lines.append("建议复核　"+"、".join(row["topics"]+row["concepts"]))
        for event in row["references"]:
            lines.append(f"- {reference(event,prefix)}　{event['id']}　{safe(event['claim'])}。反证　{safe(event['counter'])}")
        lines.append("")
    lines += ["## 下一步", "",
              "打开来源核对上下文和反例，确认讨论日与资料日，再决定是否采用。"
              "原有纪要与交易参数均未改变。"]
    return "\n".join(lines).strip()+"\n"


def browser_report(result):
    """本机只读页，不加载远程图片或第三方脚本。链接只指向已校验的来源。"""
    stats = result["counts"]
    out = ['''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="referrer" content="no-referrer"><title>Z 哥研究助手 · 知识更新</title><style>
*{box-sizing:border-box}body{background:#f7f6ef;color:#133e41;margin:0 auto;padding:36px 5% 84px;
max-width:1120px;font:16px/1.75 'Microsoft YaHei',sans-serif;overflow-wrap:anywhere}
h1{font-size:clamp(30px,5vw,46px);margin:0}h2{margin-top:38px;border-left:4px solid #cc5438;padding-left:14px}
nav{border-bottom:1px solid #afc8c3;padding-bottom:12px;margin-bottom:24px}
a{color:#04685c;text-underline-offset:4px}nav a{margin-right:20px}
.strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(142px,1fr));gap:2px;background:#315659}
.strip div{color:#fff;background:#113b3e;padding:16px 22px}.strip b{display:block;font:32px Georgia,serif}
details{background:#fff;margin:9px 0;padding:12px 18px;border-left:3px solid #378074}
summary{cursor:pointer;font-weight:bold}small,code{color:#546b6e}code{font-size:13px}
strong{color:#a33a22}.warn{background:#feeddc;padding:14px}.note{background:#e5eeeb;padding:14px}
</style></head><body><nav><a href="report.md">完整日志</a><a href="review.json">审核模板</a>
<a href="links.json">来源关系</a><a href="result.json">核查明细</a></nav>''']
    out.append(f'<small>Z 哥研究助手　/　V{result["version"]}　·　{result["day"]}</small>')
    out.append("<h1>知识更新复核</h1>")
    if result["mode"] == "demo":
        out.append('<p class="warn">离线演示。候选来自虚构资料，历史复核使用项目教学行情。</p>')
    for issue in result["errors"]:
        out.append('<p class="warn">未完成　'+html(issue)+'</p>')
    out.append('<p>先查原文和发布时间，再决定是否采纳。本次检查没有改动研究规则。</p><div class="strip">')
    for title, value in (("资料地址", stats["received"]), ("待核候选", len(result["items"])),
                         ("原址修订", stats["revised"]), ("规则差异", stats["differences"])):
        out.append(f'<div><b>{value}</b>{title}</div>')
    out.append('</div>')
    if result["coverage"] or result["upstream"]:
        out.append("<h2>来源覆盖</h2>")
        if result["upstream"]:
            u = result["upstream"]
            out.append(f"<p>网站目录 {u['site_pages']} 页，核对正文 {u['checked_bodies']} 页。"
                       f"两个上游合计 {sum(map(len,u['changes'].values()))} 项变化。</p>")
        for source in result["coverage"]:
            cap = "，已达单源上限" if source["capped"] else ""
            out.append(f"<div>{html(source['name'])}　读取 {source['processed']} 条，"
                       f"新增地址 {source['unique']} 个{cap}</div>")
    if result["validation"]:
        out.append("<h2>B2 量能历史复核</h2>")
        for item in result["validation"]["comparisons"]:
            out.append(f'<p class="note">量增至少 {item["threshold"]}%　·　{item["n"]} 个可比窗口，'
                       f'{item["changed"]} 个分歧。<strong>{html(item["label"])}</strong>　'
                       f'{html(item["reason"])}。教学样本不代表未来收益。</p>')
    out.append("<h2>逐条核对</h2><p>优先列出规则差异。A 为来源与日期匹配，B 为有日期的摘要，"
               "C 需补证。等级只反映可追溯程度。</p>")
    for row in sorted(result["items"],key=lambda r:not any(not x["baseline"] for x in r["rules"])):
        out.append(f'<details><summary>{row["grade"]}　{html(row["title"])}</summary>')
        out.append(f'<p><a href="{html(row["url"])}">{html(row["origin"])}</a>　'
                   f'{row["published"] or "资料日待核"}　·　{row["status"]}　·　{row["reason"]}</p>')
        out.append("<p>"+html(row["summary"][:240])+"</p>")
        for rule in row["rules"]:
            out.append(f'<p class="warn">{html(label(rule))}　{rule["verdict"]}　·　现行 {html(rule["current"])}</p>')
        for r in row["references"]:
            out.append(f'<p>{html(r["ref"])}　{html(r["claim"])}。反证　{html(r["counter"])}</p>')
        out.append('<code>'+row["id"]+'</code></details>')
    if not result["items"]:
        out.append("<p>本次没有新候选。已归档的待核资料仍可继续处理。</p>")
    return "".join(out)+"</body></html>"


def _matches(term, start, end, extra, strict):
    """查已整理观点之外的正文命中。按资料日分期，保持原始段号。"""
    key = norm(term)
    hits = {"recent": [], "prior": []}
    def add(row):
        hits["recent" if row["cut"] >= start else "prior"].append(row)
    for day in sessions():
        if eligible(day, end, strict):
            for anchor, body in views.paragraphs(day).items():
                if key in norm(body):
                    ref = day + ":" + anchor
                    add(dict(views.locate(ref),ref=ref))
    for row in extra:
        if visible(row,end):
            for anchor, body in row["paragraphs"].items():
                if key in norm(body):
                    path = row["path"]
                    add(dict(ref=row["key"]+":"+anchor,day=row["date"],cut=row["published"],
                             sources=[row["source"]],kind="增量",excerpt=body,
                             link=f"../local/updates/{path.parent.name}/{path.name}#{anchor}"))
    for matches in hits.values():
        matches.sort(key=lambda row:(row["cut"],row["day"]),reverse=True)
    return hits


def trace(term, end, days, rows, extra, strict=True):
    """用可见证据回答跨期问题。抓取时间和来源日期共同限制未核候选。"""
    if not norm(term) or not 1 <= days <= 3650:
        raise ValueError("请提供关键词及 1 至 3650 天的窗口")
    start = (datetime.strptime(end,"%Y%m%d") - timedelta(days=days-1)).strftime("%Y%m%d")
    groups = views.select(term=term, end=end, strict=strict, extra=extra)
    result = []
    for k, group in groups.items():
        before = [e for e in group["events"] if e["cut"] < start]
        selected = [e for e in group["events"] if start <= e["cut"] <= end]
        result.append(dict(topic=k, title=group["title"], prior=before[-2:], recent=selected))
    pending = []
    for item in rows:
        if (item["published"] and start <= item["published"] <= end and
                norm(term) in norm(" ".join([item["title"], item["summary"], *item["topics"]]))):
            pending.append(item)
    return dict(term=term, start=start, end=end, strict=strict, groups=result, pending=pending,
                matches=_matches(term,start,end,extra,strict))


def render_trace(report):
    events = [e for g in report["groups"] for e in g["recent"]]
    changes = [e for e in events if e["relation"] in ("分歧","修正","反例","失效")]
    lines = ["# 观点复核　"+safe(report["term"]), "",
             f"{report['start']} 至 {report['end']}，"+report.get("adoption_note","按资料日查询当前有效版本。")+
             f"窗口内 {len(events)} 条已整理记录，{len(changes)} 条分歧、修正、反例或失效。"
             "项目归纳或资料分歧不能证明讲者亲自修订。", ""]
    if not events:
        lines += ["窗口内未找到已整理的观点，不能推断原观点保持不变。", ""]
    for group in report["groups"]:
        lines += ["## "+safe(group["title"]), ""]
        for section, values in (("此前",group["prior"]),("窗口内",group["recent"])):
            for e in values:
                lines.append(f"- {section}　{e['cut']}　{e['relation']}　{e['id']}　{reference(e,'')}"
                             f"　{safe(e['claim'])}。条件　{safe(e['condition'])}。反证　{safe(e['counter'])}")
    lines += ["", "## 纪要与增量正文", "",
              "命中原词只说明提及。请打开原段核对适用条件，不能将摘要视为讲者原话。"]
    if not report["strict"]:
        lines.append("已纳入按来稿日期估算的纪要，无法据此证明当日已公开。")
    for key, section in (("recent","窗口内"),("prior","此前")):
        items = report["matches"][key]
        lines += ["", f"{section}共 {len(items)} 段，列出最近 {min(len(items),5)} 段。", ""]
        for e in items[:5]:
            text = e["excerpt"]
            if len(text) > 180:
                # 用规范化字符定位，展示原文，保留大小写、空格和标点。
                index = norm(text).index(norm(report["term"]))
                offsets = [i for i, char in enumerate(text) for _ in norm(char)]
                pos = max(0, offsets[min(index,len(offsets)-1)] - 55) if offsets else 0
                text = ("…" if pos else "") + text[pos:pos+172] + ("…" if pos+172 < len(text) else "")
            lines.append(f"- {e['cut']}　{e['kind']}　{reference(e,'')}　{safe(text)}")
    lines += ["", "## 待核线索，单独列示", ""]
    for row in report["pending"]:
        lines.append(f"- {row['published']}　{row['grade']}　[{safe(row['title'])}]({row['url']})　{row['id']}")
    if not report["pending"]:
        lines.append("在当时已发现且有明确日期的待核资料中未找到匹配。")
    if report.get("validation"):
        lines += ["",rule_review.render(report["validation"])]
    return "\n".join(lines)+"\n"
