"""核对原文中应有的每个本地链接。只遍历生成的 href 无法发现消失的链接。"""
from collections import Counter
from email.message import Message
from hashlib import sha256
from html import escape, unescape
from io import BytesIO
from os.path import normpath
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from urllib.parse import quote, unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"zettaranc-research/scripts")]
from tools import reader
from tools.desk import server


def markdown_links(text):
    fenced = False
    for line in text.splitlines():
        if line.startswith(("~~~", chr(96)*3)):
            fenced = not fenced
        elif not fenced and not line.startswith("> 　"):
            for url in re.findall(r"!?\[[^\]]+\]\(([^)]+)\)", line):
                if not url.startswith(("https://", "http://")):
                    yield url


class ReaderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name).resolve()

    def test_all_public_links_survive(self):
        urls = reader.catalog(ROOT)
        self.assertEqual(urls[ROOT/"README.md"], "p0.html")
        self.assertEqual(urls[ROOT/"ROADMAP.md"], "p1.html")
        files = reader.build(ROOT, self.temp, (ROOT/"VERSION").read_text("utf8").strip())
        self.assertCountEqual(files, (p.relative_to(self.temp).as_posix()
                                     for p in self.temp.rglob("*.html")))
        home = (self.temp/"index.html").read_text("utf8")
        for guide, label in (("upgrading", "更新工作台和技能"), ("market-sources", "六地功能支持表"),
                             ("local-backup", "备份与恢复"), ("automation", "自动化中心")):
            target = urls[ROOT/f"docs/{guide}.md"]
            self.assertIn(f'href="pages/{target}"><strong>{label}</strong>', home)
        documents = [ROOT/line.split("  ", 1)[1]
                     for line in (ROOT/"SHA256SUMS").read_text("utf8").splitlines()
                     if line.endswith(".md")]
        sources = set()
        for source in documents:
            with self.subTest(source=source.relative_to(ROOT)):
                html = (self.temp/"pages"/urls[source]).read_text("utf8")
                actual = Counter(map(unescape, re.findall(r'href="([^"]+)"', html)))
                expected = Counter()
                for link in markdown_links(source.read_text("utf8")):
                    name, _, anchor = link.partition("#")
                    target = Path(normpath(source.parent/unquote(name))) if name else source
                    self.assertIn(target, urls, link)
                    if target.suffix == ".py":
                        sources.add(target)
                    href = urls[target] + ("#" + quote(anchor) if anchor else "")
                    expected[href] += 1
                self.assertFalse(expected - actual, f"原文链接丢失：{expected - actual}")
        self.assertIn(ROOT/"tools/check_company.py", sources)
        for script in sources:
            page = (self.temp/"pages"/urls[script]).read_text("utf8")
            self.assertIn("<pre>" + escape(script.read_text("utf8")) + "</pre>", page)

    def test_unlisted_documents_scripts_and_assets_stay_private(self):
        manifest = []
        for name in ["docs/public.md", "docs/unlisted.md", "docs/assets/unlisted.png",
                     "tools/unlisted.py", "examples/unlisted.csv"]:
            path = self.temp/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"sample")
            if name == "docs/public.md":
                manifest.append(f"{sha256(path.read_bytes()).hexdigest()}  {name}\n")
        (self.temp/"SHA256SUMS").write_text("".join(manifest), "utf8")
        urls = reader.catalog(self.temp)
        self.assertEqual(list(urls), [self.temp/"docs/public.md"])
        self.assertEqual(reader.catalog(self.temp, verify=True), urls)
        (self.temp/"docs/public.md").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "public.md"):
            reader.catalog(self.temp, verify=True)
        rendered = reader.render("[1](unlisted.md) [2](assets/unlisted.png) "
                                 "[3](../tools/unlisted.py) [4](../examples/unlisted.csv)",
                                 self.temp/"docs/public.md", urls)
        self.assertNotIn("href=", rendered)

    def test_compressed_attachment_keeps_its_type_and_bytes(self):
        # 直接调用 GET 处理器，无需启动服务或占用端口。
        name = "zettaranc-research/data/selection-events.json.gz"
        handler = server.Handler.__new__(server.Handler)
        handler.server = SimpleNamespace(root=ROOT, public={name}, host="localhost")
        handler.request_version = "HTTP/1.1"
        handler.requestline = "GET /" + name + " HTTP/1.1"
        handler.headers = Message()
        handler.headers["Host"] = "localhost"
        handler.path = "/" + name
        handler.wfile = BytesIO()
        handler.do_GET()
        headers, body = handler.wfile.getvalue().split(b"\r\n\r\n", 1)
        self.assertIn(b"Content-Type: application/gzip", headers.splitlines())
        self.assertNotIn(b"Content-Encoding:", headers)
        self.assertEqual(body, (ROOT/name).read_bytes())


if __name__ == "__main__":
    unittest.main()
