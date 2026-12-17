"""同一份研究的股票、时点、假设、证据、判断及其后续版本。"""
from datetime import date, datetime, timedelta, timezone
import paper
import simulation_calendar as clock

from casebook import check
import company_store as store
import research_inputs
import quotes
from price_math import decimal_value
from research_lens import fmt

SCHEMA = "decision-216"
SCENARIO_FIELDS = {
    "global_return":"全球参照 20 日变化 %", "asp":"均价变化 %","volume":"出货变化 %","inventory":"库存变化 %",
    "eps":"历史每股盈利","forecast":"预计每股盈利","pe":"情景估值倍数","cash":"经营现金流/净利润 %",
    "margin":"净利率 %","base_sales":"年度收入","base_cost":"年度变动成本","period_expense":"期间费用",
    "tax_rate":"税率 %","share_count":"总股本","price_change":"价格变化 %","bits_change":"出货变化 %",
    "unit_cost_change":"单位成本变化 %","share_change":"股数变化 %","pe_change":"倍数变化 %",
    "risk_pct":"个人风险预算 %","cap_pct":"单股上限 %","used_risk":"已用风险","overlap":"间接市值","lot":"每手股数",
}
COMPANY_FIELDS = {"growth":"收入增长 %","margin":"净利率 %","pe":"市盈率","dilution":"股本变化 %",
                  "discount":"折现率 %","terminal":"永续增速 %","stress":"收入变化百分点",
                  "margin_stress":"净利率变化百分点"}


def extended(q):
    return isinstance(q,str) and q.upper().strip().endswith((".T",".TW",".TWO",".KQ"))


def _window(rows, region, notes, label, calendar=None):
    """从报价日向前逐会话检查，跨越停牌或休市冲突时重新预热指标。"""
    if not rows:
        return []
    cursor = date.fromisoformat(rows[-1]["date"])
    for n, row in enumerate(reversed(rows)):
        current = date.fromisoformat(row["date"])
        while cursor > current and clock.session(region,cursor,calendar or {}) == ():
            cursor -= quotes.DAY
        if clock.session(region,cursor,calendar or {}) is None:
            notes.append(label+" 缺交易所年表，年表外仅按所给日期回看")
            return rows
        if cursor != current or not clock.session(region,current,calendar or {}):
            notes.append(f"{label} {cursor} 日历断档或休市冲突，仅用此后连续行情")
            return rows[-n:] if n else []
        cursor -= quotes.DAY
    return rows


