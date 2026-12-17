"""跨证券案例库。保存逐日状态，在查询时按截点展开后续路径。"""
import argparse
import csv
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True
from engine import PROFILES, indicators, load_bars, pct, signals
from quote_identity import check_csv
from quotes import available, identity, instant, localday, MARKETS

VERSION = "2.16.5"
BOOK_VERSION = "1.4.1"  # 案例内保存了计算后的量价特征，不能混用旧边界。
SCALE = {"r5":5, "r20":12, "bias":6, "dd":8, "j":30, "ratio":.7}
BASES = ("total","split","qfq","raw")
KINDS = ("EQUITY","ETF")


def encoded(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def iso(value):
    return date.fromisoformat(value).isoformat()


def state(r):
    return dict(date=r["date"],stage=r["stage"],environment=r["env"][0],signal=r["active"],
                events=r["today"],close=r["c"],low=r["l"],high=r["h"],
                flags=[k for k in ("danger","failed","trap","s1","hot","wash","breakout","second","deep") if r[k]],
                features={k:r[k] for k in (*SCALE,"excess")},checks=r["checks"])


def load_series(entry,root,*,end=date.max, preserve_range=False):
    """普通 CSV 只核对可见行。导出须完整审计，研究锁另保留原文件的起止范围。"""
    audit = None
    if "export" in entry:
        end = date.max
        folder = root/entry["export"]
        audit = json.loads((folder/"audit.json").read_bytes())
        info = audit["series"]["stock"]
        check(not audit["blocked"],"行情导出已被阻断，请复核 "+info["symbol"])
        meta = dict(symbol=info["symbol"],kind=info["kind"],currency=info["currency"],
                    basis=audit["basis"],source=info["provider"],snapshot=audit["snapshot"],
                    observed_at=audit["observed_at"],benchmark=audit["series"]["market"]["symbol"])
        check(set(audit["series"]) in ({"stock","market"},{"stock","market","sector"}),"行情角色错误")
        paths = {k:folder/(k+".csv") for k in audit["series"]}
        if audit.get("features") or audit.get("turnover_sha256"):
            meta["observed_at"] = max(instant(meta["observed_at"]),instant(audit["at"])).isoformat()
    else:
        meta = {k:entry[k] for k in ("symbol","kind","currency","basis","source","observed_at")}
        paths = {k:root/entry[k] for k in ("stock","market","sector") if k in entry}
        if "market" in paths:
            meta["benchmark"] = entry["benchmark"]
    symbol,region,_ = identity(meta["symbol"])
    check(meta["currency"]==MARKETS[region][1],"币种不匹配")
    check(meta["kind"] in KINDS and meta["basis"] in BASES,"标的类型或价格口径错误")
    check("sector" not in paths or "market" in paths,"行业序列须配套市场基准")
    if "market" in paths:
        b,area,_ = identity(meta["benchmark"])
        check(area==region and b!=symbol,"基准应是同市场的另一证券")
        meta["benchmark"] = b
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}",entry["id"]),"需要稳定的证券 ID")
    check(isinstance(meta["source"],str) and meta["source"].strip(),"缺少来源")
    meta.update(id=entry["id"],symbol=symbol,region=region,
                observed_at=instant(meta["observed_at"]).isoformat(),
                delisted=iso(entry["delisted"]) if entry.get("delisted") else None)
    roles = dict(stock=symbol,market=meta.get("benchmark"))
    if "sector" in paths:
        label = audit["series"]["sector"]["symbol"] if audit else entry.get("sector_symbol")
        if label:
            sector,area,_ = identity(label)
            check(area==region and sector not in roles.values(),"行业参照须同市场并与证券、基准不同")
            roles["sector"] = sector
    for role, path in paths.items():
        check_csv(path.read_text("utf-8-sig"),roles.get(role),end,meta["basis"])
    bars = {k:load_bars(p,date.max if preserve_range else end) for k,p in paths.items()}
    if region == "KR":
        check(not audit and meta["basis"] != "qfq", "韩国仅支持自备 CSV，不使用腾讯前复权")
        observed = instant(meta["observed_at"])
        for d in sorted({r["date"] for seq in bars.values() for r in seq}):
            ready = available(region, date.fromisoformat(d))
            check(ready, "韩国行情包含非交易日 " + d)
            check(observed >= ready, "韩国快照采集早于日线可见时间 " + d)
    rows = bars["stock"]
    check(len(rows)>=91,meta["id"]+" 少于 91 根日线")
    check(max(x[-1]["date"] for x in bars.values() if x)<=str(localday(region,instant(meta["observed_at"]))),
          "快照采集时间早于最后一行")
    check(not meta["delisted"] or rows[-1]["date"]<=meta["delisted"],"退市日之后仍有行情")
    check(not meta["delisted"] or meta["delisted"]<=str(localday(region,instant(meta["observed_at"]))),
          "采集时尚未到退市日")
    meta["hashes"] = {k:sha(p.read_bytes()) for k,p in paths.items()}
    if audit:
        for k,items in bars.items():
            info = audit["series"][k]
            check(len(items)==info["count"] and items[0]["date"]==info["first"]
                  and items[-1]["date"]==info["last"],"导出日期或根数与审计记录不一致")
            if "csv_sha256" in audit:
                check(meta["hashes"][k]==audit["csv_sha256"][k],"导出 CSV 指纹不符")
    return meta,bars


