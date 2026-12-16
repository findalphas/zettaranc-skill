"""V2.3.1 逐条核对来源、文件、隐私边界、段号和截点。"""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "zettaranc-research" / "scripts"))
import originals as build
from original_text import eligible, read, search
from lookup import load, data, entries


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load("originals.json")

    def test_catalog(self):
        sources = load("sources.json")
        self.assertEqual(len(self.catalog), 916)
        self.assertEqual(len(sources), 647)
        for item in sources:
            source = self.catalog[item["key"]]
            self.assertEqual(item["url"], source["url"])
            self.assertEqual(sorted(item["dates"]), source["dates"])
            self.assertEqual(item["date"], source["date"])
        self.assertEqual({k for k,r in self.catalog.items() if r["status"]=="missing"}, {"B01", "B02"})
        self.assertEqual({k for k,r in self.catalog.items() if r["status"]=="excerpt"},
                         set("S33 S34 S35 S41 S47 S58 S71 S78 S88 S93".split()))

    def test_all_sections_and_media(self):
        pictures = []
        for key, row in self.catalog.items():
            if row["status"] == "missing":
                self.assertFalse(row["sha256"])
                continue
            text = read(key, row)
            self.assertTrue(text, key)
            self.assertNotRegex(text, r"(?i)https?://|file:///|提取码\s*[:：]|[a-z0-9_-]{1,40}@[a-z0-9-]{1,40}\.")
            self.assertEqual(re.findall("〔附图 ([0-9a-f]{16})〕", text), row["images"])
            pictures.extend(row["images"])
        self.assertEqual((len(pictures), len(set(pictures))), (2768, 2457))

    def test_notes(self):
        for day, session in load("sessions.json").items():
            path = data / "notes" / (day + ".md")
            text = path.read_text("utf8")
            self.assertEqual(text.count(build.BREAK), 1)
            self.assertEqual(re.findall('<a id="src-([A-Z][0-9]+)"></a>', text), session["ids"])
            for key in session["ids"]:
                row = self.catalog[key]
                if key == "W224":
                    self.assertIn(build.md(build.section(read(key, row), day).splitlines()[0]), text)
                elif row["status"] != "missing":
                    self.assertEqual(read(key, row), read(key, dict(row, path="notes/"+path.name)))
        self.assertEqual([key for key, text in entries(data/"notes"/"20260819.md")], ["W1","W2","W3","W4"])

    def test_assembly_same_day_and_title_only(self):
        body = read("W224", self.catalog["W224"])
        self.assertEqual(build.section(body, "20250914").count("0914 "), 2)
        self.assertEqual(len(build.section(body, "20251126").splitlines()), 1)

    def test_case_and_cutoff(self):
        row = self.catalog["W295"]
        self.assertIn("2026.08.19", read("W295", row))
        self.assertIn("免责声明", read("W295", row))
        self.assertFalse(eligible(row, "20260819"))
        self.assertTrue(eligible(row, "20260820"))
        self.assertFalse(eligible(self.catalog["K001"], "20260820"))
        self.assertFalse(list(search({"W295": row}, "免责声明", end="20260819")))
        self.assertEqual(next(search({"W295":row}, "免责声明"))[0], "W295")

    def test_corruption_and_missing(self):
        with self.assertRaises(ValueError):
            read("W295", dict(self.catalog["W295"], sha256="0"*64))
        with self.assertRaises(ValueError):
            read("B01", self.catalog["B01"])

    def test_html_contract(self):
        source = ('<link rel="canonical" href="https://example.org/x/">'
                  '<div id="material-content"><div>正文<br>下一行</div><script>隐藏</script>'
                  '<img src="https://example.org/x.png?a=b&amp;c=1"><p>末段</p></div>页脚')
        body, pictures = build.Article("W").extract(source,"https://example.org/x/")
        self.assertNotIn("页脚", body)
        self.assertNotIn("隐藏", body)
        self.assertIn("正文\n下一行", body)
        self.assertEqual(list(pictures.values()), ["https://example.org/x.png?a=b&c=1"])
        self.assertTrue(body.endswith("末段"))
        with self.assertRaises(ValueError):
            build.Article("W").extract(source, "https://example.org/y/")
        with self.assertRaises(ValueError):
            build.Article("S").extract("<main>手机新浪网</main>")
        with self.assertRaises(ValueError):
            build.Article("W").extract('<div id="material-content">未完')

    def test_contact_removal(self):
        sample = "声明不得转载\n备注 DEMO1\n提取码: TEST\nhttps://example.org/share?id=DEMO2\nfile:///example/report"
        safe = build.sanitize(sample)
        self.assertNotRegex(safe, "DEMO|TEST|example")
        self.assertIn("不得转载", safe)


if __name__ == "__main__":
    unittest.main()