def world(root, a):
    """拓展市场与冻结观察计划只读回看。计划补表只适用于本次研究，不改变交易权限。"""
    import company_research as company
    from company_feeds import identify, calendar_day
    from company_model import bars, engine_rows
    b = None
    who = identify(a["q"])
    region = who["region"]
    now = store.now()
    today = clock.localday(region,now)
    day = a.get("day")
    check(a.get("demo") is False, "仅个人模式可读入全球批次和行情")
    check(not any(a.get(k) for k in ("demo","record","at","strict","online","check_public")),
          "这一市场在一键研究中仅支持收盘回看。登记和后续执行请用连续模拟账户。")
    mode = a.get("mode","csv")
    check(mode in ("global215","csv"),"请选择全球已存批次或本地 CSV")
    params = dict(a,q=who["symbol"])
    notes = ["按当地已有交易记录回看。此页不登记模拟交易。"]
    calendar={}
    if mode == "global215":
        if a.get("prospect_id"):
            b,calendar=company.planned_study(root,params)
            notes=["按综合研究计划 "+a["prospect_id"][:12]+" 的交易日回看。本报告仅用于前瞻，不登记交易。"]
        else:
            b,_=company.choose(root,params)
        own = bars(b,"quotes",calendar_day(day) if day else company.reports.day_of(b),calendar)
        check(own and (not day or own[-1]["date"] == day),"所选交易日没有可用收盘价")
        day = own[-1]["date"]
        series = [engine_rows(own),engine_rows(bars(b,"market",day,calendar))]
        bench = b["benchmark"]
        asset = "etf" if b["data"]["quotes"]["asset"]=="ETF" else "stock"
        basis = "split"
        params.update(global_batch_id=store.digest(b),day=day)
        source = "全球公开批次 · "+params["global_batch_id"][:12]
    else:
        end = date.fromisoformat(calendar_day(day)) if day else today
        stock = research_inputs.read_csv(a.get("stock_csv",""),end,who["symbol"],a.get("basis","split"))
        check(stock,"缺标的行情")
        day = day or stock[-1]["date"]
        bench = a.get("benchmark","")
        if a.get("market_csv"):
            check(isinstance(bench, str) and bench.strip(), "请填写市场基准代码")
        series = [stock,research_inputs.read_csv(a.get("market_csv",""),date.fromisoformat(day),
                                                 identify(bench)["symbol"] if bench else None,a.get("basis","split"))]
        asset = a.get("asset","stock")
        basis = a.get("basis","split")
        check(asset in ("stock","etf") and basis in ("raw","split","total"),"请核实证券和价格类型")
        source = "本地 CSV"
    end = date.fromisoformat(day)
    session = clock.session(region,end,calendar)
    check((session is None and end < today) or (session and session[1] <= now),
          "所选日休市或尚未到当地日线可用时刻")
    tz = quotes.zone(region,end) if region=="US" else timezone(timedelta(hours=who["offset"]))
    cutoff = min(datetime.combine(end,datetime.max.time(),tz),now)
    sector = a.get("sector","")
    if a.get("sector_csv"):
        check(isinstance(sector, str) and sector.strip(), "请填写行业代码")
    series.append(research_inputs.read_csv(a.get("sector_csv",""),end,identify(sector)["symbol"] if sector else None,basis))
    check(bool(sector)==bool(series[-1]),"请同时提供行业代码与当期行情")
    if mode=="global215" and bench==who["symbol"]:
        bench,series[1]="",[]
    for i, code in enumerate((who["symbol"],bench,sector)):
        if code:
            info = identify(code)
            check(info["region"]==who["region"] and (not i or info["symbol"]!=who["symbol"]),
                  "同市场参照不能是标的本身")
            if i==2 and bench:
                check(info["symbol"]!=identify(bench)["symbol"],"不以宽基代替行业")
        else:
            check(not series[i],"参照行情需填写代码")
        if not series[i] or series[i][-1]["date"] != day:
            series[i] = []
            if code:
                notes.append(code+" 缺资料日收盘，不沿用前收")
        else:
            series[i] = _window(series[i], region, notes, code,calendar)
        minimum = 91 if i==0 else 61
        if len(series[i]) < minimum:
            notes.append(f"{('标的','基准','行业')[i]}可用 {len(series[i])}/{minimum} 根，相关判断待核")
    check(series[0],"缺指定日期的标的行情")
    bench,sector = (identify(k)["symbol"] if k else "" for k in (bench,sector))
    params.update(day=day,asset=asset,basis=basis,benchmark=bench,sector=sector)
    revision=quotes.digest([who, series, basis, bench, sector])
    s=dict(symbol=who["symbol"],day=day,market=who["region"],currency=who["currency"],zone=who["zone"],
           at=cutoff.isoformat(),asset=asset,source=source,basis=basis,mode=mode,benchmark=bench,sector=sector,
           comparison=None,series=series,notes=notes,evidence=[],fund=None,captures={},revision=revision,
           imported=b["collected"] if b else "",strict=False,demo=False)
    return params,s


