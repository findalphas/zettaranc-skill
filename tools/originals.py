"""离线提取已保存的网页和来稿。只读取指定来源，不执行网页，也不访问网络。"""
import argparse
import csv
import io
from hashlib import sha256
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "zettaranc-research" / "data"
STATUS = {"text": "正文", "excerpt": "短摘", "missing": "缺原文"}
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
BLOCK = set("div section p article header h1 h2 h3 h4 h5 h6 ul ol li tr hr br pre blockquote".split())
PHOTO = re.compile(r"〔附图 ([0-9a-f]{64})〕")


def digest(value):
    return sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def clean(text):
    return "\n".join(s.strip() for s in text.splitlines() if s.strip())


class Article(HTMLParser):
    """只保留指定正文容器；按栈处理嵌套 div、列表、表格及换行。"""
    def __init__(self, kind):
        super().__init__()
        self.kind, self.canonical = kind, ""
        self.stack, self.lines, self.photos = [], [], {}
        self.finished = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = unquote(attrs.get("href", ""))
        if not self.stack:
            start = ((self.kind == "W" and attrs.get("id") == "material-content") or
                     (self.kind == "S" and tag == "article" and "article-content" in
                      (attrs.get("class") or "").split()) or
                     (self.kind == "wiki" and attrs.get("id") in ("wiki-content", "source-content")) or
                     (self.kind == "index" and tag == "main"))
            if not start or self.finished:
                return
        if tag not in VOID:
            self.stack.append(tag)
        if not self.readable():
            return
        if tag in BLOCK:
            self.lines.append("\n")
        if tag in ("td", "th"):
            self.lines.append("　|　")
        if tag == "li":
            self.lines.append("• ")
        if tag == "img":
            url = attrs.get("src") or attrs.get("data-src") or ""
            if url.startswith(("https://", "http://")):
                key = digest(url)
                self.photos[key] = url
                self.lines.append("\n〔附图 " + key + "〕\n")
            elif attrs.get("alt"):
                self.lines.append("〔附图说明 " + attrs["alt"] + "〕")

    def readable(self):
        return (bool(self.stack) and not {"style", "script", "noscript", "template", "iframe"}.intersection(self.stack)
                and (self.kind != "S" or "p" in self.stack))

    def handle_endtag(self, tag):
        if tag not in self.stack:
            return
        if tag in BLOCK and self.readable():
            self.lines.append("\n")
        while self.stack.pop() != tag:
            pass
        self.finished = not self.stack

    def handle_data(self, data):
        if self.readable():
            self.lines.append(data)

    def extract(self, html, expected=None):
        self.feed(html)
        self.close()
        if expected and self.canonical.rstrip("/") != unquote(expected).rstrip("/"):
            raise ValueError("网页地址不匹配 " + expected)
        text = clean("".join(self.lines))
        if not self.finished or not text:
            raise ValueError("缺少完整正文容器")
        return text, self.photos


def checked(path):
    if path.resolve() != path.absolute() or not path.is_file():
        raise ValueError("归档只读取普通文件 " + path.name)
    return path.read_text("utf-8-sig")


def record(key, title, url, text, status="text", images=None, **extra):
    if not re.fullmatch(r"[A-Z]\d{2,8}", key) or not title:
        raise ValueError("资料编号或标题无效")
    if status not in STATUS or bool(text) != (status != "missing"):
        raise ValueError("资料缺失状态与正文不符")
    return dict(key=key, title=title, url=url, status=status, text=text, images=images or {}, **extra)