def ingest(entry,root,profile):
    meta,bars = load_series(entry,root)
    rows,region = bars["stock"],meta["region"]
    market = indicators(bars.get("market",[]))
    check("market" not in bars or market,"基准历史不足")
    sector = indicators(bars.get("sector",[]))
    indicators(rows)
    signals(rows,market,sector,"cn" if region=="CN" else "other",profile)
    return series_item(meta, rows, market, "market" in bars)


def series_item(meta, rows, market, has_market):
    """把已完成信号计算的日线转换为案例，供当次复盘与持久库共用。"""
    points = []
    days = list(market)
    positions = {d:i for i,d in enumerate(days)}
    for i in range(90,len(rows)):
        rec = state(rows[i])
        d = rec["date"]
        pos = positions.get(d)
        rec["benchmark_close"] = market[d]["c"] if d in market else None
        rec["aligned"] = None if not has_market else bool(
            pos is not None and pos>=20 and days[pos-20:pos+1]==[x["date"] for x in rows[i-20:i+1]])
        points.append(rec)
    return dict(meta=meta,first=rows[0]["date"],last=rows[-1]["date"],points=points)


def validate_ids(items):
    by_symbol = {}
    for ident,item in items.items():
        meta = item["meta"]
        check(ident==meta["id"],"证券 ID 不符")
        by_symbol.setdefault(meta["symbol"],[]).append(item)
    for symbol,group in by_symbol.items():
        group.sort(key=lambda x:x["first"])
        for a,b in zip(group,group[1:]):
            check(a["meta"]["delisted"] and a["meta"]["delisted"]<b["first"],
                  symbol+" 代码复用缺少旧证券退市日或存在重叠")


def read_book(path):
    raw = json.loads(Path(path).read_bytes())
    book = raw["book"]
    check(sha(encoded(book))==raw["sha256"],"案例库指纹错误")
    check(book["schema"]==1 and book["version"]==BOOK_VERSION,"案例库版本不同，请保留旧库，用原始日线在新目录重建")
    validate_ids(book["items"])
    return book


def build(manifest,out,profile="base",prior=None):
    manifest,out = Path(manifest),Path(out)
    check(profile in PROFILES,"规则口径未知")
    entries = json.loads(manifest.read_text("utf-8-sig"))
    check(isinstance(entries,list) and entries,"清单须为非空数组")
    old = read_book(prior) if prior else None
    check(not old or old["profile"]==profile,"不能跨规则合并")
    items = dict(old["items"]) if old else {}
    changed,seen = {},set()
    for entry in entries:
        key = entry["id"]
        check(key not in seen,"清单中有重复 ID")
        seen.add(key)
        fresh = ingest(entry,manifest.parent,profile)
        if key in items:
            before = items[key]
            a,b = before["meta"],fresh["meta"]
            check(all(a.get(k)==b.get(k) for k in ("symbol","kind","currency","basis","benchmark","source")),
                  "不能替换同一 ID 的身份、来源或口径")
            if before==fresh:
                continue
            check(b["observed_at"]>a["observed_at"] and fresh["first"]<=before["first"]
                  and fresh["last"]>=before["last"],"更新需使用更晚的完整快照")
            check(not a["delisted"] or a["delisted"]==b["delisted"],"不能改变已登记退市日")
            changed[key] = "更新"
        else:
            changed[key] = "新增"
        items[key] = fresh
    validate_ids(items)
    book = dict(version=BOOK_VERSION,schema=1,profile=profile,items=items)
    fingerprint = sha(encoded(book))
    raw = encoded(dict(book=book,sha256=fingerprint))
    if out.exists():
        check(out.read_bytes()==raw,"不覆盖旧库，请选择新文件")
    else:
        out.parent.mkdir(parents=True,exist_ok=True)
        with out.open("xb") as f:
            f.write(raw)
    return dict(sha256=fingerprint,profile=profile,changes=changed,securities=len(items),
                cases=sum(len(item["points"]) for item in items.values()))


