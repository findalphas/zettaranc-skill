"""把指定的公开 Markdown 转为本地阅读页，不扫描持仓与工作目录。"""
from html import escape, unescape
import re
from urllib.parse import quote

CSS = """
:target{background:#fff0be;scroll-margin-top:24px}.anchor{display:block}p{overflow-wrap:anywhere}
*{box-sizing:border-box} body{font:16px/1.85 'Microsoft YaHei',sans-serif;color:#173b41;background:#faf8f1;margin:auto;padding:26px 5% 80px;max-width:1220px}
a{color:#09695e;text-underline-offset:4px} nav,small{color:#4a666c;font-size:14px}nav{border-bottom:1px solid #bbcfc8;padding-bottom:15px}
nav b{float:right}h1,h2,h3{line-height:1.4;letter-spacing:-.02em}h1{font-size:clamp(26px,4vw,44px);margin:32px 0 18px}h2{margin:42px 0 16px;border-left:5px solid #d15236;padding-left:14px;font-size:24px}
blockquote{background:#e5efea;margin:10px 0;padding:15px 20px;border-left:3px solid #137c6b}
pre,code{font:15px/1.65 Consolas,monospace}code{background:#e4ede9;padding:3px}pre{background:#10393d;color:#fff;padding:20px;white-space:pre-wrap;overflow-wrap:anywhere}
div.scroll{overflow:auto}table{border-collapse:collapse;min-width:100%;font-size:14px}td,th{padding:8px 12px;text-align:left;border-bottom:1px solid #d8e1dd;min-width:75px}
th{background:#134c4d;color:white;white-space:nowrap}tr:nth-child(even){background:#edf2ed}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}.grid a{background:#fff;border-top:3px solid #22645c;padding:18px;color:#153f42;text-decoration:none;display:block}
.grid strong{display:block;font-size:19px}.grid a:hover{background:#e7f3ed}img{width:100%;max-height:270px;object-fit:cover;object-position:top;display:block}
"""