def collect(folder):
    """网站采用规范地址逐条配对，新浪短摘只能与同网址配对。"""
    sources = json.loads(checked(DATA / "sources.json"))
    entries = {}
    if (folder / "sina.html").is_file():
        for url, snippet in re.findall(r'class="post-link" href="([^"]+)".*?class="post-text">(.*?)</div>',
                                       checked(folder / "sina.html"), re.S):
            entries["https://www.sina.cn" + url] = clean(unescape(re.sub(r"<[^>]*>", "", snippet)))
    for row in sources:
        key, url = row["key"], row["url"]
        path = folder / (key + ".html")
        text, images, status = "", {}, "missing"
        if key.startswith("W"):
            if not path.is_file():
                path = folder / "webmd" / (str(int(key[1:])) + ".html")
            if path.is_file():
                text, images = Article("W").extract(checked(path), url)
                status = "text"
        elif key.startswith("S") and url in entries:
            if not path.is_file():
                path = folder / ("sina" + key[1:] + ".html")
            text, status = entries[url], "excerpt"
            if path.is_file():
                html = checked(path)
                if 'class="article-content"' in html:
                    body, pictures = Article("S").extract(html)
                    if compact(text)[:20] != compact(body)[:20]:
                        raise ValueError("新浪短摘和正文不匹配 " + key)
                    text, images, status = body, pictures, "text"
        supplied = folder / (key + ".md")
        if supplied.is_file() and status != "text":
            # 手工补档必须带原网址。未经核对的补档不自动进入研究索引。
            header, _, content = checked(supplied).partition("\n")
            if header.strip() != url or not content.strip():
                raise ValueError("手工正文首行应为来源网址，下一行开始为原文 " + key)
            text, status = content.strip(), "text"
        yield record(key, row["title"], url, text, status, images, date=row["date"], by=row["speaker"])

    for i, path in enumerate(sorted((folder/"wiki3").glob("*.html")), 1):
        html = checked(path)
        article = Article("index" if path.stem in ("paths", "relations", "stats") else "wiki")
        body, images = article.extract(html)
        if not article.canonical.startswith("https://zknowledge.site/"):
            raise ValueError("知识页地址无法核实 " + path.name)
        title = unescape(re.search(r"<title>(.*?)</title>", html, re.S)[1]).split(" — ")[0]
        yield record(f"C{i:03}", title, article.canonical, body, images=images)

    for code, repo, section, name in (("K", "kb-src", "wiki", "zettaranc-knowledge"),
                                       ("R", "skill-src", "knowledge", "zettaranc-skill")):
        base = folder / repo
        for i, path in enumerate(sorted((base / section).rglob("*.md")), 1):
            rel = path.relative_to(base).as_posix()
            url = f"https://github.com/lululu811/{name}/blob/main/{rel}"
            yield record(f"{code}{i:03}", rel, url, checked(path))

    for path in sorted((folder / "notes").glob("*.txt")):
        if not re.fullmatch(r"\d{8}|Z哥名词", path.stem):
            continue
        text = checked(path)
        if text.strip():
            key = "L" + path.stem if path.stem.isdigit() else "T01"
            yield record(key, path.stem, "", text, by="本地来稿")


def compact(text):
    return re.sub(r"[\W_]+", "", text)


def describe(row):
    return {**{k: row[k] for k in ("key", "title", "url", "status")},
            "sha256": digest(row["text"]) if row["text"] else "",
            "characters": len(PHOTO.sub("", row["text"])), "images": len(PHOTO.findall(row["text"]))}


def sanitize(text):
    """保留正文和权利声明；不让分享密钥、追踪参数、联系方式或用户目录进入发行版。"""
    text = re.sub(r"[\u200b-\u200f\ufeff]", "", text)
    text = re.sub(r"https?://card\.weibo\.com/[\s\S]{1,1400}?(?=\s*浏览器查看)", "〔分享链接已省略〕", text)
    text = re.sub(r"!\[\]\(https?://[^)]{1,420}\)", "〔外部图标〕", text)
    text = re.sub(r"备注\s*[A-Za-z0-9]{4,}", "〔联络备注已省略〕", text)
    text = re.sub(r"!\[[^\]\n]*\]\(https?://[^)\n]+\)", "〔外部图标〕", text)
    text = re.sub(r"(?i)(?:https?://|www\.)[a-z0-9._~:/?#@!$&'()*+,;=%\-]+", "〔外链已省略〕", text)
    text = re.sub(r"(?i)file:///[^\s)]+|[a-z]:\\[^\s，。()（）`]+", "〔本机路径〕", text)
    text = re.sub(r"(?i)(?:提取码|访问码|群号|微信号|QQ号?)\s*[:：]\s*[\w-]+", "〔联络信息已省略〕", text)
    text = re.sub(r"(?i)[a-z0-9.+_-]{1,64}@[a-z0-9.-]{1,64}\.[a-z]{2,12}", "〔邮箱已省略〕", text)
    text = re.sub(r"(?<!\d)1[3-9]\d{9}(?!\d)", "〔电话已省略〕", text)
    text = re.sub(r"(?<!\d)\d{17}[\dXx](?!\d)", "〔号码已省略〕", text)
    return "\n".join(s.rstrip() for s in text.splitlines()).strip()


