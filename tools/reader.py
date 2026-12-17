"""把指定的公开 Markdown 转为本地阅读页，不扫描持仓与工作目录。"""
from hashlib import sha256
from html import escape, unescape
from os.path import normpath
from pathlib import Path
import re
import sys
from urllib.parse import quote, unquote

CSS = """
:target{background:#fff0be;scroll-margin-top:24px}.anchor{display:block}p{overflow-wrap:anywhere}
.jump{display:inline-block;margin:0 6px;padding:1px 6px;background:#e4f0eb;color:#19554e;border-radius:4px;font:13px/1.6 'Microsoft YaHei',sans-serif;text-decoration:none;white-space:nowrap}.jump:hover{text-decoration:underline}
*{box-sizing:border-box} body{font:16px/1.85 'Microsoft YaHei',sans-serif;color:#173b41;background:#faf8f1;margin:auto;padding:26px 5% 80px;max-width:1220px}
a{color:#09695e;text-underline-offset:4px} nav,small{color:#4a666c;font-size:14px}nav{border-bottom:1px solid #bbcfc8;padding-bottom:15px}
nav b{float:right}h1,h2,h3{line-height:1.4;letter-spacing:-.02em}h1{font-size:clamp(26px,4vw,44px);margin:32px 0 18px}h2{margin:42px 0 16px;border-left:5px solid #d15236;padding-left:14px;font-size:24px}
blockquote{background:#e5efea;margin:10px 0;padding:15px 20px;border-left:3px solid #137c6b}
pre,code{font:15px/1.65 Consolas,monospace}code{background:#e4ede9;padding:3px}pre{background:#10393d;color:#fff;padding:20px;white-space:pre-wrap;overflow-wrap:anywhere}
div.scroll{overflow:auto}table{border-collapse:collapse;min-width:100%;font-size:14px}td,th{padding:8px 12px;text-align:left;border-bottom:1px solid #d8e1dd;min-width:75px}
th{background:#134c4d;color:white;white-space:nowrap}tr:nth-child(even){background:#edf2ed}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}.grid a{background:#fff;border-top:3px solid #22645c;padding:18px;color:#153f42;text-decoration:none;display:block}
.grid strong{display:block;font-size:19px}.grid a:hover{background:#e7f3ed}img{width:100%;max-height:270px;object-fit:cover;object-position:top;display:block}
img.preview{max-height:none;max-width:100%;width:auto;margin:1em auto;cursor:zoom-in}
.original{white-space:pre-wrap;margin:.5em 0;line-height:1.9}
"""

