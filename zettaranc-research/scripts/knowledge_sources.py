"""保留两个公开上游的增量基线，分离目录变化与可供复核的资料。"""
import hashlib
import re
from urllib.parse import quote

import discovery
import upstream


def _blob(fetch, path, sha):
    if not re.fullmatch("[0-9a-f]{40}", sha) or any(x in ("", ".", "..") for x in path.split("/")):
        raise ValueError("上游路径或对象编号异常")
    # 只取固定仓库内的文本，不检出、不运行。即使 HEAD 移动也须核对 blob。
    raw = fetch("https://raw.githubusercontent.com/" + upstream.REPO + "/HEAD/" + quote(path))
    if hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() != sha:
        raise ValueError("正文版本与目录不同步")
    return raw.decode("utf-8-sig")


def _excerpt(text):
    lines = [" ".join(x.split()) for x in text.splitlines() if x.strip()]
    chosen = [x for x in lines if re.search(r"\bb[123]|成交量|买点|放量|缩量|失效|防线", x, re.I)]
    return " ".join(chosen or lines)[:800]


def sync(snapshot, offset, full=False, fetch=None):
    """目录更新与正文轮查。失败时不以不完整结果推进上游基线。"""
    capture = {}
    known = sorted(snapshot["site"])
    check = {known[i % len(known)] for i in range(offset, offset + min(12, len(known)))}
    report, candidate = upstream.scan(snapshot, full, fetch or discovery.fetch_bytes,
                                      capture=capture, revisit=check, git_fallback=fetch is None)
    fetch = fetch or discovery.fetch_bytes
    items = []
    for origin, changes in report["changes"].items():
        for change in changes:
            path, sha = change["key"], change["after"]
            if not sha or change["status"] == "目录不再列出":
                continue
            try:
                if origin == "github":
                    url = "https://github.com/" + upstream.REPO + "/blob/HEAD/" + quote(path)
                    body = _blob(fetch, path, sha)
                else:
                    url = upstream.ORIGIN + quote(path)
                    body = capture[path]
                row = discovery.normalize_item(dict(kind=origin, url=url, title=path.rstrip("/").split("/")[-1],
                         summary=_excerpt(body), origin=origin))
                row["object"] = sha
                items.append(row)
            except Exception as exc:
                report["errors"].append(f"{origin} 正文核验失败 {path}（{type(exc).__name__}）")
    if report["errors"] or not candidate:
        return items, report, snapshot, offset
    return items, report, candidate, (offset + len(check)) % max(1,len(known)) if not full else 0