def distance(query,point):
    """只接收两个截面，不访问后续窗口。"""
    a,b = query["features"],point["features"]
    if any(a[k] is None or b[k] is None for k in SCALE):
        return None
    diff = {k:abs(a[k]-b[k])/v for k,v in SCALE.items()}
    penalties = {}
    for k,weight in (("stage",.25),("environment",.25),("signal",.35)):
        x,y = query[k],point[k]
        if k=="signal":
            x,y = (x or {}).get("step"),(y or {}).get("step")
        if x!=y:
            penalties[k] = weight
    score = sum(min(3,x) for x in diff.values())/len(diff)+sum(penalties.values())
    return round(score,7),max(diff,key=diff.get),penalties


def visible_window(points, i, until):
    """锚点之后最多二十根，停牌或截点前缺报时止于最后可见报价。"""
    return [x for x in points[i+1:i+21] if x["date"]<=until]


def outcome(points,i,until,retired):
    base = points[i]
    path = visible_window(points,i,until)
    n = len(path)
    c = base["close"]
    returns = {str(h):round(pct(path[h-1]["close"],c),3) if h<=n else None for h in (5,10,20)}
    events = [e for x in path for e in x["events"]]
    # 第一条失效或到期结束原序列，后续再入不得改写原事件。
    end = next((e for e in events if e["event"].endswith(("失效","到期"))),None) if base["signal"] else None
    status = "未触发" if not base["signal"] else "未见终止"
    if not base["signal"] and base["events"]:
        status = "当日终止"
    if end:
        status = "失效" if end["event"].endswith("失效") else "到期"
    quality = "完整" if n==20 else "退市截尾" if retired else "观察中"
    aligned = all(x["aligned"] for x in [base]+path)
    relative = None
    if n==20 and aligned:
        relative = round(pct(path[-1]["close"],c)-pct(path[-1]["benchmark_close"],base["benchmark_close"]),3)
    return dict(status=status,terminal=end,window=quality,bars=n,through=path[-1]["date"] if n else base["date"],
                alignment="缺基准" if base["aligned"] is None else "对齐" if aligned else "日历有缺口",
                returns=returns,excess20=relative,events=events,
                max_change=round(pct(max(x["high"] for x in path),c),3) if n else None,
                min_change=round(pct(min(x["low"] for x in path),c),3) if n else None,
                path=[dict(date=x["date"],change=round(pct(x["close"],c),3),stage=x["stage"],
                           step=(x["signal"] or {}).get("step")) for x in path])


