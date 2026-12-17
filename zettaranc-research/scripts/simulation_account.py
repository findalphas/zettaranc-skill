"""连续模拟账户。本机读写只在明确确认后执行，主动计划或已授权的收盘任务共用引擎。"""
import argparse
import csv
from datetime import datetime, timezone
from decimal import localcontext
import io
import json
import os
from pathlib import Path
import tempfile

from casebook import VERSION
from journal_store import check_id
import paper
import paper_lots
import paper_store as store
from paper_store import check, _inspect
from paper_engine import halted, halted_on_decision, has_signal
from portfolio import unique
from quotes import digest, instant
import simulation_calendar as clock
import simulation_engine as sim

ROOT=Path(__file__).resolve().parents[2]
DATA="local"
SAMPLE_CFG=dict(market="US",cash=10000,risk=4,cap=40,sector_cap=60,reserve=10,
                fee=5,minimum=0,slip=5,tax=0,days=0,benchmark="MKT.US",basis="raw")


def sample():
    out=[]
    def add(n,kind,s="",**kwargs):
        row=dict(date="2026-06-%02d"%n,kind=kind,**kwargs)
        if s:
            row.update(symbol=s+".US")
        out.append(row)
    for d,b,a,c in [(8,100,20,10),(9,101,21,10),(10,102,19,11),(11,101,20,5.5),(12,99,21,5)]:
        add(d,"bar","MKT",open=b,close=b,flag="open")
        add(d,"bar","ALF",open=19.2 if d==11 else a,close=a,flag="open")
        add(d,"bar","BET",open=c,close=c,flag="open")
    add(8,"buy","ALF",qty=100,stop=19,sector="算力",note="模拟判断甲")
    add(8,"buy","BET",qty=200,stop=9,sector="存储",note="模拟判断乙")
    add(9,"cash",amount=500)
    add(10,"dividend","BET",amount=0.1,pay="2026-06-12")
    add(10,"cash",amount=-300)
    add(11,"split","BET",ratio=2)
    add(11,"sell","BET",qty=200)
    return sorted(out,key=lambda x:x["date"])


def csv_sample():
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames=sim.HEADER.split(","),lineterminator="\n")
    w.writeheader()
    w.writerows(sample())
    return out.getvalue()


def path(root,uid,auth=False):
    folder=Path(root)/("private" if auth else DATA)/"sim215"/check_id(uid)
    p=store.ledger(folder)
    return p.with_name("approval.json") if auth else p


def accounts(root):
    base=store.ledger(Path(root)/DATA/"sim215").parent
    names=[]
    if _inspect(base,True):
        for d in sorted(base.iterdir()):
            try:
                if _inspect(path(root,d.name)):
                    names.append(d.name)
            except ValueError:
                continue
    return names


def auto_status(root,uid,chain):
    p=path(root,uid,True)
    info=_inspect(p)
    if info is None:
        return False
    check(info.st_size<=128,"连续账户授权损坏")
    return p.read_bytes()==(sim.SCHEMA+":"+chain[0]["sha256"]).encode()


def approval(root,uid,chain,enabled):
    check(type(enabled) is bool,"请指定授权状态")
    p=path(root,uid,True)
    with store.writing(p):
        _inspect(p)
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write((sim.SCHEMA+":"+chain[0]["sha256"]).encode() if enabled else b"off")
            f.flush()
            os.fsync(f.fileno())
        try:
            os.replace(tmp,p)
        finally:
            tmp.unlink(missing_ok=True)


def link_of(p,cost_bps=0):
    limits=None
    if p.get("allowance"):
        limits={k:p["allowance"][k] for k in ("planned","budget","allocation")}
        limits["cost_bps"]=cost_bps
    return dict(id=digest(p),limits=limits,**{k:p.get(k) for k in ("date","symbol","market","channel","source","rule_version",
                "mode","registered","basis","signal","reason","passed","lot","stop","close","benchmark","sector")})


def decision_source(root, *, with_prices=False):
    chain=store.read(store.ledger(Path(root)/"local"/"paper"))
    plans,prices=paper._state(chain)
    fee=chain[0]["payload"]["config"]["cost_bps"] if chain else 0
    source={digest(p):p for p in plans.values()},fee
    return (*source,prices) if with_prices else source


def decisions(root):
    return decision_source(root)[0]