def page(title, body, home, version):
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title>
<style>{CSS}</style></head><body><nav><a href="{home}">Z 哥研究助手　/　使用中心</a>
<b>V{version} · 离线</b></nav>{body}<p><a href="{home}">返回使用中心</a></p></body></html>"""


def shortcuts(nodes):
    """只对资料编号或可验证的原行生成反向入口，不按相似标题猜测。"""
    terms = {("、".join(n["aliases"]),n["detail"]):key for key,n in nodes.items() if n["kind"]=="term"}
    concepts = {(n["git"] or n["site"]):key for key,n in nodes.items() if n["kind"]=="concept"}
    def badge(key):
        if key not in nodes:
            return ""
        return f'<a class="jump" href="../atlas.html#{quote(key)}" aria-label="从 {escape(key)} 查图谱">图谱</a>'
    def find(file, line):
        if file.name=="terms.md" and line.startswith("# "):
            return badge("I:terms")
        if file.name=="concepts.md" and re.match(r"^## \d\d-",line):
            return badge("I:c"+line[3:5])
        if file.name=="integration.md" and line=="## 18 个新增概念":
            return badge("I:c09")
        group = re.fullmatch(r'<a id="(group\d+|n\d\d)"></a>',line)
        if file.name in ("glossary.md","archive.md") and group:
            return badge("I:"+group[1])
        if file.parent.name=="notes" or file.name=="terms.md":
            anchor = re.match(r'(?:### )?<a id="([LW]\d+)">',line)
            if anchor:
                return badge("词"+anchor[1][1:] if file.name=="terms.md" else file.stem+":"+anchor[1])
            if line.startswith("# "):
                return badge(file.stem)
        elif file.name=="glossary.md" and line.startswith("|"):
            parts = [c.strip() for c in line.split("|")]
            return badge(terms.get(tuple(parts[1:3])))
        elif file.name=="archive.md":
            match = re.search(r'\[(W\d{3}|[SB]\d{2})　',line)
            if match:
                return badge(match[1])
        elif file.name=="evolution.md":
            if line.startswith("## "):
                return badge("V:"+line.split("·")[-1].strip())
            if line.startswith("**"):
                return badge(line[2:].split("　")[0])
        elif file.name in {"concepts.md","integration.md"} and line.startswith("|"):
            for url in re.findall(r"\]\((https://[^)]+)\)",line):
                if unquote(url) in concepts:
                    return badge(concepts[unquote(url)])
        return ""
    return find


def render(text, source, urls, jump=None, sources=None):
    def link(match):
        label, url = match.groups()
        if url.startswith(("https://","http://")):
            href = url
        else:
            target, _, anchor = url.partition("#")
            # 只按公开清单查找目标，未知地址不访问文件系统或网络共享。
            path = Path(normpath(source.parent / unquote(target))) if target else source
            href = urls.get(path)
            if not href:
                return escape(label)
            if path.suffix == ".py" and sources is not None:
                sources.add(path)
            if anchor:
                href += "#" + quote(anchor)
        if match[0].startswith("!") and href.startswith("../../../docs/assets/") and href.endswith(".png"):
            return (f'<a href="{escape(href)}"><img class="preview" loading="lazy" '
                    f'src="{escape(href)}" alt="{escape(label)}"></a>')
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
        badge = jump(source,s) if jump and not code else ""
        if table and not s.startswith("|"):
            body.append("</table></div>")
            table = False
        anchor = re.fullmatch(r'(?:### )?<a id="([A-Za-z0-9_-]+)"></a>\s*(.*)', s)
        if anchor and not code:
            key, paragraph = anchor.groups()
            if paragraph:
                tag = "h3" if s.startswith("### ") else "p"
                value = escape(unescape(re.sub(r'\\([\\*_\[\]~|#\x60])',r'\1',paragraph)))
                body.append(f'<{tag} id="{key}"><a href="#{key}">{key}</a>{badge}　{value}</{tag}>')
            else:
                body.append(f'<span class="anchor" id="{key}"></span>{badge}')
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
            cells = [inline(x.strip()) for x in s.strip("|").split("|")]
            cells[0] += badge
            body.append("<tr>"+"".join(f"<{tag}>{x}</{tag}>" for x in cells)+"</tr>")
        elif re.match(r"^#{1,5} ", s):
            n = len(s.split(" ")[0])
            body.append(f"<h{n}>{inline(s[n+1:])}{badge}</h{n}>")
        elif s.startswith("> 　"):
            # 原始资料只解开本项目的排版转义，绝不激活文章中嵌入的链接和 HTML。
            value = escape(unescape(re.sub(r'\\([\\*_\[\]~|#\x60])',r'\1',s[3:])))
            body.append(f'<p class="original">{value}</p>')
        elif s.startswith(">"):
            body.append("<blockquote>"+inline(s.lstrip("> "))+"</blockquote>")
        elif s.strip():
            body.append("<p>"+inline(re.sub("^- ", "• ", s))+badge+"</p>")
    return "\n".join(body)


def catalog(root, *, verify=False):
    """只列公开清单中的说明、脚本和附件。不要收集本机新增文件。"""
    skill = root/"zettaranc-research"
    pages, sources, urls = [], [], {}
    for line in (root/"SHA256SUMS").read_text("utf8").splitlines():
        expected, name = line.split("  ", 1)
        path = root/name
        if root not in path.parents or ".." in path.parts:
            raise ValueError("阅读页清单路径无效")
        if path.suffix == ".md" and (name in {"README.md","ROADMAP.md","LICENSE.md","AGENTS.md"}
                                     or name.startswith(("docs/","examples/","zettaranc-research/"))):
            pages.append(path)
        elif path.suffix == ".py" and name.startswith(("tools/","zettaranc-research/scripts/")):
            sources.append(path)
        elif (path.suffix in {".png",".csv",".json",".gz"}
              and name.startswith(("docs/","examples/","zettaranc-research/"))):
            urls[path] = "../../../" + quote(name)
        else:
            continue
        if path.resolve() != path or not path.is_file():
            raise ValueError("阅读页清单文件缺失或重定向：" + name)
        if verify and sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("阅读页源文件与公开清单不符：" + name)
    # 沿用既有页号顺序。新增的维护指南与源码页排在旧页面之后。
    groups = [root/"README.md", root/"ROADMAP.md", skill/"SKILL.md",
              root/"docs", root/"examples", skill/"references", skill/"data/notes",
              skill/"data/terms.md", root/"LICENSE.md", skill/"data/originals"]

    def order(path):
        return next((i for i, folder in enumerate(groups)
                     if folder == path or folder in path.parents), len(groups)), path

    # 后增指南排在现有文档和源码后，避免已保存的离线书签指向另一篇文章。
    additions = [root/"docs/upgrading.md"]
    ordered = sorted((p for p in pages if p not in additions), key=order) + sorted(sources)
    ordered.extend(p for p in additions if p in pages)
    for i, path in enumerate(ordered):
        if path == skill/"references/originals.md":
            urls[path] = "originals.html"
        elif path.parent in (skill/"data/notes", skill/"data/originals"):
            urls[path] = path.stem + ".html"
        else:
            urls[path] = f"p{i}.html"
    return urls


def build(root, local, version):
    dest = local / "pages"
    dest.mkdir(exist_ok=True)
    if dest.resolve() != dest:
        raise ValueError("阅读页不能指向其他目录")
    skill = root/"zettaranc-research"
    urls = catalog(root)
    if str(skill/"scripts") not in sys.path:
        sys.path.insert(0,str(skill/"scripts"))
    from atlas_graph import compile_graph
    from atlas_page import render as atlas, write_file
    public = compile_graph()
    jump = shortcuts(public["nodes"])
    generated = ["index.html", "atlas.html"]

    def write(p, title, body):
        output = dest / urls[p]
        if output.is_symlink():
            raise ValueError("生成页不能指向符号链接")
        output.write_text(page(title, body, "../index.html", version), "utf8")
        generated.append("pages/" + urls[p])

    sources = set()
    for p in urls:
        if p.suffix == ".md":
            text = p.read_text("utf8")
            write(p, text.splitlines()[0].strip("# "), render(text, p, urls, jump, sources))
    # 源码只展示有文档引用的公开文件，不导入，也不让浏览器执行。
    for p in sorted(sources):
        title = p.relative_to(root).as_posix()
        write(p, title, f"<h1>{escape(title)}</h1><pre>{escape(p.read_text('utf8'))}</pre>")

    def cards(rows):
        return '<div class="grid">' + "".join(
            f'<a href="pages/{urls[root/f]}"><strong>{title}</strong><small>{subtitle}　→</small></a>'
            for title, subtitle, f in rows) + '</div>'

    routes = {p.relative_to(skill).as_posix():"pages/"+u for p,u in urls.items()
              if p.is_relative_to(skill) and p.suffix==".md"}
    write_file(local/"atlas.html",atlas(public,routes))
    graph = "../../docs/assets/" + quote("Z哥核心投资逻辑知识图谱.png")
    content = f"""<h1>从第一份复盘开始</h1>
    <p>首次使用可先读模拟报告，了解信号怎样推进、又为何失效。此页面离线可读，未连接任何交易账户。</p>
    <div class="grid"><a href="atlas.html"><strong>打开交互知识图谱</strong><small>搜索名词、查阅反证、追溯原段　→</small></a>
    <a href="pages/{urls[root/'docs/atlas.md']}"><strong>图谱使用指南</strong><small>跟着 B2、队长和江铜学查证　→</small></a></div>
    <a href="{graph}"><img src="../../docs/assets/map-preview.png" alt="阅读完整知识图谱"></a>
    <a href="{graph}">打开高清知识图谱，点击图片放大</a>
    <h2>先学会这三件事</h2>"""
    content += cards([("01　安装与检查","首次使用、安装技能与排错","docs/getting-started.md"),
                      ("02　用中文提问","把示例复制到 Codex","docs/daily-use.md"),
                      ("03　生成新报告","单股、股票池、持仓、周月报","docs/report-recipes.md")])
    content += "<h2>更新项目和迁移资料</h2>"
    content += cards([("更新工作台和技能","核对 Python、技能链接和历史报告","docs/upgrading.md"),
                      ("备份与恢复","换机先恢复资料，再初始化工作台","docs/local-backup.md"),
                      ("自动化中心","检查计划和各项独立授权","docs/automation.md")])
    content += "<h2>六地研究与上手练习</h2>"
    content += cards([("便携启动","只打开工作台，保留原有技能","docs/portable.md"),
                      ("五个上手练习","用教学数据核对选股、时机和风险","docs/practice.md"),
                      ("六地功能支持表","按市场查数据来源、单笔登记与连续模拟","docs/market-sources.md"),
                      ("全球数据与公司研究","查公开资料、预期与每股估值","docs/company-research.md"),
                      ("存储产业研究","比较产品价格、厂商出货与基金敞口","docs/memory.md"),
                      ("连续模拟账户","核对五日现金、费用和风险上限","docs/simulation-account.md"),
                      ("全球历史验证","查看七组历史样本、退市和缺价","docs/historical-universe.md")])
    content += """<h2>第一条指令</h2><blockquote>使用 $zettaranc-research，离线复盘模拟数据。
    对比 6 月 10 日和 11 日的 SIM.US，解释原防线何时失效，给我报告位置。不要联网或下单。</blockquote>
    <h2>查纪要与研究依据</h2>"""
    content += cards([("原文归档","查看原文、资料日期与缺口","docs/originals.md"),
                      ("独立资料库","迁移原图、校验备份和恢复","docs/source-archive.md"),
                      ("工作台图库","各页操作与窄屏预览","docs/previews.md"),
                      ("查阅指南","按日期与段号核对原意","docs/knowledge-library.md"),
                      ("直播日历","60 份整理稿与 86 份摘要","zettaranc-research/references/calendar.md"),
                      ("名词大全","290 组称呼与代码","zettaranc-research/references/glossary.md"),
                      ("核心逻辑","配置仓与动态仓","zettaranc-research/references/core.md"),
                      ("观点演变","13 个主题与 54 条判断","zettaranc-research/references/evolution.md"),
                      ("来源目录","查原始资料与时间","zettaranc-research/references/archive.md")])
    content += "<h2>一键研究与模拟验证</h2>"
    content += cards([("一键研究","用一份日线开始，核对 15 项研究依据","docs/one-click.md"),
                      ("投资体系与战法","查原文、变体和放弃条件","zettaranc-research/references/thesis.md"),
                      ("九组实验","区分选股、退出和持现贡献","docs/cohorts.md"),
                      ("美国历史回放","历史成分、留出期与未知价格","docs/us-cohort.md"),
                      ("沪深、香港与韩国","各市场独立验证与限制","docs/market-checks.md"),
                      ("模拟账本","提前登记，跟踪实际变化","docs/paper.md"),
                      ("收益口径与手算示例","同样写 20 日，结果为何相反","docs/return-methods.md")])
    content += "<h2>从判断到复核</h2>"
    content += cards([("教学数据","按任务选择 CSV 和盲测样卷","examples/README.md"),
                      ("综合研究","逐项判断选股、时机和预算","docs/decision.md"),
                      ("研究快照","保存、重开和对比原件","docs/research-records.md"),
                      ("选股与择时","核对匹配样本、持现和风险","docs/selection-timing.md"),
                      ("连续前瞻","登记入选、拒绝和缺项","docs/prospective-study.md"),
                      ("最终验收","检查结果、验证方法和研究局限","docs/acceptance.md"),
                      ("旧版研究兼容","保留旧报告与实验方案","docs/history/README.md")])
    content += "<h2>方法与局限</h2>"
    content += cards([("如何评价 Z 哥的投资体系","从铜的三次讨论看选股、风险与退出","docs/investment-method.md"),
                      ("研究判断的八个问题","核对模拟判断和历史检验的证据边界","docs/research-review.md")])
    content += "<h2>检查新资料</h2><p>双击根目录的 CheckKnowledge.cmd 可联网检查一次。采纳前请核对原文和日期。</p>"
    content += cards([("更新知识","从检查来源到审核与撤回","docs/knowledge-updates.md"),
                      ("规则分歧示例","对比 B2 的两种成交量要求","docs/knowledge-example.md")])
    content += "<h2>查回当时的依据</h2>"
    content += cards([("研究工作台","导入自选、查反证和复核日报","docs/workbench.md"),
                      ("命令行示例","复现模拟报告、案例检索与离线验证","docs/command-line.md"),
                      ("复核与重放","查采纳时间、规则与日报快照","docs/reliability.md"),
                      ("交易日历","查看已核定的年份与半日市","docs/trading-calendar.md"),
                      ("数据质量","按日期复原证券、财务和基金成分","docs/quality.md"),
                      ("多策略比较","核对同一标的的七种判断，逐对查证分歧、反证和失效条件","docs/compare.md"),
                      ("决策日志与复盘","封存判断和反证，复原失败样本、执行差异与实验提案","docs/journal.md"),
                      ("策略持续监测","核对样本外表现、未触发对照和净超额衰减区间","docs/monitor.md"),
                      ("组合风险与归因","从多币种账单到损益拆分、持仓重叠与压力测试","docs/allocation.md"),
                      ("宏观与市场状态","核对首发和修订，复查跨市场行业假设","docs/macro.md"),
                      ("市场结构与资金行为","跟踪板块与资金，逐日核对四种阶段假设","docs/structure.md"),
                      ("事件与预期差","对照公告前预期、首发和后续价格","docs/events.md"),
                      ("产业链与供需","穿透存储基金，检验量价与稀释","docs/supply.md"),
                      ("财务与估值","核对财报、情景与现金流折现","docs/valuation.md")])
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
    return generated