def search(book,query,symbol,kind,basis,profile="base",limit=5,strict_at=None,independent=False,exclude_id=None):
    check(book.get("version", BOOK_VERSION)==BOOK_VERSION,"案例库版本不同，请保留旧库并另行重建")
    check(profile==book["profile"],"案例库与当前规则版本不匹配")
    check(1<=limit<=30,"案例数量应在 1 到 30 之间")
    check(kind in KINDS and basis in BASES,"须明确标的类别与价格口径")
    ticker,area,_ = identity(symbol)
    until = iso(query["date"])
    if strict_at:
        check(str(localday(area,instant(strict_at)))>=until,"案例可见时间早于查询行情日")
    excluded,ranked = {},[]
    for key,item in sorted(book["items"].items()):
        info = item["meta"]
        if key==exclude_id or ticker==info["symbol"]:
            reason = "同一证券或同代码"
        elif (area,kind,basis)!=(info["region"],info["kind"],info["basis"]):
            reason = "市场、类型或价格口径不同"
        elif strict_at and instant(info["observed_at"])>instant(strict_at):
            reason = "截点后采集"
        else:
            reason = None
        if reason:
            excluded[reason] = excluded.get(reason,0)+1
            continue
        for i,point in enumerate(item["points"]):
            if point["date"]>=until:
                break
            if point["aligned"] is False:
                continue
            match = distance(query,point)
            if match:
                ranked.append((match[0],key,point["date"],i,match[1],match[2]))
    ranked.sort()
    occupied,chosen,controls = [],[],{}
    def materialize(candidate):
        score,key,day,i,feature,penalties = candidate
        item = book["items"][key]
        meta,points = item["meta"],item["points"]
        ended = meta["delisted"] if meta["delisted"] and meta["delisted"]<=until else None
        future = outcome(points,i,until,ended)
        return dict(id=key,symbol=meta["symbol"],date=day,distance=score,
                    difference=dict(feature=feature,query=query["features"][feature],
                                    case=points[i]["features"][feature],mismatches=list(penalties)),
                    source=meta["source"],observed_at=meta["observed_at"],basis=basis,
                    benchmark=meta.get("benchmark"),snapshot=meta.get("snapshot"),hashes=meta["hashes"],
                    delisted=ended,state=points[i],outcome=future)
    def overlaps(entry):
        _,key,d,i,*_ = entry
        points = book["items"][key]["points"]
        path = visible_window(points,i,until)
        end = path[-1]["date"] if path else d
        return any((independent or key==k) and d<=b and a<=end for k,a,b in occupied)
    def reserve(row):
        occupied.append((row["id"],row["date"],row["outcome"]["through"]))
    # 先挑不同证券，再允许同一证券的独立区间。排序和入选不使用结果。
    for unique in (True,False):
        for cand in ranked:
            if len(chosen)==limit:
                break
            if unique and any(row["id"]==cand[1] for row in chosen):
                continue
            if not overlaps(cand):
                picked = materialize(cand)
                chosen.append(picked)
                reserve(picked)
    # 额外对照按结果筛选，不能并入近邻统计。
    for cand in ranked:
        if len(controls)==5:
            break
        if overlaps(cand):
            continue
        row = materialize(cand)
        x = row["outcome"]
        for label,ok in (("退市截尾",x["window"]=="退市截尾"),("信号失效",x["status"]=="失效"),
                         ("后续上涨",x["returns"]["20"] is not None and x["returns"]["20"]>0 and row["state"]["signal"] is not None),
                         ("未触发",x["status"]=="未触发" and x["bars"]==20),
                         ("后续下跌",x["returns"]["20"] is not None and x["returns"]["20"]<0)):
            if label not in controls and ok:
                controls[label] = row
                reserve(row)
                break
    return dict(profile=profile,as_of=until,target=ticker,kind=kind,basis=basis,eligible=len(ranked),
                candidate_ids=len({c[1] for c in ranked}),book_sha256=sha(encoded(book)),
                strict_at=strict_at,independent=independent,excluded=excluded,nearest=chosen,controls=controls)


def summary(result,prefix):
    def fmt(x): return "缺" if x is None else f"{x:+.2f}"
    lines = ["## 跨证券历史案例",
             f"截至 {result['as_of']}　{result['profile']}　{result['kind']}　{result['basis']}　"
             f"{result['candidate_ids']} 个证券身份，{result['eligible']} 个候选截面。 [口径与边界]({prefix}references/casebook.md)",
             "已跨证券排除日期重叠。" if result["independent"] else "同一证券的窗口不重叠。不同证券可能共享市场冲击，不能视作独立样本。",
             "按实际采集时刻限制入库快照。" if result["strict_at"] else "按已知日线回算，后采集快照可能含修订。",
             "额外对照按结果或状态选择，不能参与胜率计算。案例库指纹 "+result["book_sha256"][:16]]
    if result["excluded"]:
        lines.append("排除的证券　"+"，".join(f"{k} {v}" for k,v in result["excluded"].items()))
    if not result["nearest"]:
        lines.append("无符合条件的跨证券样本，保留空结果。")
        return lines
    table = ["|组别|证券 / ID|观察至截止|距离|阶段 / 信号|原序列 / 路径|5 / 10 / 20 根变化 %|20 根超额百分点|",
             "|---|---|---|---:|---|---|---:|---:|"]
    details = []
    labels = [("近邻",r) for r in result["nearest"]]+list(result["controls"].items())
    for label,row in labels:
        x,s,d = row["outcome"],row["state"],row["difference"]
        changes = " / ".join(fmt(x["returns"][k]) for k in ("5","10","20"))
        table.append(f"|{label}|{row['symbol']} / {row['id']}|{row['date']} 至 {x['through']}|"
                     f"{row['distance']:.3f}|{s['stage']} / {(s['signal'] or {}).get('type','无')}|"
                     f"{x['status']} / {x['window']} {x['bars']} 根|{changes}|{fmt(x['excess20'])}|")
        end = x["terminal"]
        evidence = "，"+end["date"]+" "+end["event"] if end else ""
        if x["alignment"]!="对齐":
            evidence += "，"+x["alignment"]
        if row["delisted"]:
            evidence += "，已登记退市日 "+row["delisted"]
        details.append(f"- {row['id']} {row['date']}　最大差异 {d['feature']}（本次 {d['query']:.3f}，"
                       f"样本 {d['case']:.3f}），状态差异 {', '.join(d['mismatches']) or '无'}{evidence}。"
                       f"来源 {row['source']}，采集 {row['observed_at']}，指纹 {row['hashes']['stock'][:12]}。")
    lines.extend(["\n".join(table),"\n".join(details),
                  "结果按后续实际交易行计算。未触发指当日既无在途信号也无终止事件。退市和观察不足不填零，信号失效与价格下跌分别记录。"])
    absent = [k for k in ("信号失效","未触发","退市截尾","后续上涨","后续下跌") if k not in result["controls"]]
    if absent:
        lines.append("没有额外独立对照的类别　"+"、".join(absent)+"。主近邻内可能已有同类路径。")
    return lines