def page(title, body, home, version):
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>
<style>{CSS}</style></head><body><nav><a href="{home}">Z 哥研究助手　/　使用中心</a>
<b>V{version} · 离线</b></nav>{body}<p><a href="{home}">返回使用中心</a></p></body></html>"""


def render(text, source, urls):
    def link(match):
        label, url = match.groups()
        if url.startswith(("https://","http://")):
            href = url
        else:
            target, _, anchor = url.partition("#")
            path = (source.parent/target).resolve() if target else source
            href = urls.get(path)
            if not href:
                return escape(label)
            if anchor:
                href += "#" + quote(anchor)
        return f'<a href="{escape(href)}">{escape(label)}</a>'

    def inline(s):
        tokens = re.split(r'(!?\[[^\]]+\]\([^\)]+\)|`[^`]+`|\*\*.+?\*\*)', s)
        html = []
        for token in tokens:
            found = re.fullmatch(r'!?\[([^\]]+)\]\(([^\)]+)\)', token)
            if found:
                html.append(link(found))
            elif token.startswith("`") and token.endswith("`"):
                html.append("<code>"+escape(token[1:-1])+"</code>")
            elif token.startswith("**") and token.endswith("**"):
                html.append("<strong>"+escape(token[2:-2])+"</strong>")
            else:
                html.append(escape(token))
        return "".join(html)

    body, table, code = [], False, False
    for s in text.splitlines()+[""]:
        if table and not s.startswith("|"):
            body.append("</table></div>")
            table = False
        anchor = re.fullmatch(r'(?:### )?<a id="([A-Za-z0-9_-]+)"></a>\s*(.*)', s)
        if anchor and not code:
            key, paragraph = anchor.groups()
            if paragraph:
                tag = "h3" if s.startswith("### ") else "p"
                value = escape(unescape(re.sub(r'\\([\\*_\[\]~|#\x60])',r'\1',paragraph)))
                body.append(f'<{tag} id="{key}"><a href="#{key}">{key}</a>　{value}</{tag}>')
            else:
                body.append(f'<span class="anchor" id="{key}"></span>')
        elif s.startswith(("~~~", "```")):
            body.append("</pre>" if code else "<pre>")
            code = not code
        elif code:
            body.append(escape(s))
        elif s.startswith("|"):
            if re.fullmatch(r"[|: \-]+", s):
                continue
            tag = "td" if table else "th"
            if not table:
                body.append('<div class="scroll"><table>')
                table = True
            body.append("<tr>"+"".join(f"<{tag}>{inline(x.strip())}</{tag}>" for x in s.strip("|").split("|"))+"</tr>")
        elif re.match(r"^#{1,5} ", s):
            n = len(s.split(" ")[0])
            body.append(f"<h{n}>{inline(s[n+1:])}</h{n}>")
        elif s.startswith(">"):
            body.append("<blockquote>"+inline(s.lstrip("> "))+"</blockquote>")
        elif s.strip():
            body.append("<p>"+inline(re.sub("^- ", "• ", s))+"</p>")
    return "\n".join(body)


def build(root, local, version):
    # 只读取仓库自带的公开说明和报告，避免在导航页收集个人归档。
    dest = local / "pages"
    dest.mkdir(exist_ok=True)
    if dest.resolve() != dest:
        raise ValueError("阅读页不能指向其他目录")
    files = [root/"README.md",root/"ROADMAP.md",root/"zettaranc-research"/"SKILL.md"]
    for folder in ("docs","examples/reports","zettaranc-research/references","zettaranc-research/data/notes"):
        files.extend(sorted((root/folder).rglob("*.md")))
    files.extend([root/"zettaranc-research"/"data"/"terms.md",root/"LICENSE.md"])
    urls = {p: "p%d.html" % i for i,p in enumerate(files)}
    for folder, types in (("docs/assets", {".png"}), ("zettaranc-research/data", {".csv", ".json"})):
        for item in (root/folder).rglob("*"):
            if item.suffix in types and item.is_file() and item.resolve() == item:
                urls[item] = "../../../" + quote(item.relative_to(root).as_posix())
    for p in files:
        text = p.read_text("utf8")
        html = render(text, p, urls)
        output = dest / urls[p]
        if output.is_symlink():
            raise ValueError("生成页不能指向符号链接")
        output.write_text(page(text.splitlines()[0].strip("# "), html, "../index.html", version), "utf8")

    def cards(rows):
        return '<div class="grid">' + "".join(
            f'<a href="pages/{urls[root/f]}"><strong>{title}</strong><small>{subtitle}　→</small></a>'
            for title, subtitle, f in rows) + '</div>'

    graph = "../../docs/assets/" + quote("Z哥核心投资逻辑知识图谱.png")
    content = f"""<h1>从第一份复盘开始</h1>
    <p>首次使用可先读模拟报告，了解信号怎样推进、又为何失效。此页面离线可读，未连接任何交易账户。</p>
    <a href="{graph}"><img src="../../docs/assets/map-preview.png" alt="阅读完整知识图谱"></a>
    <a href="{graph}">打开高清知识图谱，点击图片放大</a>
    <h2>先学会这三件事</h2>"""
    content += cards([("01　安装与检查","首次使用、升级与排错","docs/getting-started.md"),
                      ("02　用中文提问","把示例复制到 Codex","docs/daily-use.md"),
                      ("03　生成新报告","单股、股票池、持仓、周月报","docs/report-recipes.md")])
    content += """<h2>第一条指令</h2><blockquote>使用 $zettaranc-research，离线复盘模拟数据。
    对比 6 月 10 日和 11 日的 SIM.US，解释原防线何时失效，给我报告位置。不要联网或下单。</blockquote>
    <h2>查纪要与研究依据</h2>"""
    content += cards([("查阅指南","按日期与段号核对原意","docs/knowledge-library.md"),
                      ("直播日历","60 份整理稿与 86 份摘要","zettaranc-research/references/calendar.md"),
                      ("名词大全","290 组称呼与代码","zettaranc-research/references/glossary.md"),
                      ("核心逻辑","配置仓与动态仓","zettaranc-research/references/core.md"),
                      ("观点演变","13 个主题与 54 条判断","zettaranc-research/references/evolution.md"),
                      ("来源目录","查原始资料与时间","zettaranc-research/references/archive.md")])
    content += "<h2>检查新资料</h2><p>双击根目录的 CheckKnowledge.cmd 可联网检查一次。采纳前请核对原文和日期。</p>"
    content += cards([("更新知识","从检查来源到审核与撤回","docs/knowledge-updates.md"),
                      ("规则分歧示例","对比 B2 的两种成交量要求","docs/knowledge-example.md")])
    content += "<h2>从报告读懂方法</h2>"
    content += cards([("报告总览","按类型查找完整样例","examples/reports/README.md"),
                      ("五日跟踪","一次判断如何被验证","examples/reports/demo/week.md"),
                      ("底仓与动态仓","用模拟账目核对费用与盈亏","examples/reports/portfolio.md"),
                      ("跨市场复盘","13 只证券历史截面","examples/reports/replay.md"),
                      ("战法研究","如何解释证据不足","examples/reports/study.md"),
                      ("定时复盘","了解计划和启用条件","zettaranc-research/references/schedule.md")])
    content += f'<p>本次离线演示的七份原始输出在 <a href="demo-{version}/">演示目录</a>。上方卡片展示整理后的公开版。</p>'
    output = local/"index.html"
    if output.is_symlink():
        raise ValueError("导航页不能指向符号链接")
    output.write_text(page("Z 哥研究助手", content, "index.html", version), "utf8")
