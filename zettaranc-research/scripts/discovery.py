"""公开订阅、搜索与离线线索输入。只下载已配置的订阅，不抓取结果链接。"""
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.client import HTTPSConnection, HTTPException
from ipaddress import ip_address
import re
import socket
import ssl
import unicodedata
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import getproxies, proxy_bypass
from xml.etree import ElementTree as ET

MAX_BYTES = 8_000_000
MAX_REDIRECTS = 3
KINDS = ("rss", "search", "web", "github", "site")
TRACKERS = {"gclid", "fbclid", "msclkid", "mc_cid", "mc_eid"}


def _public(address):
    ip = ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local:
        raise ValueError("不接收非公网地址")


def _url(value, download=False):
    """订阅地址要求 HTTPS。线索仅供查看，可记录 HTTP 来源，不在此发请求。"""
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise ValueError("地址缺失或过长")
    if re.search(r'[\x00-\x20\x7f\\<>"\s]', value) or re.search(r'%(?![0-9a-fA-F]{2})', value):
        raise ValueError("地址含无效字符")
    parts = urlsplit(value)
    if (parts.scheme not in (("https",) if download else ("http", "https"))
            or not parts.hostname or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443 if parts.scheme == "https" else 80)):
        raise ValueError("不支持该来源地址或端口")
    host = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
    if ":" in host:
        if "%" in host:
            raise ValueError("不接收带范围标识的地址")
        _public(host)
        host = "[" + host + "]"
    elif re.fullmatch(r"(?:0x[\da-f]+|\d+)(?:\.(?:0x[\da-f]+|\d+))*", host):
        _public(host)
    elif ("." not in host or host.endswith((".localhost", ".local", ".internal", ".home.arpa"))
          or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in host.split("."))):
        raise ValueError("仅接收公开域名")
    path = quote(parts.path or "/", safe="/:@%+,-.;!$&='*~")
    query = quote(parts.query, safe="/?:@%+,-.;!$&='*~")
    if not download and query:
        params = parse_qsl(query, keep_blank_values=True, max_num_fields=128, errors="strict")
        query = urlencode([(k, v) for k, v in params
                           if not k.lower().startswith("utm_") and k.lower() not in TRACKERS])
    return urlunsplit((parts.scheme, host, path, query, ""))


class _PublicConnection(HTTPSConnection):
    """先检查全部解析地址，再按系统设置使用 HTTP CONNECT，或按已验证地址直连。"""

    def connect(self):
        targets = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        if not targets:
            raise OSError("来源解析失败")
        for target in targets:
            _public(target[4][0])
        proxy = getproxies().get("https")
        if proxy and not proxy_bypass(self.host):
            route = urlsplit(proxy)
            if (route.scheme != "http" or not route.hostname or route.username is not None
                    or route.password is not None or route.query or route.fragment or route.path not in ("", "/")):
                raise ValueError("系统代理需支持无凭证 HTTP CONNECT")
            # 仅信任系统提供的代理，不允许订阅指定代理。CONNECT 后仍由本机按目标域名核验证书。
            tunnel = HTTPSConnection(route.hostname, route.port or 80, timeout=self.timeout)
            tunnel.set_tunnel(self.host, 443)
            try:
                tunnel.connect()
                self.sock, tunnel.sock = tunnel.sock, None
            finally:
                tunnel.close()
            return
        context = ssl.create_default_context()
        for family, mode, protocol, _, address in targets:
            sock = socket.socket(family, mode, protocol)
            try:
                sock.settimeout(self.timeout)
                sock.connect(address)
            except OSError as exc:
                sock.close()
                error = exc
                continue
            try:
                self.sock = context.wrap_socket(sock, server_hostname=self.host)
            except Exception:
                sock.close()
                raise
            return
        raise error


