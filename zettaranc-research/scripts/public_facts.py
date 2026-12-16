"""发行人披露、基金持仓与研究假设分层。仅取固定官方站点，默认使用随版摘要。"""
import argparse
import csv
from datetime import date, datetime, timedelta
from hashlib import sha256
import html
from io import StringIO
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

from casebook import check
import quotes

DATA = Path(__file__).resolve().parents[1] / "data" / "public-facts.json"
FUND = "https://www.roundhillinvestments.com/assets/data/filepointroundhill.40ru.ru_holdings_"
SITES = {"MU.US":"investors.micron.com", "000660.KS":"news.skhynix.com",
         "AAPL.US":"www.apple.com", "DRAM.US":"www.roundhillinvestments.com"}
ISSUERS = {"MU":"MU.US","SKHY":"000660.KS","000660 KS":"000660.KS",
           "005930 KS":"005930.KS","005935 KS":"005930.KS"}
SWAPS = {"595112103":"MU.US","6450267":"000660.KS","6771720":"005930.KS"}
MONTHS = "January February March April May June July August September October November December".split()


def safe(site, url):
    address = urlsplit(url)
    check(address.scheme=="https" and address.netloc==SITES.get(site) and
          not address.query and not address.fragment and ".." not in url, "请核实披露站点")
    return url


def fetch(site, url):
    token = quotes.AUTOMATIC_LIVE.set(SITES[site])
    try:
        return quotes.fetch(safe(site, url))
    finally:
        quotes.AUTOMATIC_LIVE.reset(token)


def number(s):
    x = float(s.replace(",",""))
    check(math.isfinite(x) and abs(x) < 1e12, "披露数值异常")
    return x


def _find(pattern, text):
    row = re.search(pattern, text, re.I)
    check(row, "原始页面字段或单位改变，停止取数")
    return number(row[1])


def parse_release(site, raw, published):
    body = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw.decode("utf-8-sig"))
    text = " ".join(html.unescape(re.sub("<[^>]*>", " ", body)).split())
    d = date.fromisoformat(published)
    m = MONTHS[d.month-1]
    check(re.search(rf"\b(?:{m}|{m[:3]}\.?|Sept\.) {d.day}, {d.year}\b"
                    if d.month==9 else rf"\b(?:{m}|{m[:3]}\.?) {d.day}, {d.year}\b", text),
          "无法核对发布日期")
    if site=="000660.KS":
        check("SK hynix" in text and "KRW" in text, "韩元报表身份未核")
        # 年报页后半部分另有四季度表。只取包含比较期的季度段。
        parts = re.findall(r"Revenues? ([\d,.]+) [\d,.]+ .{1,70}?Operating Profit ([\d,.]+) "
                           r".{1,160}?Net Income ([\d,.]+) ", text)
        check(parts and re.search(r"Billion KRW",text,re.I), "缺少季度报表或单位")
        sales, profit, net = map(number, parts[-1])
        out = dict(unit="十亿韩元",revenue=sales,operating=profit,net=net)
    elif site=="MU.US":
        check("Micron Technology" in text and "in millions" in text and "GAAP" in text,
              "美光财报身份或单位未核")
        start = text.find("Revenue $ ")
        check(start>=0, "季度比较表未找到")
        table = text[start:start+540]
        out = dict(unit="百万美元",revenue=_find(r"Revenue \$ ([\d,]+) ",table),
                   gross=_find(r"Gross margin ([\d,]+) ",table),
                   operating=_find(r"Operating income ([\d,]+) ",table),
                   net=_find(r"Net income ([\d,]+) ",table),
                   diluted_eps=_find(r"Diluted earnings per share (?:\(EPS\) )?([\d.]+) ",table),
                   inventory=_find(r"Inventories ([\d,]+) ",text),
                   guidance_eps=_find(r"Diluted earnings per share \$([\d.]+) ±",text))
    elif site=="AAPL.US":
        check("Apple today announced" in text,"无法核实苹果披露")
        out = dict(unit="十亿美元",revenue=_find(r"quarterly revenue of \$([\d.]+) billion",text),
                   diluted_eps=_find(r"Diluted earnings per share was \$([\d.]+),",text))
    else:
        raise ValueError("此标的没有适配的发行人报表")
    check(out["revenue"]>0, "收入字段缺失")
    return out


def holdings(raw):
    """解析发行人权重列，股票、存托凭证和总收益互换按同一经济主体合并。"""
    rows = csv.DictReader(StringIO(raw.decode("utf-8-sig")), strict=True)
    fields = rows.fieldnames or []
    check({"Account","Date","StockTicker","SecurityName","Weightings"}<=set(fields)
          and len(fields)==len(set(fields)), "基金文件格式已变")
    seen, components, dates = set(), {}, set()
    total = 0.
    for row in rows:
        if row["Account"]!="DRAM":
            continue
        ticker, weight = row["StockTicker"], row["Weightings"]
        check(ticker and ticker not in seen and weight and weight.endswith("%"), "基金重复或缺权重")
        seen.add(ticker)
        dates.add(datetime.strptime(row["Date"],"%m/%d/%Y").date().isoformat())
        w = number(weight[:-1])
        check(abs(w)<=200, "异常权重")
        total += w
        swap = " TRS " in ticker
        code = SWAPS.get(ticker.partition(" ")[0]) if swap else ISSUERS.get(ticker)
        if code:
            marker = {"MU.US":"MICRON", "000660.KS":"HYNIX", "005930.KS":"SAMSUNG"}[code]
            check(marker in row["SecurityName"].upper(), "基金成分身份改变")
            entry = components.setdefault(code,dict(direct=0.,swap=0.))
            entry["swap" if swap else "direct"] += w
    check(len(dates)==1 and components and abs(total-100)<=max(.1,.005*len(seen)), "基金日期或合计待核")
    for values in components.values():
        values["combined"] = round(values["direct"]+values["swap"],4)
    return dict(period=dates.pop(), components=components, count=len(seen),
                selected=round(sum(v["combined"] for v in components.values()),4))


