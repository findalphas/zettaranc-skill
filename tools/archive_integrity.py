"""只读核验资料库。只按实际文件生成清单，不用清单内容构造读写路径。"""
from contextlib import contextmanager
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import stat
import unicodedata
import zipfile
import zlib

if __package__:
    from .local_backup import _path, _stat
else:
    from local_backup import _path, _stat


SUMS = "SHA256SUMS"
SNAPSHOT = "source-snapshots-v2.3.1.zip"
MIB = 1024 * 1024
IMAGE = re.compile(r"[0-9a-f]{16}\.(?:png|jpg|gif|webp)")
PAGE = re.compile(r"W[0-9]{3}\.html")
DOCUMENT = re.compile(
    r"kb-src/(?:README\.md|wiki/.+\.md)|skill-src/(?:LICENSE|knowledge/.+\.md)"
    r"|wiki3/[^/]+\.html|webmd/(?:0|[1-9][0-9]*)\.html"
    r"|notes/(?:[0-9]{8}|Z哥名词)\.txt|sina[0-9]*\.html|web\.json")
RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", re.I)


def _names(folder):
    if not stat.S_ISDIR(_stat(folder).st_mode):
        raise ValueError("资料目录类型不符")
    return {item.name for item in folder.iterdir()}


@contextmanager
def _file(path, limit):
    before = _stat(path)
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= limit:
        raise ValueError("资料文件为空、过大或类型不符")
    with path.open("rb") as src:
        if not os.path.samestat(before, os.fstat(src.fileno())):
            raise ValueError("资料在打开前已更换")
        yield src, before.st_size
    after = _stat(path)
    if (not os.path.samestat(before, after) or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns):
        raise ValueError("核验期间资料发生变化，请暂停写入后重试")


def _hash(src, size):
    digest = sha256()
    for block in iter(lambda: src.read(MIB), b""):
        size -= len(block)
        if size < 0:
            break
        digest.update(block)
    if size != 0:
        raise ValueError("资料长度与声明不符")
    return digest.hexdigest()


def _manifest(hashes, *, media=False):
    # 原图册按忽略大小写排序，快照和新根清单按原始相对路径排序。
    keys = sorted(hashes, key=str.casefold if media else None)
    return "".join(f"{hashes[k]}  {k}\n" for k in keys).encode("utf-8")


def _check(path, expected):
    with _file(path, len(expected)) as (src, size):
        if size != len(expected) or src.read(size) != expected:
            raise ValueError(f"{path.parent.name} 的 SHA-256 清单与实际文件不符")


def _member(info, seen):
    name = info.orig_filename
    key = unicodedata.normalize("NFC", name).casefold()
    if (name != info.filename or key in seen or len(name) > 1024
            or not (name == SUMS or DOCUMENT.fullmatch(name))
            or re.search(r'[\x00-\x1f<>:"\\|?*]', name)
            or any(not s or s.endswith((" ", ".")) or s.startswith(".")
                   or RESERVED.fullmatch(s) for s in name.split("/"))):
        raise ValueError("快照包含重复、危险或未识别的路径")
    seen.add(key)
    if (stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
            or info.external_attr & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_DIRECTORY)
            or info.flag_bits & ~0x80e or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or not 0 < info.file_size <= 8 * MIB or info.file_size > 200 * info.compress_size):
        raise ValueError("快照成员类型、加密或压缩参数不符合归档要求")


def _documents(src):
    """流式读取 ZIP 成员，核对 CRC 和逐项摘要，始终不解压到磁盘。"""
    with zipfile.ZipFile(src) as bundle:
        entries = bundle.infolist()
        if (not 2 <= len(entries) <= 8192 or min(i.header_offset for i in entries) != 0
                or sum(i.file_size for i in entries) > 256 * MIB):
            raise ValueError("快照成员数量、起始位置或总长度异常")
        seen, hashes = set(), {}
        for info in entries:
            _member(info, seen)
        if SUMS not in bundle.namelist():
            raise ValueError("快照缺少内部 SHA-256 清单")
        for info in entries:
            if info.filename != SUMS:
                with bundle.open(info) as stream:
                    hashes[info.filename] = _hash(stream, info.file_size)
        expected = _manifest(hashes)
        with bundle.open(SUMS) as stream:
            if stream.read(len(expected) + 1) != expected:
                raise ValueError("快照内部 SHA-256 清单与实际原件不符")
        return set(hashes)