def fetch_bytes(url, *, allowed_hosts=None, github_token=None):
    """有界 HTTPS GET。自动化逐跳限定范围，凭据仅可用于固定仓库的目录请求。"""
    for _ in range(MAX_REDIRECTS + 1):
        url = _url(url, download=True)
        p = urlsplit(url)
        if allowed_hosts is not None and p.hostname not in allowed_hosts:
            raise ValueError("跳转超出已确认的来源范围")
        headers = {"User-Agent": "zettaranc-skill public source checker",
                   "Accept-Encoding": "identity"}
        if github_token is not None:
            from upstream import API
            if url != API or not re.fullmatch(r"[a-zA-Z0-9._-]{8,256}", github_token):
                raise ValueError("认证仅限固定的上游目录请求")
            headers["Authorization"] = "Bearer " + github_token
        conn = _PublicConnection(p.hostname, timeout=12)
        try:
            conn.request("GET", urlunsplit(("", "", p.path, p.query, "")),
                         headers=headers)
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    if github_token is not None:
                        raise ValueError("认证请求不跟随跳转")
                    location = response.getheader("Location")
                    if not location:
                        raise ValueError("重定向缺少地址")
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise ValueError("HTTP " + str(response.status))
                if response.getheader("Content-Encoding", "identity").lower() != "identity":
                    raise ValueError("请使用未压缩的响应")
                size = response.getheader("Content-Length")
                if size is not None and not 0 <= int(size) <= MAX_BYTES:
                    raise ValueError("响应长度超出范围")
                raw = response.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES or (size is not None and len(raw) != int(size)):
                    raise ValueError("响应过大或传输不完整")
                return raw
        finally:
            conn.close()
    raise ValueError("重定向次数超限")


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocked = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "template", "noscript"):
            self.blocked.append(tag)

    def handle_endtag(self, tag):
        if self.blocked and tag == self.blocked[-1]:
            self.blocked.pop()

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(data)


def _plain(value, limit, required=False):
    if not isinstance(value, str):
        raise ValueError("线索文字必须是字符串")
    parser = _Text()
    parser.feed(value[:16_384])
    parser.close()
    text = unicodedata.normalize("NFC", " ".join(parser.parts))
    safe = "".join(c if c.isspace() or not unicodedata.category(c).startswith("C") else " " for c in text)
    clean = " ".join(safe.split())[:limit].strip()
    if required and not clean:
        raise ValueError("缺少来源名或标题")
    return clean


def _published(value):
    # 保留来源标示的自然日。没有公开日期时绝不用采集日填补。
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > 100:
        raise ValueError("无效资料日")
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):
        day = datetime.strptime(value, "%Y%m%d")
    elif re.match(r"^\d{4}-\d{2}-\d{2}", value):
        day = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    else:
        day = parsedate_to_datetime(value)
    return day.date().isoformat().replace("-", "")


def normalize_item(item):
    """离线 JSON 与订阅条目共用的白名单。外来条目不能指定评级、批准状态或规则。"""
    if not isinstance(item, dict) or item.get("kind", "web") not in KINDS:
        raise ValueError("线索来源类型错误")
    url = _url(item.get("url"))
    return dict(kind=item.get("kind", "web"), title=_plain(item.get("title"), 300, True), url=url,
                summary=_plain(item.get("summary", ""), 800), published=_published(item.get("published")),
                origin=_plain(item.get("origin", urlsplit(url).hostname), 100, True))

def _search(source, limit):
    query = source["query"]
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 250:
        raise ValueError("检索词缺失或过长")
    provider = source.get("provider", "bing")
    if provider == "bing":
        return "https://www.bing.com/search?" + urlencode(dict(q=query, format="rss", count=limit))
    if provider == "google_news":
        return "https://news.google.com/rss/search?" + urlencode(
            dict(q=query, hl="zh-CN", gl="CN", ceid="CN:zh-Hans"))
    raise ValueError("不支持该搜索服务")


def _tag(element):
    return element.tag.rsplit("}", 1)[-1].lower()