def company_value(bundle, s, price):
    """唯一的公司估值来自所选批次，禁止在摘要里另套默认 PE。"""
    g=bundle["report"]
    check((g["symbol"],g["day"])==(s["symbol"],s["day"]) and g["batch"]==bundle["batch"],
          "报告与当前批次的证券或日期不符")
    check(g["signal"].get("close")==price and price is not None, "公司附件与收盘价不符")
    mod=g["model"]
    blocked=list(mod.get("blocked",[]))
    rows=[] if blocked else [dict(name=v["name"],eps=v["eps"],multiple=v["pe"],
                                      value=v["quote_value"],gap=v["change"]) for v in mod["scenarios"]]
    center=next((x for x in rows if x["name"]=="基准"),{})
    if not blocked and center.get("value") is None:
        if g.get("historical"):
            blocked.append(f"采集晚于收盘日 {s['day']}，该日只回看行情，停用跨期估值。可另查采集日原报告。")
        else:
            blocked.extend(v for v in g.get("risks",[]) if
                           ("估值" in v or any(tag in v for tag in ("暂停外推","暂停全年外推","暂停跨币种比较"))))
        if not blocked:
            blocked.append("没有可按报价币种比较的基准估值，请核实盈利符号、倍数与汇率。")
    ann=(g["annual"] or [{}])[-1]
    earnings=ann.get("income")
    ocf=ann.get("ocf")
    cash=float(100*decimal_value(ocf)/decimal_value(earnings)) if ocf is not None and earnings and earnings>0 else None
    from decision_policy import quality_label
    if g.get("historical"):
        cash=None
    quality=quality_label(cash)
    reason=" ".join(blocked) or "口径、倍数与汇率见同批公司报告。估算不保证实现。"
    currency=mod.get("currency") or ann.get("currency","币种待核")
    summary=(("事后整理，仅作对照。" if g.get("historical") else "")+
             f"{ann.get('period','年报待核')}，经营现金流/净利润 {fmt(cash,'%')}，"
             f"{mod.get('target') or '期间待核'} 基准每股盈利 {fmt(center.get('eps'))} {currency}，"
             f"估值 {fmt(center.get('value'))} {s['currency']}。")
    return dict(scenarios=rows,quality=quality,cash_pct=cash,positive_income=bool(earnings and earnings>0 and (mod.get("profit") or 0)>0),share_sensitivity=mod.get("share_sensitivity"),
                eps=ann.get("eps"),value=center.get("value"),
                implied=mod.get("implied_eps"),blocked=blocked,summary=summary,counter=reason,
                currency=currency,quote_currency=s["currency"],source=g["fingerprint"])


def thematic(root,s,a,attachment):
    if s["demo"]:
        return []
    result=[]
    symbol=s["symbol"]
    strict=s["strict"] or (attachment or {}).get("report",{}).get("strict",False)
    if symbol in ("DRAM.US","MU.US","005930.KS","000660.KS"):
        import memory_research
        product=a.get("product")
        try:
            data=memory_research.record(root,symbol,s["day"],strict=strict,
                                  product=product if product in ("DRAM","NAND","HBM") else None)
            if data.get("fingerprint"):
                result.append(dict(data,topic="存储产业"))
        except FileNotFoundError:
            result.append(dict(topic="存储产业",facts=[],risks=["缺本地存储专题资料，暂不推断。"]))
    import sector_research
    try:
        sector=sector_research.record(root,symbol,s["day"],strict=strict)
    except FileNotFoundError:
        sector=dict(facts=[],risks=["缺本地产业链资料，暂不推断。"])
    if sector:
        result.append(dict(sector,topic="产业链"))
    for item in result:
        if not item.get("fingerprint"):
            item["fingerprint"]=quotes.digest(item)
    return result


def permission(root,r):
    """用现有账本的同一套费率、交易单位和日历做单只试算，登记拒绝与允许新增分开。"""
    g=r["gates"]
    lot=r["assumptions"].get("lot")
    info=dict(can_record=False,executable=False,personal=0,standard=0,lot=None,block="",standard_block="")
    if r["read_only"]:
        if r["assumptions"].get("prospect_id"):
            return dict(info,block="按前瞻计划年表复核，只保存综合研究快照，不能登记模拟交易。")
        route=("该后缀暂无交易模拟，请只读复核。" if r["symbol"].endswith(".TWO") else
               "请在连续模拟账户另行核对预算并登记计划。")
        return dict(info,block="该市场仅可收盘回看。"+route)
    if r["demo"] or r["price"] is None:
        return dict(info,block="教学演示，不登记个人计划。" if r["demo"] else "缺当日行情，不可登记。")
    folder=root/"local"/"paper"
    raw=dict(symbol=r["symbol"],date=r["day"],close=r["price"],stop=r["position"]["stop"],
             signal=g["signal"],environment=g["environment"],passed=g["passed"],reason="、".join(g["reasons"]),
             benchmark=r["benchmark"])
    if lot is not None:
        lots=research_inputs.number(lot,"交易单位",1,1000000)
        check(lots.is_integer(),"交易单位必须为整数")
        raw["lot"]=int(lots)
    row=paper._decision(raw)
    chain=paper.store.read(paper.store.ledger(folder))
    cfg=chain[0]["payload"]["config"] if chain else paper.config(100000,2,20,10,5)
    table=paper.paper_lots.load(folder) if row["market"]=="HK" else ({}, "")
    paper._unit(row,table,"lot" in raw)
    try:
        plan=paper._freeze(row,paper.store.now(),cfg["horizon"],False)
    except ValueError:
        return dict(info,block="此日尚无可用收盘或日历冲突，暂停登记。")
    personal=paper.plans_api.allowance(plan,r,cfg)
    paper.allocate([plan],cfg)
    info.update(can_record=True,executable=bool(personal["planned"]),personal=personal["planned"],
                standard=plan["planned"],lot=plan["lot"],block=personal["block"],
                standard_block=plan["block"],fee_bps=cfg["cost_bps"])
    return info