def linked(p,book,cost_bps=0,*,close_halted=False):
    cfg=book.cfg
    link=link_of(p,cost_bps)
    s=p["symbol"]
    check(p["market"]==book.m and (not p.get("basis") or p["basis"]==cfg["basis"]),"原判断的市场或复权口径不一致")
    if cfg["forward"]:
        check(p["mode"]==paper.FORWARD,"补录判断不能转为前瞻计划")
    r=dict(kind="watch",symbol=s,date=p["date"],link=link)
    if close_halted or p.get("close_halted") or (book.day==p["date"] and halted(book.bars.get(s))):
        return dict(r,note="判断日收盘停牌，仅留痕")
    why=p["reason"] if not p["passed"] else ""
    qty=None
    if p.get("allowance"):
        qty=p["allowance"]["planned"]
        if not qty:
            why=p["allowance"].get("block") or "原个人新增额度不足"
    if not p.get("basis") or not p.get("lot") or not p["stop"] or not p["close"] or p["stop"]>=p["close"]:
        why=why or "原判断缺价格口径、交易单位或有效防线"
    if not has_signal(p["signal"],record=p) or p["environment"] in ("","未知","防守","待核","缺失"):
        why=why or "原判断缺买点或缺环境支持"
    if not p["passed"] or why:
        r["note"]=(why or "原判断未通过")[:512]
        return r
    r.update(kind="buy",stop=p["stop"],lot=p["lot"],sector=p["sector"] or "未分类",
             note=p["signal"]+" · "+p["channel"],unit=p.get("lot_source","原判断"))
    if qty is not None:
        r["qty"]=qty
    return r


def prepare(root,book,obj):
    raw=obj.get("rows",[])
    check(isinstance(raw,list),"操作请用记录数组")
    rows=[dict(r) if isinstance(r,dict) else r for r in raw]
    if obj.get("csv"):
        rows+=sim.table(obj["csv"])
    for part in obj.get("bars",[]):
        code=clock.symbol(book.m,part["symbol"])
        first=clock.paper._day(obj["from"]) if obj.get("from") else None
        last=clock.paper._day(obj["through"]) if obj.get("through") else None
        rows.extend(sim.table(part["csv"],code,start=first,end=last))
    check(all(isinstance(x,dict) and not ({"link","unit"}&set(x)) for x in rows),
          "请通过本机原判断入口关联，不能手填凭证")
    if book.m=="HK":
        table=paper_lots.load(Path(root)/"local"/"paper")
        for r in rows:
            if r.get("kind") in ("buy","seed"):
                item=paper_lots.resolve(table,clock.symbol("HK",r["symbol"]),str(clock.paper._day(r["date"])))
                if item:
                    check("lot" not in r or sim.unit("HK",r)==item["lot"],"每手股数与已核表不符")
                    r.update(lot=item["lot"],unit=item)
                else:
                    r["unit"]="个人手填，未核验交易所表"
    keys=obj.get("decisions",[])
    if keys:
        plans,cost_bps,prices=decision_source(root,with_prices=True)
        check(isinstance(keys,list) and set(keys)<=plans.keys(),"请重新选择原判断")
        for key in keys:
            p=plans[key]
            rows.append(linked(p,book,cost_bps,close_halted=halted_on_decision(p,prices)))
    return rows


def _calendar_additions(book,text):
    additions=clock.custom(book.m,text)
    for year in additions:
        check(year not in book.calendars and (not book.day or year>book.day[:4]),
              "会话表不可覆盖已使用或已封存的年份")
    return additions


