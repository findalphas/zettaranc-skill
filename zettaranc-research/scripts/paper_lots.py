"""香港交易单位的本机证据表。只读已确认的资料，绝不自动沿用过期股数。"""
import csv
from datetime import date
from hashlib import sha256
import io
import os
import re
import tempfile
from urllib.parse import urlsplit

from journal_store import _same
from paper_store import check, ledger, writing, _inspect
import quotes

HEADER = ["symbol", "lot", "since", "until", "known_on", "source"]
LIMIT = 4 * 1024 * 1024


def parse(text):
    check(isinstance(text, str) and len(text.encode()) <= LIMIT, "每手股数 CSV 请使用不超过 4 MiB 的 UTF-8 文件")
    rows = {}
    try:
        reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
        check(next(reader, None) == HEADER, "每手股数表头应为 "+",".join(HEADER))
        for line in reader:
            check(len(line) == len(HEADER), "交易单位资料列数错误")
            code, lot, since, until, known, source = [v.strip() for v in line]
            symbol, market, _ = quotes.identity(code)
            check(market == "HK" and int(symbol[:-3]) > 0 and re.fullmatch("[1-9][0-9]{0,6}", lot)
                  and int(lot) <= 1000000, "仅支持港股正整数交易单位")
            for day in (since, until, known):
                check(date.fromisoformat(day).isoformat() == day, "交易单位日期应为 YYYY-MM-DD")
            check(max(since, known) <= until, "交易单位无有效且已可知的日期")
            link = urlsplit(source)
            check(link.scheme == "https" and link.netloc in ("www.hkex.com.hk", "www.hkexnews.hk",
                  "www1.hkexnews.hk", "www2.hkexnews.hk", "www3.hkexnews.hk")
                  and link.path.strip("/") and len(source) <= 512 and "\\" not in source
                  and not link.query and not link.fragment
                  and all(c.isprintable() and not c.isspace() for c in source),
                  "请使用港交所或披露易的 HTTPS 资料直链，不含查询参数")
            rows.setdefault(symbol, []).append(dict(lot=int(lot), since=since, until=until,
                                                     known_on=known, source=source))
    except csv.Error as exc:
        raise ValueError("交易单位 CSV 格式异常") from exc
    check(rows, "每手股数表不能为空")
    for series in rows.values():
        series.sort(key=lambda v:v["since"])
        check(all(a["until"] < b["since"] for a, b in zip(series, series[1:])),
              "同一证券的交易单位日期范围不能重叠")
    return rows


def save(folder, text, confirmed):
    check(confirmed is True, "请核实来源、日期及股数后确认整表替换")
    table = parse(text)
    raw = text.encode()
    path = ledger(folder)
    dest = path.with_name("hk-lots.csv")
    with writing(path):
        _inspect(dest)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            try:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                f.close()
                os.unlink(f.name)
                raise
        try:
            _inspect(dest)
            os.replace(f.name, dest)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)
    return dict(count=sum(map(len, table.values())), sha256=sha256(raw).hexdigest())


def load(folder):
    path = ledger(folder).with_name("hk-lots.csv")
    info = _inspect(path)
    if not info:
        return {}, ""
    check(info.st_size <= LIMIT, "每手股数表超过 4 MiB")
    with path.open("rb") as stream:
        _same(info, os.fstat(stream.fileno()))
        raw = stream.read(LIMIT + 1)
    _same(info, _inspect(path))
    return parse(raw.decode("utf8")), sha256(raw).hexdigest()


def resolve(table, symbol, day):
    rows, digest = table
    for item in rows.get(symbol, ()):
        if max(item["since"], item["known_on"]) <= day <= item["until"]:
            return dict(item, sha256=digest)
    return None