def _events(r,g):
    """原始公告、拆并股、预期下修和更正分开列示，缺资料不判为无事件。"""
    events=[]
    labels={"splits":"拆并股倍数","dividends":"每股分红","capitalGains":"资本利得分派"}
    for x in sorted(g.get("actions",[]),key=lambda x:x["day"],reverse=True)[:3]:
        units="" if x["kind"]=="splits" else " "+str(x.get("currency") or r["currency"])
        events.append(x["day"]+" · "+labels.get(x["kind"],x["kind"])+" "+fmt(x.get("value"))+units)
    for x in g.get("alerts",[])[:6]:
        title=str(x.get("title") or x.get("form") or "查阅附件公告").replace("\n"," ")
        events.append(str(x.get("day",""))+" · "+str(x.get("kind","公告"))+" · "+title)
    if g.get("disclosure_versions"):
        events.append("同一期间有多个披露值，请对照更正时间和原始口径。")
    for x in g.get("estimates",[]):
        if (x.get("change30") or 0) < 0:
            events.append(str(x.get("target","目标期待核"))+" · 30 天 EPS 下修 "+
                          fmt(abs(x["change30"]))+" "+str(x.get("currency",""))+"，核实覆盖范围和盈利质量。")
    for x in r.get("sources",[]):
        if x["kind"] in ("action","event"):
            events.append(x["date"]+" · 事件记录 · "+x["source"])
    if events and not g.get("alerts") and not any(x["kind"]=="event" for x in r.get("sources",[])):
        events.append("未核实完整公告索引，不能推断没有其他风险。")
    return list(dict.fromkeys(events))


def _clip(text,limit=86):
    text=" ".join(str(text).split())
    return text if len(text)<=limit else text[:limit-1].rstrip("，。；、")+"…"