def from_cache(root,book,obj):
    """只读本地批次。证券日历和观察时点判定与全球数据页一致。"""
    import company_store as catalog
    import company_model as model
    check(book.cfg["basis"]=="split","本机全球资料按拆股调整使用，请选择相同口径的账户")
    keys=obj["symbols"]
    check(isinstance(keys,list) and 0<len(keys)<=100,"请指定 1 至 100 个本机代码")
    symbols=[clock.symbol(book.m,k) for k in keys]
    check(len(set(symbols))==len(symbols),"本机代码重复")
    start=str(clock.paper._day(obj.get("from")))
    end=str(clock.paper._day(obj.get("through")))
    check(start<=end,"本机日线起止日期倒置")
    records=[]
    refs=[]
    bench=book.cfg["benchmark"]
    # 预览时也要看到与行情同时提交的补表。只有正式处理事件时才写入账本。
    calendar={**book.calendars,**_calendar_additions(book,obj.get("calendar",""))}
    for s in symbols:
        identity=catalog.identify(s)
        doc=catalog.find(root,identity,end)
        sources=[("quotes",s)]
        if bench and bench==doc["benchmark"] and bench not in symbols and not refs:
            sources.append(("market",bench))
        for key,code in sources:
            feed=doc["data"].get(key)
            check(feed,"批次缺日线 "+code)
            rows=model.bars(doc,key,end,calendar)
            lo=[r for r in rows if start<=r["date"]]
            check(lo and lo[0]["date"]==start and lo[-1]["date"]==end,
                  "选择范围的首尾交易日必须有已收盘日线 "+code)
            if book.day and code in book.bars and book.bars[code].get("c"):
                old=book.bars[code]["c"]
                past=[r["close"] for r in rows if r["date"]==book.day]
                check(past and abs(sim.D(str(past[0]))-old)<=old*sim.D("0.0000001"),
                      code+" 重叠日拆股历史已修订或缺失，请核对口径并另建账户")
            actions=[a for a in feed.get("actions",[]) if start<=a["day"]<=end]
            if book.day:
                check(not any(a["kind"]=="splits" and a["day"]>book.day for a in actions),
                      code+" 批次跨拆合股，不能直接拼接，请重建同口径的回放")
            source=doc["sources"][key]
            refs.append(dict(symbol=code,digest=catalog.digest(doc),rows=len(lo),
                             url=source["url"],received=source["received"],sha256=source["sha256"],
                             actions=actions,first=start,last=end))
            records.extend(dict(row,kind="bar",symbol=code) for row in lo)
    return records,refs


def event(rows,source,calendar="",config=None,imported=None):
    return dict(schema=sim.SCHEMA,version=VERSION,source=sim.label(source,"数据来源"),
                rows=rows,calendar=calendar,config=config,imported=imported)


def process(book,payload,stamp):
    schema=payload["schema"]
    check(schema in sim.SCHEMAS,"账户协议不匹配")
    if book is None:
        book=sim.Account(payload["config"])
    else:
        check(payload["config"] is None and payload["imported"] is None,"不得重置参数或重写历史")
        check(sim.SCHEMAS.index(schema)>=sim.SCHEMAS.index(book.schema),"升级后的账户不能切回旧规则")
    book.schema=schema
    book.legacy=schema==sim.LEGACY_SCHEMA
    if payload.get("calendar"):
        book.calendars.update(_calendar_additions(book,payload["calendar"]))
    if payload.get("parts"):
        check(payload["imported"] and not book.cfg["forward"],"外部导入仅供补录")
        previous=0
        for part in payload["parts"]:
            method=part.get("schema",schema)
            check(method in sim.SCHEMAS,"恢复批次协议不匹配")
            level=sim.SCHEMAS.index(method)
            check(previous<=level<=sim.SCHEMAS.index(schema),"备份中途回退协议")
            previous=level
            book.schema=method
            book.legacy=method==sim.LEGACY_SCHEMA
            book.batch(part["rows"],stamp,"备份重演")
            if part.get("references"):
                book.sealed[-1]["references"]=part["references"]
        book.schema=schema
        book.legacy=schema==sim.LEGACY_SCHEMA
    if payload["rows"]:
        check(isinstance(payload["rows"],list),"输入无效")
        book.batch(payload["rows"],stamp,payload["source"])
        if payload.get("references"):
            book.sealed[-1]["references"]=payload["references"]
    return book


def state_hash(book):
    # 封存影响下一步撮合的状态，更新算法后若重算不一致必须更换实验。
    state=[book.day,book.cash,book.lots,book.pending,book.div_due,
           book.curve[-1:] or [],book.realized,book.fees,len(book.fills)]
    if not book.legacy:
        state.extend([book.volume,book.benchmark_base,book.benchmark_units,book.benchmark_income,
                      book.observe,book.bars,sorted(book.deferred),book.unit,book.high,book.dd,
                      book.benchmark_last,book.benchmark_block,book.benchmark_checked])
    return digest(sim.public(state))


def evaluate(chain,now):
    check(chain,"未找到连续账户")
    book=None
    for entry in chain:
        payload=entry["payload"]
        stamp=instant(entry["recorded"])
        check(stamp<=now,"账本登记时刻晚于当前时间，请检查时钟")
        book=process(book,payload,stamp)
        check(state_hash(book)==payload["effect"],"重算结果与封存状态不符，请核对规则及年表版本")
    return book