def extract(item, raw, collected):
    code = item["symbol"]
    parsed = holdings(raw) if code=="DRAM.US" else parse_release(code,raw,item["published"])
    check(parsed.get("period",item["period"])==item["period"],"持仓表内日期改变")
    return dict(item, facts=parsed, collected=collected, sha256=sha256(raw).hexdigest())


def latest_fund(day):
    # 文件名并不等于表内日期。只接收研究日或更早的记录。
    for i in range(1,6):
        url = FUND+(day-timedelta(days=i)).strftime("%m%d%Y")+".csv"
        try:
            raw = fetch("DRAM.US",url)
            data = holdings(raw)
        except (OSError, ValueError, csv.Error, KeyError, TypeError):
            continue
        if data["period"] <= str(day):
            return extract(dict(symbol="DRAM.US",period=data["period"],published=None,url=url),
                           raw,datetime.now(quotes.UTC).isoformat())
    raise ValueError("近五个文件没有合格的基金表内日期")


def visible(item,s):
    # 只有公告日期时一律到下一日才展示。只知道持仓日的文件限事后阅读。
    if item["symbol"]!=s["symbol"] or item["period"]>s["day"]:
        return False
    if item["published"] and item["published"]>=s["day"]:
        return False
    if s["strict"] and (not item["published"] or quotes.instant(item["collected"])>quotes.instant(s["at"])):
        return False
    return True


def evidence(s, online=False):
    sym = s["symbol"]
    if sym not in SITES or s["demo"]:
        return [], []
    notes = []
    rows = [i for i in json.loads(DATA.read_text("utf8")) if visible(i,s)]
    if online:
        check(not s["strict"],"历史严格采集不使用本次联网")
        try:
            if sym=="DRAM.US":
                new = latest_fund(date.fromisoformat(s["day"]))
            else:
                check(rows,"研究日前无已核发行人页面")
                item = rows[-1]
                raw = fetch(sym,item["url"])
                new = extract(item,raw,datetime.now(quotes.UTC).isoformat())
                check(new["facts"]==item["facts"],"披露值出现修订，须先复核")
            if not rows or new["period"]>=rows[-1]["period"]:
                rows = [r for r in rows if r["period"]!=new["period"]] + [new]
                notes.append("本次核对指定的发行人资料，未核实是否已有更新公告。")
        except (ValueError, OSError, csv.Error, KeyError, TypeError):
            notes.append("联网复核失败、字段变化或日期不符。仅显示已存资料，未认证为最新。")
    if not rows:
        return [], notes+["截止时缺该对象的可见披露。"]
    if not s["strict"]:
        notes.append("发行人档案供回看。实际采集时间可能更晚，不参与买点筛选或历史定仓。")
    if sym=="DRAM.US":
        notes.append("持仓日与文件名、公告日分开。首发时间未证实。所列为三家主要发行人的部分敞口。")
    latest = rows[-1]
    if (date.fromisoformat(s["day"])-date.fromisoformat(latest["period"])).days>(7 if sym=="DRAM.US" else 150):
        notes.append("资料已过期，仅供历史比较。")
    return rows[-2:], notes


def summary(rows):
    if not rows:
        return []
    conclusions = []
    for item in rows:
        v = item["facts"]
        if "components" in v:
            items = [f"{k} 直接 {x['direct']:.2f}% 加互换 {x['swap']:.2f}% = {x['combined']:.2f}%"
                     for k,x in v["components"].items()]
            line = "，".join(items)+f"。所列合计 {v['selected']:.2f}%，其他成分和现金另核。"
        else:
            line = f"季度收入 {v['revenue']:,.2f} {v['unit']}"
            if "operating" in v:
                line += f"，营业利润率 {v['operating']/v['revenue']*100:.2f}%"
            if "inventory" in v:
                line += f"，库存账面额 {v['inventory']:,.0f} {v['unit']}"
            if "diluted_eps" in v:
                line += f"，稀释每股收益 {v['diluted_eps']:.2f} 美元"
        conclusions.append(item["period"]+" · "+line)
    if len(rows)==2 and "revenue" in rows[0]["facts"]:
        a,b = (row["facts"] for row in rows)
        diff = 100*(b["revenue"]/a["revenue"]-1)
        conclusions.append(f"两期收入变化 {diff:+.2f}%。公司合并收入不能代替某类产品的单价与出货。")
        if "guidance_eps" in a and 70 <= (date.fromisoformat(rows[1]["period"])-
                                        date.fromisoformat(rows[0]["period"])).days <= 105:
            conclusions.append(f"前次下一季 GAAP 稀释 EPS 指引中值 {a['guidance_eps']:.2f} 美元，"
                               f"本季实际差额 {b['diluted_eps']-a['guidance_eps']:+.2f} 美元。")
    return conclusions


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online",action="store_true",required=True)
    parser.add_argument("--symbol",required=True,choices=list(SITES))
    parser.add_argument("--day",type=date.fromisoformat,required=True)
    args=parser.parse_args()
    check(args.day <= datetime.now(quotes.UTC).date(),"日期不能在未来")
    items, warnings = evidence(dict(symbol=args.symbol,day=str(args.day),strict=False,demo=False),True)
    print(json.dumps(dict(rows=items,summary=summary(items),notes=warnings),ensure_ascii=False,indent=2))
