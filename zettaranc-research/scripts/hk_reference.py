"""把港交所按日证券名单转成当日股票与 ETF 单位表。不会自行替换个人资料。"""
import argparse
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import re
from xml.etree import ElementTree as ET
import zipfile

from casebook import check
import paper_lots
import quotes

URL = "https://www.hkex.com.hk/eng/services/trading/securities/securitieslists/ListOfSecurities.xlsx"


def convert(raw):
    check(len(raw) <= 8_000_000, "港交所文件过大")
    try:
        with zipfile.ZipFile(BytesIO(raw)) as book:
            key = "xl/worksheets/sheet1.xml"
            check(book.getinfo(key).file_size <= 32_000_000, "港交所列表超过读取限制")
            xml = book.read(key)
        check(b"<!" not in xml and b"\x00" not in xml, "无法确认工作表格式")
        return _convert(xml, sha256(raw).hexdigest())
    except (zipfile.BadZipFile, ET.ParseError, KeyError, RuntimeError, OSError) as exc:
        raise ValueError("请使用港交所原始 XLSX 名单") from exc


def _convert(xml, digest):
    out = StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(paper_lots.HEADER)
    day = header = None
    skipped = 0
    for _, row in ET.iterparse(BytesIO(xml)):
        if not row.tag.endswith("}row"):
            continue
        fields = {c.get("r", "").rstrip("0123456789"): c.findtext("{*}v", "")
                  for c in row if c.get("t") in ("str", "n", None)}
        row.clear()
        code = fields.get("A", "")
        if code.startswith("Updated as at "):
            check(not day, "重复资料日期")
            day = datetime.strptime(code, "Updated as at %d/%m/%Y").date().isoformat()
        elif code == "Stock Code":
            check(day and fields.get("C") == "Category" and fields.get("E") == "Board Lot",
                  "港交所表头或日期已改变")
            header = True
        elif header and (fields.get("C") == "Equity" or fields.get("D") == "Exchange Traded Funds"):
            lot = fields.get("E", "")
            if not (re.fullmatch(r"\d{5}", code) and re.fullmatch(r"[1-9]\d{0,5}|[1-9]\d{0,2},\d{3}", lot)):
                skipped += 1
                continue
            writer.writerow([f"{int(code):04d}.HK", lot.replace(",", ""), day, day, day, URL])
    records = paper_lots.parse(out.getvalue())
    return dict(day=day, csv=out.getvalue(), count=len(records), skipped=skipped,
                sha256=digest, url=URL, samples={s:r[0]["lot"] for s,r in records.items()
                                                if s in ("0700.HK", "2800.HK", "9988.HK")})


def current(confirmed):
    check(confirmed is True, "需确认访问港交所")
    token = quotes.AUTOMATIC_LIVE.set("www.hkex.com.hk")
    try:
        info = convert(quotes.fetch(URL))
    finally:
        quotes.AUTOMATIC_LIVE.reset(token)
    today = (datetime.now(quotes.UTC) + timedelta(hours=8)).date().isoformat()
    check(info["day"] == today, "港交所文件标注 "+info["day"]+"，与香港当日不一致。请另行核实适用日")
    return info


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    src = cli.add_mutually_exclusive_group(required=True)
    src.add_argument("--xlsx", type=Path)
    src.add_argument("--online", action="store_true")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    data = current(True) if args.online else convert(args.xlsx.read_bytes())
    with args.out.open("xb") as output:
        output.write(data["csv"].encode("utf8"))
    print({k:v for k,v in data.items() if k!="csv"})