def append(chain,book,payload,stamp):
    b=process(book,payload,stamp)
    return store.extend(chain,dict(payload,effect=state_hash(b)),stamp),b


def markdown(r):
    def show(n):
        return "待核" if n is None else f"{n:,.3f}"
    title="教学演练" if r["demo"] else ("前瞻登记" if r["config"]["forward"] else "补录重演")
    lines=[f"# 连续模拟账户 · {r['id']} · {title}", "",
           f"{r['day'] or '尚未推进'} · {r['currency']} · {r['config']['basis']} · V{r['version']}",
           f"账户净值 {show(r['nav'])}，净投入 {show(r['net_in'])}，损益 {show(r['pnl'])}，现金 {show(r['cash'])}。",
           f"时间加权变化 {show(r['change'])}% ，最大回撤 {show(r['dd'])}% ，相对基准 {show(r['excess'])} 个百分点。",
           f"成交 {len(r['fills'])} 笔，缺状态假定成交 {r['assumed']} 笔。未补齐交易日 {len(r['late'])} 个。",
           "仅供模拟。按上日收盘计划、次开盘执行，缺行情时停在最后可核日期。", "",
           "## 持仓", "", "|代码|数量|标记价|防线|浮动损益|风险|","|---|---:|---:|---:|---:|---:|"]
    for x in r["positions"]:
        lines.append("|{symbol}|{qty}|{mark:.4f}|{stop:.4f}|{gain:.3f}|{risk:.3f}|".format(**x))
    lines+=["","## 订单","","|编号|登记日|证券|方向|计划|模拟成交|状态|","|---:|---|---|---|---:|---:|---|"]
    for x in r["orders"]:
        lines.append("|{id}|{date}|{symbol}|{side}|{qty}|{filled}|{state}|".format(**x))
    lines+=["","## 每日净值","","|日期|现金|净值|出入金|累计变化 %|回撤 %|","|---|---:|---:|---:|---:|---:|"]
    for x in r["curve"]:
        lines.append("|{date}|{cash:.3f}|{nav:.3f}|{flow:.3f}|{change:.4f}|{drawdown:.4f}|".format(**x))
    lines+=sim.limits.audit_lines(r,show)
    return "\n".join(lines+["", "账户链头 `"+r["head"]+"`",""])


def describe(uid,book,chain,now,demo=False):
    report=book.report(now)
    result=sim.public(dict(report,id=uid,version=VERSION,demo=demo,head=chain[-1]["sha256"],
                           imported=chain[0]["payload"].get("imported"),recorded=chain[-1]["recorded"],
                           schema=book.schema))
    result["markdown"]=markdown(result)
    return result


def demo():
    stamp=datetime(2026,6,12,21,tzinfo=timezone.utc)
    chain,b=append([],None,event(sample(),"内置六月份模拟",config=SAMPLE_CFG),stamp)
    return describe("DEMO",b,chain,stamp,True)


def restore(obj,uid):
    """自助恢复到新账户。外部内容只允许补录，不能导入授权或前瞻资格。"""
    raw=obj["backup"]
    check(isinstance(raw,str) and len(raw)<=6000000,"请选择本工具导出的账户 JSON")
    doc=json.loads(raw,object_pairs_hook=unique)
    items=doc["events"]
    check(doc["schema"]=="sim215-backup" and items and digest(items)==doc["digest"],"备份校验失败")
    prior=[]
    for e in items:
        prior=store.extend(prior,e["payload"],instant(e["recorded"]))
        check(prior[-1]==e,"备份事件链断裂")
    rebuilt=evaluate(items,store.now())
    check(doc["id"]!=uid,"恢复时请使用与原账户不同的编号")
    calendar="date,open,available,source\n"
    for y in rebuilt.calendars.values():
        for d,(times,url) in sorted(y.items()):
            calendar+=d+","+",".join(times or ("",""))+",\""+url.replace('"','""')+"\"\n"
    cfg=dict(items[0]["payload"]["config"],forward=False)
    parts=[]
    for e in items:
        method=e["payload"]["schema"]
        for part in e["payload"].get("parts",[]):
            parts.append(dict(part,schema=part.get("schema",method)))
        if e["payload"]["rows"]:
            parts.append(dict(rows=e["payload"]["rows"],references=e["payload"].get("references",[]),
                              schema=method))
    return dict(event([],"外部备份重演",calendar if rebuilt.calendars else "",cfg,doc["digest"]),
                parts=parts)