def _entries(raw):
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_BYTES:
        raise ValueError("订阅为空或超长")
    text = raw.decode("utf-8-sig")
    if "\0" in text or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, flags=re.I):
        raise ValueError("不支持包含 DTD 或异常编码的订阅")
    root = ET.fromstring(text)
    if _tag(root) == "feed":
        return (n for n in root if _tag(n) == "entry")
    if _tag(root) == "rdf":
        return (n for n in root if _tag(n) == "item")
    if _tag(root) == "rss":
        channel = next((n for n in root if _tag(n) == "channel"), None)
        if channel is not None:
            return (n for n in channel if _tag(n) == "item")
    raise ValueError("响应不是 RSS 或 Atom")


def _entry(node, name, kind, base):
    fields = {}
    for child in node:
        tag = _tag(child)
        if tag == "link" and child.get("rel", "alternate") != "alternate":
            continue
        value = child.get("href") if tag == "link" else None
        value = value or " ".join(child.itertext()).strip()
        if value:
            fields.setdefault(tag, value)
    link = fields.get("link", "")
    if not link and fields.get("guid", "").startswith(("https://", "http://")):
        link = fields["guid"]
    if not link or link.startswith("#"):
        raise ValueError("缺少条目地址")
    return normalize_item(dict(kind=kind, origin=name, title=fields.get("title"), url=urljoin(base, link),
                               summary=fields.get("description") or fields.get("summary")
                               or fields.get("encoded") or fields.get("content", ""),
                               published=fields.get("pubdate") or fields.get("published") or fields.get("date")))


def discover(config, fetch=None, *, stats=None):
    """收集订阅、搜索源及可选的离线 items。一个来源异常时，其余来源仍可用。"""
    if not isinstance(config, dict):
        raise ValueError("发现配置应为对象")
    limit = config.get("limit", 20)
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("每源数量应为 1 至 100")
    for key in ("items", "feeds", "searches"):
        if not isinstance(config.get(key, []), list):
            raise ValueError(key + " 应为列表")
    if len(config.get("feeds", [])) + len(config.get("searches", [])) > 40:
        raise ValueError("单次最多检查 40 个订阅和检索源")
    if fetch is None:
        fetch = fetch_bytes
    by_url = {}
    errors = []
    for number, row in enumerate(config.get("items", []), 1):
        try:
            item = normalize_item(row)
            by_url.setdefault(item["url"], item)
        except (ValueError, TypeError, OverflowError, IndexError, AssertionError):
            errors.append(f"离线线索 {number} 格式无效")
    for key, kind in (("feeds", "rss"), ("searches", "search")):
        for number, source in enumerate(config.get(key, []), 1):
            label = f"{key} {number}"
            try:
                if not isinstance(source, dict):
                    raise ValueError("来源配置格式无效")
                label += " " + _plain(source["name"], 100, True)
                url = _url(source["url"] if kind == "rss" else _search(source, limit), download=True)
                nodes = _entries(fetch(url))
                cap = source.get("limit", limit)
                if type(cap) is not int or not 1 <= cap <= 500:
                    raise ValueError("单个来源上限需为 1 至 500")
                count = skipped = matches = 0
                for node in nodes:
                    matches += 1
                    try:
                        item = _entry(node, source["name"], kind, url)
                    except (ValueError, TypeError, OverflowError, IndexError, AssertionError):
                        skipped += 1
                        continue
                    if item["url"] not in by_url:
                        by_url[item["url"]] = item
                        count += 1
                    if count == cap:
                        break
                if stats is not None:
                    stats.append(dict(name=label, processed=matches, unique=count,
                                      skipped=skipped, capped=count==cap))
                if skipped:
                    errors.append(f"{label} 跳过 {skipped} 条缺字段、地址或日期异常的线索")
            except (OSError, HTTPException, ET.ParseError, ValueError, TypeError,
                    KeyError, IndexError, OverflowError, AssertionError) as exc:
                # 异常消息可能含私有查询参数。仅记录可核对的来源别名和错误类别。
                errors.append(f"{label} 检查失败（{type(exc).__name__}）")
    return list(by_url.values()), errors