class _Links(HTMLParser):
    """只读取图册中的链接和图号，保留同一图片多次出现的顺序。"""
    def __init__(self):
        super().__init__()
        self.images, self.links = [], []

    def handle_starttag(self, tag, attrs):
        # 图册放大预览有一个不带 src 的空占位元素。
        if tag == "img" and "src" in dict(attrs):
            self.images.append(dict(attrs).get("src") or "")
        if tag == "a":
            self.links.append(dict(attrs).get("href") or "")


def _page(raw):
    page = _Links()
    try:
        page.feed(raw.decode("utf-8"))
        page.close()
    except AssertionError as exc:
        raise ValueError("图册页面无法解析") from exc
    return page


def _catalog(path, pages, documents):
    with _file(_path(path), 16 * MIB) as (src, size):
        records = json.loads(src.read(size))
    if not isinstance(records, dict) or any(
            not isinstance(v, dict) or v.get("key", k) != k or not isinstance(v.get("images", []), list)
            for k, v in records.items()):
        raise ValueError("公开原文索引格式不正确")
    expected = {k: v["images"] for k, v in records.items() if v.get("images")}
    if pages != expected:
        raise ValueError("图册页、附图编号或顺序与公开原文索引不符")
    web = {f"webmd/{int(k[1:])}.html" for k in records if re.fullmatch(r"W[0-9]{3}", k)}
    if web != {k for k in documents if k.startswith("webmd/")}:
        raise ValueError("网页快照编号与公开原文索引不符")


def scan(folder, *, sealed=True, catalog=None):
    """核验根清单和两层原件。旧 local 只读取资料子树，返回可供封存的根清单。"""
    root = _path(folder)
    archive, media = root / "source-archive", root / "source-media"
    if sealed and _names(root) != {archive.name, media.name, SUMS}:
        raise ValueError("资料库根目录存在缺项或多余项目")
    if _names(archive) != {SNAPSHOT}:
        raise ValueError("快照目录必须只包含原始快照 ZIP")
    names = _names(media)
    required = {"assets", "index.html", SUMS}
    pages = names - required
    if not required <= names or not pages or not all(PAGE.fullmatch(p) for p in pages):
        raise ValueError("图册目录存在缺项或多余项目")
    assets = _names(media / "assets")
    if (not assets or not all(IMAGE.fullmatch(p) for p in assets)
            or len({p[:16] for p in assets}) != len(assets)):
        raise ValueError("附图缺失、图号重复或格式不符")

    with _file(archive / SNAPSHOT, 128 * MIB) as (src, total):
        hashes = {f"source-archive/{SNAPSHOT}": _hash(src, total)}
        try:
            documents = _documents(src)
        except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as exc:
            raise ValueError("ZIP 快照结构、压缩数据或 CRC 损坏") from exc

    media_hashes, references, used = {}, {}, set()
    for name in sorted(assets):
        key = f"assets/{name}"
        with _file(media / key, 64 * MIB) as (src, size):
            media_hashes[key] = _hash(src, size)
            total += size
    for name in sorted(pages | {"index.html"}):
        with _file(media / name, 4 * MIB) as (src, size):
            raw = src.read(size)
            media_hashes[name] = sha256(raw).hexdigest()
            total += size
        page = _page(raw)
        if name == "index.html":
            if page.images or sorted(x for x in page.links if not x.startswith("#")) != sorted(pages):
                raise ValueError("图册索引与实际分页不符")
        else:
            if not page.images or any(x not in media_hashes or not x.startswith("assets/")
                                      for x in page.images):
                raise ValueError(f"{name} 引用了缺失或越界的图片")
            allowed = {"", "index.html", *page.images}
            if any(link.partition("#")[0] not in allowed for link in page.links):
                raise ValueError(f"{name} 包含越界的图册链接")
            references[name[:-5]] = [Path(x).stem for x in page.images]
            used.update(page.images)
    if used != {f"assets/{name}" for name in assets}:
        raise ValueError("发现没有图册页引用的图片")
    if catalog is not None:
        _catalog(catalog, references, documents)
    inner = _manifest(media_hashes, media=True)
    _check(media / SUMS, inner)
    media_hashes[SUMS] = sha256(inner).hexdigest()
    hashes.update({f"source-media/{k}": v for k, v in media_hashes.items()})
    manifest = _manifest(hashes)
    if sealed:
        _check(root / SUMS, manifest)
    return dict(files=len(hashes), bytes=total + len(inner), images=len(assets),
                pages=len(pages), documents=len(documents), digest=sha256(manifest).hexdigest(),
                manifest=manifest)