def _brief(r,g,targets):
    gates,cycle,val,budget=(r[k] for k in ("gates","cycle","valuation","permission"))
    now=gates["environment"]+" · "+gates["shape"]
    product=r["assumptions"].get("product") or ("DRAM" if r["demo"] else "other")
    product=product if product!="other" else "行业"
    reason=r["assumptions"].get("advantage")
    position=r["position"]
    if r["asset"]=="etf":
        why="先辨认基金持有谁，再看通过互换承担了多少额外敞口，避免把单只股票当成整个行业。"
    elif cycle["history"] and gates["relative"] is not None:
        rel=gates["relative"]
        why=(f"近 20 日行业比大盘{'多' if rel>=0 else '少'}涨 {abs(rel):.2f} 个百分点，"
             f"{product}供需处于{cycle['stage']}。值得核对股价和经营数据是否同向。")
    elif reason:
        why="先验证这项竞争优势是否能转为利润和现金流。"+reason
    elif val.get("value") is not None and r["price"] is not None:
        why=(f"收盘 {fmt(r['price'])} {r['currency']}，基准情景 {fmt(val['value'])} {r['currency']}。"
             "价格差异值得用收入增速、利润率和股数逐项解释。")
    elif val.get("blocked"):
        why="先查这只股票的盈利能否与收盘价同口径比较，再看价格是否已经反映经营变化。"
    elif gates["signal"]:
        why="核对 "+gates["signal"]+" 的前态、量价条件和失效线，判断这次信号是否仍成立。"
    elif r["price"] is not None:
        why=f"从 {r['symbol']} 收盘 {fmt(r['price'])} {r['currency']} 出发，核对走势能否得到行业与盈利证据支持。"
    else:
        why="先确认证券身份和交易日期。缺少标的当日收盘，无法判断价格或买点。"
    now+="。"
    if cycle["history"]:
        x=cycle["history"][-1]
        now+=("手录情景，" if x["start"]=="手录" else x["end"]+"，")
        now+="均价、出货、库存变化依次为 "+" / ".join(fmt(v,"%") for v in x["changes"])+"。"
    elif r.get("themes") and r["themes"][0].get("facts"):
        now+=r["themes"][0]["facts"][0]
    elif g and r["asset"]=="stock":
        now+=val["summary"]
    elif r["price"] is not None:
        now+=r["sections"][6]["fact"]
    else:
        now+="复核交易日、采集时间和报价文件。"
    risk=(val.get("blocked") or g.get("risks") or [r["sections"][3]["counter"]])[0]
    if cycle["revenue_change"] is not None and cycle["revenue_change"] < 0:
        risk=(f"按量价推算，收入变化约 {fmt(cycle['revenue_change'],'%')}。"
              "若库存继续上升，股价强势可能高估需求恢复。")
    if r["asset"]=="etf":
        risk="持仓会变动，衍生品净敞口与可用于仓位计算的穿透覆盖率要分开看。"
    if budget["executable"]:
        executable=(f"个人单笔模拟可新增 {budget['personal']} 股，标准试算 {budget['standard']} 股。"
                    "次日还需核对现金、成交及防线。")
    elif r["demo"] and position["state"]=="超预算":
        executable=(f"演练持有 {fmt(position['shares'])} 股，预算总上限 {position['cap']} 股。"
                    "暂停新增，不登记个人计划。")
    else:
        executable="暂停新增个人模拟仓。"+_clip(budget["block"],50)
        if budget["can_record"]:
            executable+=" 仍能登记观察或拒绝理由。"
    if g.get("historical"):
        step="先看采集日原报告。要判断收盘当日，只能使用当时已采集的批次。"
    elif val.get("blocked"):
        step="先核实财年、利润归属、股数与换算汇率。估值恢复前保留停算原因。"
    elif cycle["history"]:
        step="对照下个同规格报告期，检查出货能否抵消降价、库存是否回落。"
    elif r["asset"]=="etf":
        step="核查同日持仓和互换明细，与直接持股合并检查集中度。"
    elif targets:
        step="先查事件原件及披露时间，复核预期是否已随新信息调整。"
    else:
        step="补齐可比的行业对照、盈利和现金流，再复核买点与预算。"
    if position["stop"] is not None:
        step+=f"个人防线 {fmt(position['stop'])} {r['currency']}，触线时重审风险。"
    return [dict(title=t,answer=_clip(x)) for t,x in zip(
        ("为什么关注","现在发生什么","哪里可能错","能否执行","下一步核对"),(why,now,risk,executable,step))]