def preview(root,uid,chain,obj,stamp):
    current=chain[-1]["sha256"] if chain else ""
    check(obj.get("head","")==current,"账户已经变化，请刷新后再试")
    if chain:
        check("config" not in obj and "backup" not in obj, "账户已存在，不允许改写")
        book=evaluate(chain,stamp)
        rows=prepare(root,book,obj)
        refs=[]
        if obj.get("symbols"):
            extra,refs=from_cache(root,book,obj)
            rows.extend(extra)
        check(rows or obj.get("calendar"),"没有新资料")
        payload=event(rows,obj.get("source","本机录入"),obj.get("calendar",""))
        if refs:
            payload["references"]=refs
    else:
        book=None
        if "backup" in obj:
            payload=restore(obj,uid)
        else:
            check("config" in obj,"新账户须指定初始设置")
            payload=event([],"建立账户",obj.get("calendar",""),obj["config"])
    token=digest([uid,current,payload])
    updated,b=append(chain,book,payload,stamp)
    return updated,b,token


def _dispatch(root,action,obj):
    check(type(obj.get("demo")) is bool,"请先选择研究模式")
    if action=="sim215.list":
        return dict(ids=[] if obj["demo"] else accounts(root), currencies=clock.CURRENCIES,
                    years=clock.years(), csv=csv_sample(), sample=SAMPLE_CFG)
    if obj["demo"]:
        check(action=="sim215.show","模拟模式不能读写个人资料")
        return demo()
    uid=check_id(obj["id"])
    p=path(root,uid)
    if action=="sim215.show":
        now=store.now()
        chain=store.read(p)
        approved=auto_status(root,uid,chain) if chain else False
        if obj.get("at"):
            then=instant(obj["at"])
            check(then<=now,"不能回看未来")
            chain=[e for e in chain if instant(e["recorded"])<=then]
            now=then
        b=evaluate(chain,now)
        return dict(describe(uid,b,chain,now),automatic=approved if not obj.get("at") else None)
    if action=="sim215.decisions":
        b=evaluate(store.read(p),store.now())
        source,cost_bps,prices=decision_source(root,with_prices=True)
        plans=[dict(link_of(x,cost_bps),close_halted=halted_on_decision(x,prices)) for x in source.values()
               if x["market"]==b.m and x.get("basis") in ("",b.cfg["basis"])
               and (not b.day or b.day<=x["date"]) and digest(x) not in b.links]
        return dict(items=sorted(plans,key=lambda x:x["date"],reverse=True))
    if action=="sim215.export":
        events=store.read(p)
        evaluate(events,store.now())
        return dict(schema="sim215-backup",id=uid,events=events,digest=digest(events))
    if action=="sim215.preview":
        stamp=store.now()
        updated,b,token=preview(root,uid,store.read(p),obj,stamp)
        return dict(describe(uid,b,updated,stamp),token=token)
    check(action in ("sim215.save","sim215.auto") and obj.get("confirmed") is True,"请核实并确认连续账户操作")
    with store.writing(p):
        chain=store.read(p)
        now=store.now()
        if action=="sim215.auto":
            check(chain and obj.get("head")==chain[-1]["sha256"],"请刷新后授权")
            if obj.get("enabled"):
                b=evaluate(chain,now)
                check(b.m not in clock.CLOSED,"该市场尚无自动日终日报，请手动导入")
                check(b.cfg["forward"] and not b.calendars,"自动跟踪仅限使用项目交易日历的前瞻账户")
            approval(root,uid,chain,obj["enabled"])
            return dict(enabled=auto_status(root,uid,chain))
        updated,b,token=preview(root,uid,chain,obj,now)
        check(obj.get("token")==token, "数据与预览不一致，请重新预览")
        result=describe(uid,b,updated,now)
        store.commit(p,updated)
        return result


def dispatch(root,action,obj):
    try:
        with localcontext() as ctx:
            ctx.prec=48
            return _dispatch(Path(root),action,obj)
    except (KeyError,IndexError,TypeError,AttributeError,ArithmeticError,RecursionError) as exc:
        raise ValueError("连续账户资料不完整，请核对字段、数值与备份格式") from exc