def md(text):
    return re.sub(r"([\\*_\[\]~|#`])", r"\\\1", escape(text, quote=False))


def section(text, day):
    """同一个直播总索引跨 50 场，日期页显示该场，原文目录保留整篇。"""
    lines = text.splitlines()
    prefix = day[4:] if day.startswith("2025") else day[2:]
    parts = []
    for start, line in enumerate(lines):
        if not line.startswith(prefix):
            continue
        end = start + 1
        while end < len(lines) and not re.match(r"^(?:•|\d{4}|\d{2}月直播)", lines[end]):
            end += 1
        parts.append("\n".join(lines[start:end]))
    if not parts:
        raise ValueError("未匹配到场次内容 " + day)
    return "\n".join(parts)


BREAK = '<a id="offline-sources"></a>'
PREFIX = "> 　"
LABELS = {"W": "资料站 · 资料页", "S": "新浪", "B": "哔哩哔哩", "C": "资料站 · 知识页",
          "K": "GitHub · zettaranc-knowledge", "R": "GitHub · zettaranc-skill"}


def block(row, day=""):
    key, url, title = row["key"], row["url"], md(row["title"])
    specific = key == "W224" and day
    kind = "本场索引原文" if specific else STATUS[row["status"]]
    link = quote(url, safe=":/")
    by = row.get("by", LABELS[key[0]])
    day_label = row.get("date", "日期未核")
    lines = [f'<a id="src-{key}"></a>', "", f"### {key} · {title}", "",
             f"**{kind}**　{md(by)} · {day_label} · [来源页]({link}) · 权利归原作者。", ""]
    if specific:
        lines += ["该页是多场汇编。[查阅整篇索引及声明](../originals/W224.md#src-W224)。", ""]
    elif row["status"] == "missing":
        lines += ["没有可完整核实的正文快照，保留来源及已有的编辑归纳。", ""]
    elif row["status"] == "excerpt":
        lines += ["仅保存到新浪列表短摘，结尾可能截断。", ""]
    elif key.startswith("W"):
        lines += ["资料站声明原文来自讲师公众号，版权归原作者所有。保留原有转载限制。", ""]
    elif key.startswith("R"):
        lines += ["[上游 MIT 许可及署名](../../references/upstream-license.md)", ""]
    body = section(row["text"], day) if specific else row["text"]
    if body:
        lines += [PREFIX + md(s) if s.strip() else ">" for s in body.splitlines()]
    return "\n".join(lines).rstrip()


def output(dest, relative, text):
    path = dest / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write((text.rstrip() + "\n").encode())


