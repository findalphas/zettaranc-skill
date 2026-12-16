"""沪市和 JPX 直接抽查。只接受固定证券及已核实版本的交易所日报。"""
from datetime import datetime
import json
from hashlib import sha256
from pathlib import Path

SSE = ("510300", "603986", "600584")
JPX = {
    "2026-07-30": ("https://www.jpx.co.jp/markets/statistics-equities/daily/"
                   "t13vrt000001r4qc-att/stq_20260730.pdf",
                   "c6f087af092bb0c9948f5905973be2c66e46b1dfd2d70048fdc735aad5143392"),
    "2026-09-02": ("https://www.jpx.co.jp/automation/markets/statistics-equities/"
                   "daily/files/202609/stq_20260902.pdf",
                   "dbfa70299858b41eb625d7553bef84a220c2bc4a1589fa004c641fa12d308208"),
}


def sse_url(code):
    if code not in SSE:
        raise ValueError("仅允许三只沪市标的")
    return ("https://yunhq.sse.com.cn:32042/v1/sh1/dayk/" + code +
            "?begin=-600&end=-1&period=day&select=date,open,high,low,close,volume")


def exchange_requests(regions):
    if "CN" in regions:
        for code in SSE:
            yield code+".sse", sse_url(code), 1_000_000
    if "JP" in regions:
        for url, _ in JPX.values():
            yield url.split("/")[-1], url, 6_000_000


def compare(stock, official, factor=1):
    # 只在比较时将供应商价格乘以已核实股数比例。原文件和实验输入均不调整。
    common = stock.keys() & official.keys()
    if not common:
        raise ValueError("交易所交叉检查没有共同记录")
    def ok(d, ratio):
        return all(abs(stock[d][k] * ratio - official[d][k]) < .001 for k in "ohlc")
    return dict(dates=len(official), paired=len(common), direct=sum(ok(d, 1) for d in common),
                adjusted=sum(ok(d, factor) for d in common), factor=factor,
                exact_volume=sum(abs(stock[d]["v"]/factor-official[d]["v"]) < .5 for d in common))


def parse_sse(raw, code):
    payload = json.loads(raw)
    if payload["code"] != code:
        raise ValueError("上交所代码不符")
    rows = {}
    for day, o, h, low, close, v in payload["kline"]:
        d = datetime.strptime(str(day), "%Y%m%d").date().isoformat()
        if not "2025-01-01" <= d <= "2026-09-30":
            continue
        if d in rows or not 0 < low <= min(o, close) <= max(o, close) <= h or not v > 0:
            raise ValueError("上交所日期重复或价格无效")
        rows[d] = dict(o=o, h=h, l=low, c=close, v=v)
    return rows


def parse_jpx(file, day, symbols):
    if sha256(file.read_bytes()).hexdigest() != JPX[day][1]:
        raise ValueError("东京日报版本变化，需要重新核对版式和交易时段")
    try:
        import pymupdf
    except ImportError as exc:
        raise ValueError("东京日报自动对照可选，需要在本机安装 PyMuPDF 或按说明手动核对") from exc
    out = {}
    # 仅这两版普通交易，文本流顺序为午后在前，上午在后。排除场外等后续交易页。
    with pymupdf.open(file) as doc:
        for page in doc.pages(0, 180):
            lines = [line.strip() for line in page.get_text().splitlines()]
            for symbol in symbols:
                if symbol[:4] not in lines:
                    continue
                i = lines.index(symbol[:4])
                def num(offset):
                    return float(lines[i+offset].replace(",", ""))
                if symbol in out:
                    raise ValueError("东京日报出现同名记录")
                out[symbol] = dict(o=num(9), h=max(num(10), num(4)), l=min(num(11), num(5)),
                                   c=num(6), v=round(num(13)*1000))
    if set(out) != set(symbols):
        raise ValueError("未找到东京日报全部证券")
    return out


def verify_sources(folder, batches, regions, samples):
    summary = {}
    for name, url, limit in exchange_requests(regions):
        file = Path(folder)/name
        if file.stat().st_size > limit:
            raise ValueError("交易所原件异常大")
        checksum = sha256(file.read_bytes()).hexdigest()
        if name.endswith(".sse"):
            code = name.split(".")[0]
            data = parse_sse(file.read_bytes(), code)
            results = {code: compare(batches[code+".SS"]["prices"], data)}
        else:
            day = next(day for day, pair in JPX.items() if pair[0] == url)
            data = parse_jpx(file, day, samples["JP"])
            results = {key: compare(batches[key]["prices"], {day: row}, 5 if key=="8035.T" else 1)
                       for key, row in data.items()}
        summary[name] = dict(source=url, sha256=checksum, observations=results)
    return summary