def capture_rows(book,plans,decisions_batch,bars,prices=None):
    """只复用已核日报。成交只引用本期输入，按当日向前推进一次。"""
    matched=[]
    for r in decisions_batch:
        p=plans.get((r["symbol"],r["date"],paper.plans_api.AUTO))
        if p and p["market"]==book.m:
            matched.append(p)
    if not matched:
        return []
    day=max(x["date"] for x in matched)
    check(all(p["date"]==day for p in matched),"同市场日报日期不一致")
    check(all(not p["basis"] or p["basis"]==book.cfg["basis"] for p in matched),"日报与账户复权口径不一致")
    ready=[p for p in matched if digest(p) not in book.links]
    if not ready:
        return []
    ticker={p["symbol"] for p in matched}|{x["symbol"] for x in book.lots}|set(book.pending)
    if book.cfg["benchmark"]:
        ticker.add(book.cfg["benchmark"])
    group=[]
    paused=set()
    for s in sorted(ticker):
        for t in bars.get(s,()):
            if t["date"]!=day:
                continue
            t=paper.checked_bar(t, s)
            entry=dict(kind="bar",date=day,symbol=s,open=t.get("o",t.get("open")),
                       close=t.get("c",t.get("close")),flag=t.get("flag") or "")
            if t.get("basis"):
                check(t["basis"]==book.cfg["basis"],s+" 日报行情复权口径与账户不一致")
                entry["basis"]=t["basis"]
            if t.get("close_flag"):
                entry["close_flag"]=t["close_flag"]
            volume = paper.bar_volume(t)
            if volume is not None:
                entry["volume"] = str(volume)
            if volume == 0 or halted(entry):
                paused.add(s)
            group.append(entry)
    for p in ready:
        if p["mode"]!=paper.FORWARD or (not p.get("deadline") or store.now()>=instant(p["deadline"])):
            group.append(dict(kind="watch",symbol=p["symbol"],date=day,
                              note="迟录或开盘待核，仅留痕",link=link_of(p)))
            continue
        row=linked(p,book,close_halted=p["symbol"] in paused or halted_on_decision(p,prices or {}))
        if p["symbol"] in book.pending and book.day==day:
            row=dict(kind="watch",symbol=p["symbol"],date=day,note="已有同股计划，未覆盖",link=link_of(p))
        group.append(row)
    return group


def capture(root,decisions_batch,bars):
    """由已授权 paper_automation.capture 在普通模拟更新成功后调用。未授权不读行情或账户。"""
    done=failed=0
    try:
        uids=accounts(root)
    except (ValueError,OSError):
        return "，连续账户目录待核"
    for uid in uids:
        try:
            if not _inspect(path(root,uid,True)):
                continue
            p=path(root,uid)
            with store.writing(p), localcontext() as ctx:
                ctx.prec=48
                chain=store.read(p)
                if not auto_status(root,uid,chain):
                    continue
                stamp=store.now()
                b=evaluate(chain,stamp)
                check(b.cfg["forward"] and not b.calendars,"自动设置失效")
                plans,prices=paper._state(store.read(store.ledger(Path(root)/"local"/"paper")))
                rows=capture_rows(b,plans,decisions_batch,bars,prices)
                if not rows:
                    continue
                updated,_=append(chain,b,event(rows,"收盘任务"),stamp)
                store.commit(p,updated)
                done+=1
        except (KeyError,ValueError,OSError,TypeError,AttributeError,ArithmeticError):
            failed+=1
    return f"，连续模拟已推进 {done} 个账户，待核 {failed} 个" if done+failed else ""


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action",choices=["demo","list","show","decisions","export","preview","save","auto","sample"])
    cli.add_argument("--id")
    cli.add_argument("--request",type=Path,help="包含操作字段、账户编号和原链头的 JSON")
    cli.add_argument("--at",help="回看实际登记时点，需要时区")
    cli.add_argument("--confirm",action="store_true")
    cli.add_argument("--token",help="保存前的预览摘要")
    args=cli.parse_args()
    try:
        if args.action=="sample":
            print(csv_sample(),end="")
            return
        req=json.loads(args.request.read_bytes(),object_pairs_hook=unique) if args.request else {}
        if args.id:
            req["id"]=args.id
        if args.at:
            req["at"]=args.at
        req.update(demo=args.action=="demo",confirmed=args.confirm,token=args.token)
        name="show" if req["demo"] else args.action
        result=dispatch(ROOT,"sim215."+name,req)
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    except (OSError,ValueError) as exc:
        cli.error(str(exc))


if __name__=="__main__":
    main()