def _fields(r,g):
    """逐项关联本页实际来源。交易日、可用时间、首次披露和接收时间不互换。"""
    money=r["currency"]
    earnings=r["valuation"].get("currency",money)
    units=money if money==earnings else earnings+"/"+money
    tags={2:("supply",),3:("holding","event"),4:("statement","estimate"),
          5:("statement","estimate","action"),12:("statement","estimate")}
    advice=("缺报价、标识或价格口径变化时，重新校验。",
            "市场转防守、参照方向背离或资料断档时重评。",
            "规格不一致、库存逆转或供需披露缺期时重评。",
            "竞争优势被证伪、成分或互换变化时重评。",
            "利润归属、现金流、财报版本或预测期间变化时重评。",
            "股数、汇率、财年或估值倍数不再可比时停算。",
            "放量滞涨、量价背离或价格锚变化时重评。",
            "阶段条件失去支持或出现反向证据时重评。",
            "收盘触及失效线，或买点前态失效时重评。",
            "样本重叠、交易日缺失或复权口径变化时重算。",
            "任一策略的数据版本、期间或适用前提变化时重评。",
            "净值、持股、间接敞口、费用或防线变化时重算。",
            "盈利转亏、汇率缺失或假设不再成立时重算。",
            "触线、市场转弱或预算超限时暂停新增。",
            "登记前资料或预算变化会使原预览失效。")
    assumptions=("按所选价格口径核验。","以同期市场和行业对照观察。","同规格、同单位才可比较。",
                 "竞争力和基金成分需独立验证。","盈利预测需核实来源、币种和期间。",
                 "由现价和假设倍数反推每股盈利。","量价不能证明资金身份。","多种阶段可以竞争解释。",
                 "基准规则另与变体对照。","使用当时可见特征，不按未来收益排序。",
                 "策略分歧不相互抵销。","将成本与预算视为同币种输入。","情景没有赋予概率。",
                 "防线按收盘复核。","登记观察与允许新增分别判断。")
    args=r["assumptions"]
    requested={1:("global_return",),2:("asp","volume","inventory"),3:("advantage","contrary"),
               4:("eps","forecast","cash","margin"),5:("forecast","pe"),
               11:("cost","shares","nav","risk_pct","cap_pct","used_risk","overlap","lot"),
               12:("forecast","pe"),13:("stop",)}
    labels=dict(SCENARIO_FIELDS,advantage="优势",contrary="反证",cost="成本",shares="股数",nav="净值",stop="防线")
    fields=[]
    for i,v in enumerate(r["sections"]):
        dates=[]
        received=[]
        assumption=assumptions[i]
        manual=[labels[k]+" "+str(args[k]) for k in requested.get(i,()) if k in args]
        records=[x for x in r["sources"] if x["kind"] in tags.get(i,())]
        dates.extend(x["known"] for x in records if x.get("known"))
        received.extend(x["collected"] for x in records if x.get("collected"))
        if i in (0,1,2,6,7,8,9,10,13) and r["price"] is not None:
            session=clock.session(r["market"],date.fromisoformat(r["day"]),{})
            if session:
                dates.append("日线可用下界 "+session[1].isoformat())
            received.extend(x["fetched_at"] for x in r["captures"].values() if x.get("fetched_at"))
            if r["imported"]:
                received.append("批次 "+r["imported"])
        if i==2:
            for theme in r["themes"]:
                for src in theme.get("sources",[]):
                    if isinstance(src,dict):
                        dates.extend([src["published"]] if src.get("published") else [])
                        received.extend([src["collected"]] if src.get("collected") else [])
        if i in (4,5,12) and g and r["asset"]=="stock":
            manual=[]
            dates.append("财报首次披露待核")
            received.append("公司批次 "+g["collected"])
            params=g["model"]["assumptions"]
            assumption="同批模型。"+"，".join(COMPANY_FIELDS[k]+" "+str(x if x is not None else "沿用年报")
                                         for k,x in params.items() if k in ("margin","growth","dilution","pe"))
        if i in (4,5,12) and r["asset"]=="etf":
            assumption="基金按成分和实际覆盖权重复核，单股 PE 不适用。"
            manual=[]
        if i in (11,14):
            dates.append("个人计划，无公开时点")
            received.append("教学演练" if r["demo"] else "本机输入，未核时刻")
        if manual:
            assumption+=" 手录 "+"，".join(manual)
        def display(values):
            unique=list(dict.fromkeys(values))
            if len(unique)>3:
                return "、".join(unique[:2])+f" 等 {len(unique)} 项，详见来源清单"
            return "、".join(unique) or "待核"
        fields.append(dict(title=v["title"],day=r["day"],
            unit=money if i in (0,11) else units if i in (4,5,12) else "见原指标",
            source=v["source"],kind=v["evidence_kind"],counter=v["counter"],
            first_visible=display(dates),collected=display(received),assumption=assumption,invalidation=advice[i]))
    return fields


