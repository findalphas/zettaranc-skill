"""只在临时目录中构造小型资料库。样本不含任何原件。"""
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
import warnings
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

if __package__:
    from .archive_integrity import scan
else:
    from archive_integrity import scan


ZIP_PATH = "source-archive/source-snapshots-v2.3.1.zip"
IMAGE = "assets/0123456789abcdef.png"


def _sums(pairs):
    return "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in pairs).encode()


def _write_zip(path, entries, manifest=None):
    with ZipFile(path, "w") as bundle:
        for name, data in entries:
            bundle.writestr(name if isinstance(name, ZipInfo) else ZipInfo(name), data)
        if manifest is not None:
            bundle.writestr(ZipInfo("SHA256SUMS"), manifest)


def _sign_media(media):
    files = sorted((p for p in media.rglob("*") if p.is_file() and p.name != "SHA256SUMS"),
                   key=lambda p: p.as_posix().casefold())
    (media / "SHA256SUMS").write_bytes(_sums(
        (p.relative_to(media).as_posix(), p.read_bytes()) for p in files))


def seed(folder, sealed=False):
    """向空目录或已有 local 添加一页、一图和一份模拟快照。"""
    root = Path(folder)
    media = root / "source-media"
    (root / "source-archive").mkdir(parents=True)
    (media / "assets").mkdir(parents=True)
    items = [("webmd/1.html", b"<p>sample</p>")]
    _write_zip(root / ZIP_PATH, items, _sums(items))
    (media / IMAGE).write_bytes(b"\x89PNG\r\n\x1a\nsample")
    (media / "index.html").write_bytes(b'<a href="W001.html">W001</a>')
    (media / "W001.html").write_bytes(f'<img src="{IMAGE}">'.encode())
    _sign_media(media)
    if sealed:
        (root / "SHA256SUMS").write_bytes(scan(root, sealed=False)["manifest"])
    return root


class ArchiveIntegrityTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.root = seed(home / "模拟 资料库")
        self.zip = self.root / ZIP_PATH
        self.media = self.root / "source-media"
        self.page = self.media / "W001.html"
        self.catalog = home / "originals.json"
        self.record = {"W001": {"key": "W001", "images": ["0123456789abcdef"]}}
        self.catalog.write_text(json.dumps(self.record), encoding="utf-8")

    def reject(self, **kwargs):
        with self.assertRaises((ValueError, OSError)):
            scan(self.root, sealed=False, **kwargs)

    def test_seal_round_trip(self):
        report = scan(self.root, sealed=False, catalog=self.catalog)
        files = sorted((p.relative_to(self.root).as_posix(), p.read_bytes())
                       for p in self.root.rglob("*") if p.is_file())
        self.assertEqual(report["manifest"], _sums(files))
        self.assertEqual(report["digest"], sha256(_sums(files)).hexdigest())
        self.assertEqual(report["files"], 5)
        self.assertEqual(report["bytes"], sum(len(data) for _, data in files))
        self.assertEqual((report["images"], report["pages"], report["documents"]), (1, 1, 1))
        (self.root / "SHA256SUMS").write_bytes(report["manifest"])
        self.assertEqual(scan(self.root, catalog=self.catalog), report)

    def test_legacy_local_excludes_unrelated_files(self):
        original = scan(self.root, sealed=False)
        (self.root / "reports").mkdir()
        (self.root / "reports" / "example.md").write_bytes(b"demo")
        self.assertEqual(scan(self.root, sealed=False), original)
        self.assertFalse((self.root / "SHA256SUMS").exists())
        (self.root / "SHA256SUMS").write_bytes(original["manifest"])
        with self.assertRaises(ValueError):
            scan(self.root)

    def test_sealed_requires_root_manifest(self):
        with self.assertRaises(ValueError):
            scan(self.root)
        manifest = scan(self.root, sealed=False)["manifest"]
        for changed in (manifest[:-1], manifest + manifest, manifest.replace(b"/", b"\\")):
            (self.root / "SHA256SUMS").write_bytes(changed)
            with self.assertRaises(ValueError):
                scan(self.root)

    def test_root_detects_rewritten_inner_sums(self):
        (self.root / "SHA256SUMS").write_bytes(scan(self.root, sealed=False)["manifest"])
        (self.media / IMAGE).write_bytes(b"changed")
        self.reject()
        _sign_media(self.media)
        scan(self.root, sealed=False)
        with self.assertRaises(ValueError):
            scan(self.root)

    def test_reject_unexpected_files_and_directories(self):
        for item in (self.zip.parent / "extra.zip", self.media / "extra.txt",
                     self.media / "assets" / "bad.jpg", self.media / "assets" / "0123456789abcdef.jpg"):
            with self.subTest(name=item.name):
                item.write_bytes(b"extra")
                self.reject()
                item.unlink()
        (self.media / "assets" / "aaaaaaaaaaaaaaaa.jpg").mkdir()
        self.reject()

    def test_reject_hardlinks_and_directory_links(self):
        alias = self.root.parent / "alias"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.root), str(alias))
        else:
            alias.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            scan(alias, sealed=False)
        os.link(self.media / IMAGE, self.root / "unrelated")
        self.reject()

    def test_media_manifest_must_be_complete_and_unique(self):
        path = self.media / "SHA256SUMS"
        body = path.read_bytes()
        for bad in (body.splitlines(keepends=True)[0], body + body, body.replace(b"assets/", b"../")):
            path.write_bytes(bad)
            self.reject()

    def test_reject_orphan_or_missing_image_even_if_rehashed(self):
        extra = self.media / "assets" / "aaaaaaaaaaaaaaaa.png"
        extra.write_bytes(b"extra")
        _sign_media(self.media)
        self.reject()
        (self.media / IMAGE).unlink()
        _sign_media(self.media)
        self.reject()

    def test_page_and_index_paths(self):
        original = self.page.read_bytes()
        for body in (b'<img src="../other.png">', original + b'<a href="file:///other"></a>'):
            self.page.write_bytes(body)
            _sign_media(self.media)
            self.reject()
        self.page.write_bytes(original)
        (self.media / "index.html").write_bytes(b'<a href="W002.html"></a>')
        _sign_media(self.media)
        self.reject()

    def test_preserve_repeat_order_and_ignore_viewer_placeholder(self):
        other = "assets/cccccccccccccccc.jpg"
        (self.media / other).write_bytes(b"sample")
        self.page.write_bytes(f'<img src="{IMAGE}"><img src="{other}"><img src="{IMAGE}"><img alt="">'.encode())
        _sign_media(self.media)
        ids = self.record["W001"]["images"]
        ids.extend(["cccccccccccccccc", ids[0]])
        self.catalog.write_text(json.dumps(self.record), encoding="utf-8")
        self.assertEqual(scan(self.root, sealed=False, catalog=self.catalog)["images"], 2)
        ids.sort()
        self.catalog.write_text(json.dumps(self.record), encoding="utf-8")
        self.reject(catalog=self.catalog)

    def test_catalog_covers_all_pages_and_snapshots(self):
        for record in ([], {}, {"W001": {"images": []}}, {"W001": None},
                       {**self.record, "W002": {"images": []}}):
            self.catalog.write_text(json.dumps(record), encoding="utf-8")
            self.reject(catalog=self.catalog)

    def test_zip_crc_and_bad_structure(self):
        raw = self.zip.read_bytes()
        for changed in (raw.replace(b"<p>sample", b"<p>broken"), raw[:50], b"prefix" + raw):
            self.zip.write_bytes(changed)
            self.reject()

    def test_zip_required_internal_manifest(self):
        items = [("webmd/1.html", b"sample")]
        for body in (None, _sums(items) * 2, _sums([("webmd/1.html", b"other")])):
            _write_zip(self.zip, items, body)
            self.reject()

    def test_reject_dangerous_zip_names_even_if_rehashed(self):
        for bad in ("kb-src/wiki/../outside.md", "kb-src/wiki//x.md", r"kb-src/wiki/a\b.md",
                    "kb-src/wiki/Z:/temp.md", "kb-src/wiki/CON.md", "wiki3/.git.html",
                    "/tmp/item.md", "extra.exe", "webmd/1.html:extra"):
            with self.subTest(name=bad):
                entries = [(bad, b"sample")]
                _write_zip(self.zip, entries, _sums(entries))
                self.reject()

    def test_reject_duplicate_zip_paths(self):
        for names in (("webmd/1.html", "webmd/1.html"), ("wiki3/J.html", "wiki3/j.html"),
                      ("wiki3/é.html", "wiki3/e\u0301.html")):
            entries = [(name, b"example") for name in sorted(names)]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                _write_zip(self.zip, entries, _sums(entries))
            self.reject()

    def test_reject_zip_symlink_and_compression_bomb(self):
        info = ZipInfo("webmd/1.html")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        _write_zip(self.zip, [(info, b"target")], _sums([(info.filename, b"target")]))
        self.reject()
        bomb = ZipInfo(info.filename)
        bomb.compress_type = ZIP_DEFLATED
        body = b"0" * 262144
        _write_zip(self.zip, [(bomb, body)], _sums([(bomb.filename, body)]))
        self.reject()


if __name__ == "__main__":
    unittest.main()