def build(rows, dest):
    """在新目录生成供人工复核的公开候选。绝不直接覆盖已发布的纪要。"""
    dest.mkdir(parents=True, exist_ok=False)
    sessions = json.loads(checked(DATA / "sessions.json"))
    sources = {s["key"]: s for s in json.loads(checked(DATA / "sources.json"))}
    catalog, public, photos = {}, {}, {}
    index = ["# 离线原文目录", "", "[逐场纪要](calendar.md) · [来源与核验](archive.md) · [权利说明](upstream-license.md)", "",
             "按 Ctrl+F 找编号或题名。原文指对应来源的可读文字，署名笔记和索引均不代表直播逐字记录。"
             "资料仅作研究，勿执行文中操作。正文已清理联系信息与外链参数，附图编号对应本机图档。", ""]
    group = None
    for row in rows:
        key = row["key"]
        if key in catalog or key[0] not in LABELS:
            raise ValueError("意外的来源 " + key)
        if key in sources and row["url"] != sources[key]["url"]:
            raise ValueError("来源已变更 " + key)
        if not row["url"].startswith("https://"):
            raise ValueError("来源网址格式错误")
        if key[0] in "KR":
            commit = {"K": "4512a341cdfff41d475172618c60b5d5a0181fc4",
                      "R": "9d2b36a0acb063150c89ad14b1ed891cc8f6ce80"}[key[0]]
            row = {**row, "url": row["url"].replace("/blob/main/", f"/blob/{commit}/")}
        if key[0] != group:
            group = key[0]
            index.extend(["", "## " + LABELS[group], "", "| 编号 | 本地内容 | 资料日 | 题名 |", "|---|---|---|---|"])
        days = sorted(d for d, info in sessions.items() if key in info["ids"])
        target = f"notes/{days[0]}.md" if days and key != "W224" else f"originals/{key}.md"
        raw = row["text"]
        pictures = PHOTO.findall(raw)
        for photo in pictures:
            if photos.setdefault(photo[:16], photo) != photo:
                raise ValueError("图片编号冲突")
        # 隔离图片哈希，防止其中的连续数字被误当作电话号码。
        marker = "〔待填图片编号〕"
        if marker in raw:
            raise ValueError("图片占位符冲突 " + key)
        text = sanitize(PHOTO.sub(marker, raw))
        if text.count(marker) != len(pictures):
            raise ValueError("图片标记数量变化 " + key)
        ids = iter(pictures)
        text = re.sub(marker, lambda _: "〔附图 " + next(ids)[:16] + "〕", text)
        row = {**row, "text": text}
        public[key] = row
        catalog[key] = {**describe(row), "path": target, "date": row.get("date"), "dates": days,
                        "images": [p[:16] for p in pictures], "sha256": digest(block(row)) if text else ""}
        label = STATUS[row["status"]]
        if key == "W224":
            label = "多场索引"
        index.append(f"| [{key}](../data/{target}#src-{key}) | {label} | {row.get('date', '未核')} | {md(row['title'])} |")
        if target.startswith("originals/"):
            back = "[离线原文目录](../../references/originals.md)"
            output(dest, "data/" + target, f"# {key} · {LABELS[group]}\n\n{back}\n\n" + block(row))
    if not sources.keys() <= catalog.keys():
        raise ValueError("来源表不全")
    output(dest, "references/originals.md", "\n".join(index))
    output(dest, "data/originals.json", json.dumps(catalog, ensure_ascii=False, indent=2))
    manifest = list(csv.DictReader(io.StringIO(checked(DATA / "manifest.csv"))))
    for item in manifest:
        day = item["日期键"]
        if day not in sessions:
            continue
        source = sessions[day]
        text = checked(DATA / item["文件"]).split(BREAK)[0].rstrip()
        keys = source["ids"]
        links = "　".join(f"[{k}](#src-{k})" for k in keys)
        body = [text, BREAK, "## 离线原始资料", "[全部来源及缺口](../../references/originals.md)　" + links]
        if source["local"]:
            body.append("上方 L 段保留本场来稿及原段号，已沿用公开版隐私处理。")
        if keys:
            body.append("以下为整理者资料页的文字，保留原有观点与声明，省略私人联络及外链参数。"
                        "附图按本机档案编号标记。查历史时须另核资料日期。")
            body.extend(block(public[k], day) for k in keys)
        name = "data/" + item["文件"]
        output(dest, name, "\n\n".join(body))
        item["SHA256"] = digest((dest/name).read_bytes())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=manifest[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(manifest)
    output(dest, "data/manifest.csv", buf.getvalue())
    return catalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="已下载的资料快照目录")
    parser.add_argument("dest", type=Path, help="新的候选目录，须在 local 下")
    args = parser.parse_args()
    target = args.dest.absolute()
    if target.resolve() != target or ROOT/"local" not in target.parents:
        parser.error("请选择项目 local 下不存在的新目录")
    records = (r for r in collect(args.folder.absolute()) if r["key"][0] in LABELS)
    print("请在本机逐项核实权利、正文与脱敏结果，候选条目数", len(build(records, target)))
