"""在临时目录检查用户级安装、阅读页和公开资料，不读写实际用户配置。"""
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "zettaranc-research" / "scripts"))
import start
from tools import reader, startup_check
import workflow


class StartTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name).resolve()
        self.source = self.tmp / "示例技能"
        self.source.mkdir()
        (self.source / "SKILL.md").write_text("# 模拟", "utf8")
        self.home = self.tmp / "skills"

    def test_link_and_repeat(self):
        path = start.install(self.home, self.source)
        self.assertTrue(path.samefile(self.source))
        self.assertEqual(start.install(self.home, self.source, check=True), path)
        self.assertEqual(start.install(self.home, self.source), path)

    def test_check_never_installs(self):
        with self.assertRaises(FileNotFoundError):
            start.install(self.home, self.source, check=True)
        self.assertFalse(self.home.exists())

    def test_preserve_existing_installation(self):
        existing = self.home / self.source.name / "SKILL.md"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            start.install(self.home, self.source)
        self.assertEqual(existing.read_bytes(), b"keep")

    def test_preserve_watchlist(self):
        folder = self.tmp / "starter"
        start.seeds(folder)
        (folder / "us.json").write_bytes(b"keep")
        self.assertEqual(json.loads((folder / "knowledge.json").read_bytes())["interval_days"], 7)
        (folder / "knowledge.json").write_bytes(b"personal")
        start.seeds(folder)
        self.assertEqual((folder / "knowledge.json").read_bytes(), b"personal")
        self.assertEqual((folder / "us.json").read_bytes(), b"keep")
        cfg = json.loads((folder / "workflow.json").read_bytes())
        self.assertEqual((start.LOCAL / cfg["manifest"]).resolve(),
                         start.SKILL / "data" / "workflow-manifest.json")
        for job in json.loads((folder / "schedule.json").read_bytes())["jobs"]:
            if "config" in job:
                self.assertTrue((folder / job["config"]).is_file())

    def test_old_archive_date_version_digest(self):
        folder = self.tmp / "2026-06-11"
        folder.mkdir()
        def write(version, day=folder.name):
            raw = json.dumps({"version": version, "as_of": day}).encode()
            (folder / "report.json").write_bytes(raw)
            (folder / "digest").write_text(sha256(raw).hexdigest(), "ascii")
        write("2.0.0")
        self.assertEqual(workflow.archived(folder)["version"], "2.0.0")
        write("2.0.2")
        self.assertEqual(workflow.archived(folder)["version"], "2.0.2")
        write("2.1.0")
        self.assertEqual(workflow.archived(folder)["version"], "2.1.0")
        write("2.2.0")
        self.assertEqual(workflow.archived(folder)["version"], "2.2.0")
        (folder / "report.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            workflow.archived(folder)
        write("2.0.0", "2026-06-10")
        with self.assertRaises(ValueError):
            workflow.archived(folder)
        write("0.0.1")
        with self.assertRaises(ValueError):
            workflow.archived(folder)

    def test_render_safe(self):
        out = reader.render('<script>1</script>\n[x](javascript:bad)\n~~~\na < b\n~~~',
                            ROOT / "README.md", {})
        self.assertNotIn("<script>", out)
        self.assertNotIn("javascript:", out)
        self.assertIn("a &lt; b", out)

    def test_settings_fail_closed_without_overwriting(self):
        folder = self.tmp/"local/starter"
        start.seeds(folder)
        # 隔离演练的目录深度与实际初始化相同。
        template = ROOT/"zettaranc-research/data/workflow-manifest.json"
        dest = self.tmp/"zettaranc-research/data"/template.name
        dest.parent.mkdir(parents=True)
        dest.write_bytes(template.read_bytes())
        startup_check.check_settings(folder)
        for path in folder.glob("*.json"):
            original = path.read_bytes()
            for invalid in (b"{", b"[]", b'{"a":1,"a":2}'):
                with self.subTest(name=path.name, content=invalid):
                    path.write_bytes(invalid)
                    with self.assertRaisesRegex(ValueError, path.name):
                        startup_check.check_settings(folder)
                    self.assertEqual(path.read_bytes(), invalid)
            path.write_bytes(original)
        startup_check.check_settings(folder)

    def test_reader_loss_and_damage(self):
        names = reader.build(ROOT, self.tmp, start.VERSION)
        startup_check.save_pages(ROOT, self.tmp, names)
        startup_check.check_pages(ROOT, self.tmp)
        for page in ("index.html", "atlas.html", "pages/20260819.html", "pages/p0.html"):
            path = self.tmp/page
            original = path.read_bytes()
            path.write_bytes(b"partial")
            with self.assertRaises(ValueError):
                startup_check.check_pages(ROOT, self.tmp)
            path.write_bytes(original)
        (self.tmp/"pages").rename(self.tmp/"old-pages")
        with self.assertRaises(ValueError):
            startup_check.check_pages(ROOT, self.tmp)
        self.assertFalse((self.tmp/"pages").exists())
        startup_check.save_pages(ROOT, self.tmp, reader.build(ROOT, self.tmp, start.VERSION))
        startup_check.check_pages(ROOT, self.tmp)

    def test_navigation(self):
        reader.build(ROOT, self.tmp, start.VERSION)
        index = (self.tmp / "index.html").read_text("utf8")
        additions = ("更新工作台和技能", "六地功能支持表",
                     "便携启动", "五个上手练习", "全球数据与公司研究", "存储产业研究",
                     "连续模拟账户", "全球历史验证", "一键研究", "投资体系与战法", "九组实验", "美国历史回放",
                     "沪深、香港与韩国", "模拟账本", "收益口径与手算示例",
                     "教学数据", "综合研究", "研究快照", "选股与择时", "连续前瞻", "最终验收", "旧版研究兼容")
        self.assertEqual(index.count('href="pages/'), 39 + len(additions))
        for name in additions:
            self.assertIn(f"<strong>{name}</strong>", index)
        for doc in ("investment-method", "research-review", "command-line"):
            title = (ROOT/"docs"/(doc+".md")).read_text("utf8").splitlines()[0].lstrip("# ")
            self.assertIn(f"<strong>{title}</strong>", index)
        self.assertIn("组合风险与归因", index)
        self.assertIn("宏观与市场状态", index)
        self.assertIn("市场结构与资金行为", index)
        self.assertIn("事件与预期差", index)
        self.assertIn("产业链与供需", index)
        self.assertIn("财务与估值", index)
        self.assertIn("工作台图库", index)
        original = (self.tmp/"pages/20260819.html").read_text("utf8")
        self.assertIn('id="src-W295"', original)
        self.assertIn("2026.08.19", original)
        self.assertIn('20260819.html#src-W295', (self.tmp/"pages/originals.html").read_text("utf8"))
        self.assertIn('href="atlas.html"',index)
        self.assertIn("CheckKnowledge.cmd",index)
        pages = {f: f.read_text("utf8") for f in self.tmp.rglob("*.html")}
        atlas = pages[self.tmp/"atlas.html"]
        model = json.loads(atlas.split('id="data">')[1].split("</script>")[0])
        self.assertFalse(model["local"])
        jumps = set()
        text = "\n".join(pages.values())
        # 教学材料在本机阅读页直接可用，兼容测试样本不混入练习资料。
        for folder in ("research", "backtest", "blind"):
            samples = list((ROOT / "examples" / folder).iterdir())
            self.assertTrue(samples)
            for sample in samples:
                self.assertIn(f'href="../../../examples/{folder}/{sample.name}"', text)
        self.assertIn('id="L16"', text)
        self.assertIn('.html#L16', text)
        self.assertNotIn('&lt;a id=', text)
        for f, page in pages.items():
            for link in re.findall(r'(?:href|src)="([^"]+)"', page):
                if link.startswith(("https://", "http://", "demo-")):
                    continue
                target, _, anchor = unquote(link).partition("#")
                if target.startswith("../.."):
                    path = ROOT / "local" / "starter" / f.relative_to(self.tmp).parent / target
                    self.assertTrue(path.resolve().is_file(), link)
                else:
                    href = (f.parent / target).resolve() if target else f
                    self.assertIn(href,pages,link)
                    if href == self.tmp/"atlas.html" and anchor:
                        jumps.add(anchor)
                        self.assertIn(anchor,model["nodes"])
                    elif anchor:
                        self.assertTrue(f'id="{anchor}"' in pages[href], link)
        self.assertEqual(set(model["nodes"])-jumps,set())
        for node in model["nodes"].values():
            if node["link"].startswith("pages/"):
                name, _, anchor = node["link"].partition("#")
                self.assertIn(self.tmp/name,pages)
                if anchor:
                    self.assertIn(f'id="{anchor}"',pages[self.tmp/name])
        self.assertIn("data/study-plan.json", text)
        # 本文件也会作为源码展示。匹配实际协议，避免把断言自身当成本机地址。
        self.assertNotRegex(text, r"(?i)file:[/]{2}")

    def test_public_reports(self):
        base = ROOT / "examples" / "reports"
        reports = set(base.rglob("*.md")) - {base / "README.md"}
        estimates = {base / "valuation" / (name + ".md") for name in ("growth", "cycle")}
        self.assertTrue(estimates <= reports)
        supply = {base / "supply" / (name + ".md") for name in ("fund", "supplier")}
        self.assertTrue(supply <= reports)
        events = {base / "events" / (name + ".md") for name in ("reversal", "financing")}
        self.assertTrue(events <= reports)
        structures = {base / "structure" / (name + ".md") for name in ("breakout", "pullback", "conflict")}
        self.assertTrue(structures <= reports)
        macros = {base / "macro" / (name + ".md") for name in ("partial", "collected", "revision")}
        self.assertTrue(macros <= reports)
        allocations = {base / "allocation" / (name + ".md") for name in ("complete", "missing", "mismatch")}
        self.assertTrue(allocations <= reports)
        monitors = {base / "monitor" / (name + ".md") for name in ("before", "recent", "complete")}
        self.assertTrue(monitors <= reports)
        journals = {base / "journal" / (name + ".md") for name in ("decision", "review", "experiment")}
        self.assertTrue(journals <= reports)
        comparisons = {base / "compare" / (name + ".md") for name in ("before", "latest", "strict", "pullback")}
        self.assertTrue(comparisons <= reports)
        self.assertEqual(len(reports - estimates - supply - events - structures - macros - allocations - monitors - journals - comparisons), 23)
        for sample in estimates | supply | events | structures | macros | allocations | monitors | journals | comparisons:
            self.assertIn("计算结果 SHA-256", sample.read_text("utf8"))
        index = (base / "README.md").read_text("utf8")
        for f in reports:
            self.assertIn("("+f.relative_to(base).as_posix()+")", index)
            self.assertNotRegex(f.read_text("utf8"),
                                r"(?i)(?:\b[a-z]:[\\/]|/(?:users|home)/|[\w.+-]+@[\w.-]+\.\w+|"
                                r"(?<!\d)1[3-9]\d{9}(?!\d)|\b(?:token|password|api_key)\s*=)")

    def test_png_dimensions(self):
        for name, size in [("Z哥核心投资逻辑知识图谱.png", (6480, 9510)), ("map-preview.png", (1440, 2113))]:
            with (ROOT / "docs" / "assets" / name).open("rb") as image:
                head = image.read(24)
            self.assertEqual(head[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", head[16:]), size)

    def test_readme_paths(self):
        # 首页的两个时间截面、方法评议和命令行指南在 GitHub 上都能直接到达。
        home = (ROOT/"README.md").read_text("utf8")
        links = set(re.findall(r"\]\(([^)]+)\)", home))
        for path in ("examples/reports/demo/2026-06-10.md", "examples/reports/demo/2026-06-11.md",
                     "docs/assets/workbench/replay.png", "docs/getting-started.md",
                     "docs/investment-method.md", "docs/research-review.md", "docs/command-line.md"):
            self.assertIn(path, links)
        review = (ROOT/"docs/research-review.md").read_text("utf8")
        self.assertEqual(len(re.findall(r"^## [一二三四五六七八]、", review, re.M)), 8)

    def test_public_links(self):
        paths = {ROOT / line.split("  ", 1)[1]
                 for line in (ROOT / "SHA256SUMS").read_text("utf8").splitlines()}
        paths.add(ROOT / "SHA256SUMS")
        for path in paths:
            if path.suffix == ".md":
                for url in re.findall(r'(?<!\\)\]\(([^)]+)\)', path.read_text("utf8")):
                    if not url.startswith(("https://","http://")):
                        dest = url.split("#",1)[0]
                        ref = (path.parent / dest).resolve() if dest else path
                        self.assertTrue(ref in paths, f"{path.name} {url}")


if __name__ == "__main__":
    unittest.main()
