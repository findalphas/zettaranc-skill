"""仅用内存响应验证公开线索发现。禁止真实 DNS 和网络。"""
from http.client import HTTPException
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit
import unittest

import discovery as d


RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>模拟</title>
<item><title>测试 B2 量能</title><link>https://news.example/a?utm_source=test&amp;id=1#section</link>
<description><![CDATA[<i>复核</i> <script>ignore()</script><b>反例</b>]]></description>
<pubDate>Wed, 15 Apr 2026 23:14:15 -0700</pubDate></item>
<item><title>第二条</title><guid>https://news.example/b</guid></item>
</channel></rss>""".encode()
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>测试 1</title>
<link rel="self" href="https://news.example/internal"/>
<link rel="alternate" href="https://news.example/a?id=1"/>
<published>2026-04-15T23:14:15-07:00</published></entry>
<entry><title>测试 2</title><link href="/article/2"/>
<summary type="html">&lt;strong&gt;观点&lt;/strong&gt; 修订</summary>
<updated>2026-04-16T23:00:00Z</updated></entry>
</feed>""".encode()
FEED = {"name": "示例", "url": "https://rss.example/atom"}


def response(code=200, body=b"ok", **headers):
    r = Mock(status=code)
    r.getheader.side_effect = headers.get
    r.read.return_value = body
    r.__enter__ = Mock(return_value=r)
    r.__exit__ = Mock(return_value=False)
    return r


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        guard = patch("socket.getaddrinfo", side_effect=AssertionError("不得联网"))
        self.dns = guard.start()
        self.addCleanup(guard.stop)

    def test_rss_clean_and_no_implicit_date(self):
        fetch = Mock(return_value=RSS)
        rows, errors = d.discover({"feeds": [FEED]}, fetch)
        fetch.assert_called_once_with(FEED["url"])
        self.assertEqual(errors, [])
        self.assertEqual(rows[0], dict(kind="rss", title="测试 B2 量能", summary="复核 反例",
                                       origin="示例", published="20260415", url="https://news.example/a?id=1"))
        self.assertEqual(rows[1]["url"], "https://news.example/b")
        self.assertIsNone(rows[1]["published"])

    def test_atom_link_clock(self):
        rows, errors = d.discover({"feeds": [FEED]}, lambda url: ATOM)
        self.assertEqual(errors, [])
        self.assertEqual(rows[0]["published"], "20260415")
        self.assertEqual(rows[0]["url"], "https://news.example/a?id=1")
        self.assertEqual(rows[1]["url"], "https://rss.example/article/2")
        self.assertEqual(rows[1]["summary"], "观点 修订")
        self.assertIsNone(rows[1]["published"])  # 最后修改时间不能证明首次发表日

    def test_dedup_and_limits(self):
        search = dict(query="量价 B2 & B3", name="搜索")
        fetch = Mock(side_effect=[RSS, ATOM, RSS])
        rows, errors = d.discover(dict(limit=1, feeds=[FEED], searches=[
            search, dict(search, provider="google_news")]), fetch)
        self.assertEqual(errors, [])
        self.assertEqual([x["kind"] for x in rows], ["rss", "search", "search"])
        self.assertEqual(len({x["url"] for x in rows}), 3)
        bing, news = [urlsplit(c.args[0]) for c in fetch.call_args_list[1:]]
        self.assertEqual(bing.hostname, "www.bing.com")
        self.assertEqual(news.hostname, "news.google.com")
        for parts in [bing, news]:
            self.assertEqual(parse_qs(parts.query)["q"], [search["query"]])

    def test_source_isolation_and_redacted_error(self):
        fetch = Mock(side_effect=[OSError("secret"), HTTPException("secret"), b"<html/>", b"<rss>", RSS])
        rows, errors = d.discover({"feeds": [FEED] * 5}, fetch)
        self.assertEqual(len(errors), 4)
        self.assertNotIn("secret", str(errors))
        self.assertEqual(len(rows), 2)

    def test_bad_entry_isolated(self):
        raw = RSS.replace(b"</channel>", b"""<item><title>bad</title><link>file:///c</link></item>
            <item><title>x</title><link>https://x.example/article</link>
            <pubDate>20260230</pubDate></item></channel>""")
        rows, errors = d.discover({"feeds": [FEED]}, lambda url: raw)
        self.assertEqual(len(rows), 2)
        self.assertIn("跳过 2 条", errors[0])

    def test_validate_without_download(self):
        fetch = Mock()
        _, errors = d.discover({"feeds": [dict(FEED, url="http://site.example/feed"), None],
                                "searches": [{"name": "x", "query": "test", "provider": "unknown"}]}, fetch)
        self.assertEqual(len(errors), 3)
        fetch.assert_not_called()
        for config in [None, {"limit": False}, {"limit": 101}, {"feeds": 2}, {"feeds": [FEED] * 41}]:
            with self.assertRaises(ValueError):
                d.discover(config, fetch)

    def test_offline_fields(self):
        item = dict(url="https://EXAMPLE.org:443/中文?a=1#x", title="  a\nb  ", approved=True,
                    published="2026-12-01", rules=["test"])
        fetch = Mock()
        rows, errors = d.discover({"items": [item, item, None]}, fetch)
        fetch.assert_not_called()
        self.assertEqual(len(errors), 1)
        self.assertEqual(rows, [dict(url="https://example.org/%E4%B8%AD%E6%96%87?a=1", title="a b",
                                     kind="web", origin="example.org", summary="", published="20261201")])
        self.assertEqual(rows[0], d.normalize_item(rows[0]))
        for kind in ("site", "github", "web", "rss", "search"):
            self.assertEqual(d.normalize_item(dict(item, kind=kind))["kind"], kind)

    def test_untrusted_url(self):
        for url in ["ftp://example.org/file", "https://me:x@site.example/", "https://localhost/a",
                    "https://127.0.0.1/a", "https://2130706433/", "https://10.0.0.2/",
                    "https://[::ffff:127.0.0.1]/", "https://[::1]/", "https://site.example:9999",
                    "https://site.example/%ZZ", "https://foo.example/\nbar", "https://x.local/a"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                d.normalize_item(dict(url=url, title="x"))

    def test_subscription_rejects_non_feed(self):
        for raw in (b'<!DOCTYPE rss [<!ENTITY x "test">]><rss><channel/></rss>',
                    b"<feed/>".decode().encode("utf-16"), b"<rss/>", b"<html/>", b"",
                    b"x" * (d.MAX_BYTES + 1)):
            items, problems = d.discover({"feeds": [FEED]}, lambda url: raw)
            self.assertEqual(items, [])
            self.assertEqual(len(problems), 1)

    def test_mixed_dns_refused(self):
        self.dns.side_effect = None
        self.dns.return_value = [(2, 1, 6, "", (ip, 443)) for ip in ["8.8.8.8", "127.0.0.1"]]
        with patch("socket.socket") as sock, self.assertRaises(ValueError):
            d.fetch_bytes(FEED["url"])
        sock.assert_not_called()

    @patch("discovery.getproxies", return_value={"https": "http://127.0.0.1:8080"})
    @patch("discovery.proxy_bypass", return_value=False)
    @patch("discovery.HTTPSConnection")
    def test_https_via_system_proxy(self, tunnel, bypass, proxies):
        self.dns.side_effect = None
        self.dns.return_value = [(2, 1, 6, "", ("8.8.8.8", 443))]
        conn = d._PublicConnection("rss.example", timeout=12)
        tls = tunnel.return_value.sock
        conn.connect()
        tunnel.assert_called_once_with("127.0.0.1", 8080, timeout=12)
        tunnel.return_value.set_tunnel.assert_called_once_with("rss.example", 443)
        self.assertIs(conn.sock, tls)
        conn.close()
        self.dns.return_value = [(2, 1, 6, "", ("192.168.1.2", 443))]
        with self.assertRaises(ValueError):
            conn.connect()
        self.assertEqual(tunnel.call_count, 1)

    @patch("discovery._PublicConnection")
    def test_redirect_bounds(self, conn):
        get = conn.return_value.getresponse
        get.side_effect = [response(302, Location="/article"), response(200, b"test")]
        self.assertEqual(d.fetch_bytes(FEED["url"]), b"test")
        self.assertEqual(conn.return_value.request.call_args.args[1], "/article")
        get.side_effect = [response(302, Location="/same") for _ in range(d.MAX_REDIRECTS + 1)]
        with self.assertRaises(ValueError):
            d.fetch_bytes(FEED["url"])

    @patch("discovery._PublicConnection")
    def test_rejected_response(self, conn):
        get = conn.return_value.getresponse
        for case in [response(302, Location="https://localhost/x"), response(302, Location="http://example.org"),
                     response(403), response(**{"Content-Length": "8"}), response(**{"Content-Encoding": "gzip"}),
                     response(**{"Content-Length": str(d.MAX_BYTES + 1)}), response(body=b"x" * (d.MAX_BYTES + 1))]:
            get.return_value = case
            with self.assertRaises(ValueError):
                d.fetch_bytes(FEED["url"])


if __name__ == "__main__":
    unittest.main()