def demo(out,profile):
    """构造可重跑的正反路径，不分发实际行情。"""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sample = Path(__file__).resolve().parents[1]/"data/synthetic.csv"
        with sample.open(encoding="utf8") as f:
            fields,*rows = csv.reader(f)
        entries = []
        for ident,symbol,year,move in [("rise","ALFA",2024,.13),("fall","BETA",2024,-.09),
                                      ("quiet","GAMA",2024,0),("old","REUSE",2022,None),
                                      ("new","REUSE",2025,.08),("shock","DELTA",2025,-.16),
                                      ("flat","EPSLN",2025,.01)]:
            path = root/(ident+".csv")
            d = date(year,1,8)
            with path.open("w",encoding="utf8",newline="") as f:
                w = csv.writer(f)
                w.writerow(fields)
                for i in range(115 if move is None else 140):
                    if (i<113 and ident!="quiet") or move is None:
                        row = [str(d)]+rows[i][1:]
                    else:
                        opening = 10 if ident=="quiet" else 11.26+(i-113)*move
                        close = opening+move
                        row = [str(d),opening,max(opening,close)+.05,min(opening,close)-.05,close,60,5,10,9]
                    w.writerow(row)
                    last = str(d)
                    d += timedelta(days=3 if d.weekday()==4 else 1)
            entries.append(dict(id=ident,symbol=symbol+".US",kind="EQUITY",basis="raw",currency="USD",
                                source="人工模拟",stock=path.name,observed_at=last+"T23:00:00Z",
                                delisted=last if move is None else None))
        manifest = root/"manifest.json"
        manifest.write_bytes(encoded(entries))
        return build(manifest,out,profile)


def options(p):
    p.add_argument("--casebook",type=Path,help="跨证券案例库文件")
    p.add_argument("--case-limit",type=int,default=5,help="主近邻数量 1 至 30")
    p.add_argument("--independent-dates",action="store_true",help="跨证券也排除日期重叠")
    p.add_argument("--exclude-id",help="排除同一证券的永久 ID")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    subs = p.add_subparsers(dest="command",required=True)
    for command in ("build","demo"):
        cmd = subs.add_parser(command)
        if command=="build":
            cmd.add_argument("manifest",type=Path)
            cmd.add_argument("--prior",type=Path)
        cmd.add_argument("--out",type=Path,required=True)
        cmd.add_argument("--profile",choices=PROFILES,default="base")
    inspect = subs.add_parser("inspect")
    inspect.add_argument("book",type=Path)
    inspect.add_argument("--id",required=True)
    inspect.add_argument("--day",required=True,type=date.fromisoformat)
    inspect.add_argument("--as-of",required=True,type=date.fromisoformat)
    args = p.parse_args()
    try:
        if args.command=="demo":
            result = demo(args.out,args.profile)
        elif args.command=="build":
            result = build(args.manifest,args.out,args.profile,args.prior)
        else:
            book = read_book(args.book)
            item = book["items"][args.id]
            check(args.day<=args.as_of,"观察日不能晚于截止日")
            points = item["points"]
            i = next((n for n,r in enumerate(points) if r["date"]==str(args.day)),None)
            check(i is not None,"该日没有可用状态")
            meta = dict(item["meta"])
            if meta["delisted"] and meta["delisted"]>str(args.as_of):
                meta["delisted"] = None
            result = dict(profile=book["profile"],meta=meta,state=points[i],
                          outcome=outcome(points,i,str(args.as_of),meta["delisted"]))
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,KeyError,TypeError,OSError,IndexError) as exc:
        p.error(str(exc))


if __name__=="__main__":
    main()