def evidence(r):
    bundle=r.get("global_review",{})
    g=bundle.get("report",{})
    sec=r["sections"]
    val=r["valuation"]
    if g and r["asset"]=="stock":
        model=g["model"]
        signature="公司批次 "+g["batch"][:12]+" · 报告 "+g["fingerprint"][:12]
        for n in (4,5,12):
            sec[n]["source"]=signature
        sec[12]["counter"]=val["counter"]
        if val["blocked"] and not val["scenarios"]:
            sec[12]["fact"]="暂停公司情景估值。"+val["counter"]
        for x in g.get("estimates",[])[:4]:
            sec[4]["facts"].append(str(x.get("target","目标期未核"))+" · "+str(x.get("provider","来源待核"))+
                                  " · EPS "+fmt(x.get("eps"))+" "+str(x.get("currency","")))
        sec[5]["facts"].extend(model.get("warnings",[]))
        sec[5]["facts"].extend(val["blocked"])
    if r["asset"]=="etf":
        sec[4]["title"]="可用于仓位计算的基金批次"
        sec[4]["counter"]="专题内的回看净敞口可含互换。此处仅认同日可用且口径一致的持仓证据。"
    for theme in r.get("themes",[]):
        sec[2]["facts"].extend(theme.get("facts",[]))
        sec[2]["counter"]+=" "+" ".join(theme.get("risks",[])[:2])
    targets=_events(r,g)
    budget=r["permission"]
    brief=_brief(r,g,targets)
    r["decision"]=dict(schema=SCHEMA,brief=brief,
        events=targets,financial=g.get("fingerprint"),origin=bundle.get("origin_fingerprint"),
        parameters=g.get("model",{}).get("assumptions"),basis=r["basis"],
        state=("只读回看" if r["read_only"] else "教学演示" if r["demo"] else
               "可模拟观察" if budget["executable"] else "暂停模拟"),next_check=brief[-1]["answer"],
        can_record=budget["can_record"],executable=budget["executable"])
    r["decision"]["fields"]=_fields(r,g)


def appendix(r):
    if not r.get("decision"):
        return []
    d=r["decision"]
    lines=["","## 研究结论",""]+["- **"+x["title"]+"**　"+x["answer"] for x in d["brief"]]
    lines+=["","## 估值参数与可用口径",""]
    if d["financial"]:
        lines.append("- 同批公司报告 "+d["financial"])
        if d.get("origin"):
            lines.append("- 原件 "+d["origin"]+" · 原资料日 "+r["global_review"]["origin_day"]+
                         (" · 严格截点" if r["global_review"]["origin_strict"] else " · 回看"))
        lines.append("- 参数以同批报告为准，手录盈利和市盈率不覆盖锁定的模型。")
        if d.get("parameters"):
            lines.extend("- "+COMPANY_FIELDS.get(key,key)+"　"+("沿用年报" if value is None else str(value))
                         for key,value in d["parameters"].items())
    else:
        lines.append("- "+r["valuation"]["summary"])
    manual=[(k,r["assumptions"][k]) for k in SCENARIO_FIELDS if k in r["assumptions"]]
    if manual:
        lines+=["","### 手录情景与个人预算",""]
        for k,v in manual:
            ignored="（不覆盖同批公司估值）" if d["financial"] and k in ("pe","eps","forecast","cash","margin") else ""
            lines.append("- "+SCENARIO_FIELDS[k]+"　"+str(v)+ignored)
    lines+=["","## 重大事件与待核事项",""]+["- "+v for v in (d["events"] or ["未取得可核实的事件索引，不推定没有风险。"])]
    for theme in r.get("themes",[]):
        lines+=["","## "+theme["topic"],"","专题指纹 "+theme.get("fingerprint","待核"),""]
        lines+=["- "+v for v in theme.get("facts",[])+theme.get("risks",[])]
        for x in theme.get("sources",[]):
            if isinstance(x,dict):
                lines.append("- "+str(x.get("title","来源"))+" · "+str(x.get("url",""))+
                             " · 发布 "+str(x.get("published") or "待核")+" · 采集 "+str(x.get("collected") or "待核"))
            else:
                lines.append("- "+str(x))
    return lines
