"""六地研究报告。区分财务期间、当地交易日、实际采集时间和可用版本。"""
from datetime import date,timedelta
from price_math import decimal_value
import simulation_calendar
import csv
import io
import re
from casebook import VERSION
import company_store as store
from company_filings import SHARE_FILINGS
import company_model as model
from company_feeds import calendar_day, need, local_day
from company_model import fmt,growth


def day_of(batch,key=None):
    field=batch["sources"][key]["received"] if key else batch["collected"]
    return local_day(store.decode_time(field).timestamp(),batch["identity"])


def market_csv(bars):
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames="date open high low close volume".split(),lineterminator="\n")
    w.writeheader()
    w.writerows(bars)
    return out.getvalue()


def mismatch(other,base):
    if base is None or other is None:
        return None
    if not base:
        return None if other else 0.
    value=decimal_value(base)
    return float(100*(decimal_value(other)-value)/abs(value))


def earnings_revisions(rows,older,batch):
    known={}
    def target(x):
        label=re.sub(r"^(?:Current|Next) ","",x["target"])
        return x["provider"],label,x["currency"]
    for item in (older or {}).get("data",{}).get("forecast",[])+(older or {}).get("data",{}).get("estimates",[]):
        known[target(item)]=item
    for x in rows:
        if "eps" in x:
            x["revision30"]=model.eps_change(x["eps"],x.get("eps_30"))
            if x.get("eps_30") is not None and x["eps"] is not None:
                x["change30"]=x["eps"]-x["eps_30"]
            old=known.get(target(x),{})
            key=x.get("source_key","forecast" if x["provider"]=="Yahoo" else "estimates")
            if old and (key not in batch["sources"] or key not in older["sources"] or
                        store.decode_time(older["sources"][key]["received"])>=store.decode_time(batch["sources"][key]["received"])):
                old={}
            if old.get("eps") is not None:
                x["prior_batch"]=old["eps"]
                x["change_batch"]=x["eps"]-old["eps"]
        if x.get("prior") is not None and x.get("actual") is not None:
            x["surprise"]=x["actual"]-x["prior"]


def compare_shares(batch,day,annual,quarters,facts):
    """区别在外股数与稀释加权股数。仅核对同主体、同期间、同单位。"""
    filings=[]
    security=batch["identity"]
    for x in SHARE_FILINGS:
        if x["symbol"]!=security["symbol"] or x["published"]>day:
            continue
        seen=store.decode_time(x["received"])
        if seen>store.decode_time(batch["collected"]) or local_day(seen.timestamp(),security)>day:
            continue
        filings.append(dict(x,value=x["issued"]-x["treasury"]))
    for x in facts:
        if x.get("unit")!="shares" or (x["tag"],x.get("interval")) not in (("ordinary_end","point"),("diluted_mean","FY")):
            continue
        src=batch["sources"].get("facts")
        if not src or day_of(batch,"facts")>day:
            continue
        filings.append(dict(symbol=security["symbol"],period=x["period"],published=x["filed"],provider="SEC",
                            url=src["url"],unit="shares",kind=x["tag"],value=x["value"],accession=x.get("accession"),
                            received=src["received"],sha256=src["sha256"]))
    matches=[]
    if annual:
        for x in filings:
            field="shares" if x["kind"]=="ordinary_end" else "diluted"
            for item in [annual[-1]]+[q for q in quarters if q["period"]>annual[-1]["period"]]:
                if x["period"]==item["period"] and x["period"]>=annual[-1]["period"] and item.get(field) is not None:
                    latest=not any(y["kind"]==x["kind"] and y["period"]==x["period"] and
                                   y["published"]>x["published"] for y in filings)
                    gap=mismatch(x["value"],item[field])
                    matches.append(dict(x,base=item[field],change=gap,latest=latest,
                                        conflict=latest and (gap is None or abs(gap)>1)))
    return matches


def disclosure_versions(facts):
    """相同指标、单位及会计区间内，列出所有有金额差异的申报。"""
    groups={}
    for row in facts:
        key=tuple(row.get(k) for k in ("tag","interval","start","period","unit"))
        groups.setdefault(key,[]).append(row)
    revisions=[]
    for items in groups.values():
        items=sorted(items,key=lambda x:(x["filed"],str(x.get("accession") or "")))
        if len({x["value"] for x in items})<=1:
            continue
        first,last=items[0],items[-1]
        ambiguous=len({x["value"] for x in items if x["filed"]==last["filed"]})>1
        revisions.append(dict(tag=first["tag"],period=first["period"],start=first.get("start"),
                              interval=first["interval"],unit=first.get("unit"),first=first["filed"],
                              first_value=first["value"],latest=last["filed"],
                              latest_value=None if ambiguous else last["value"],
                              ambiguous=ambiguous,accessions=[x.get("accession") for x in items]))
    return revisions


SEC_FLOWS={"sales":"sales","alt_sales":"sales","income":"income","common":"common",
           "operating":"operating","eps":"eps"}


def sec_exposure(report):
    """只读排查旧原件的潜在影响，命中不代表原判断必然有误。"""
    if not report.get("annual") or not report.get("model",{}).get("scenarios") or report.get("valuation_policy")==4:
        return False
    end=report["annual"][-1]["period"]
    return any(x.get("tag") in SEC_FLOWS and x["period"]>end for x in report.get("facts",[]))


def sec_interim(batch,annual,quarters,facts):
    """以单季为唯一加总入口。SEC 逐项核对，不用净利润补普通股归属，不加总 EPS。"""
    if not annual:
        return []
    a=annual[-1]
    end=a["period"]
    groups={}
    for i,f in enumerate(facts):
        if f["period"]>end and f["tag"] in SEC_FLOWS:
            key=tuple(f.get(k) for k in ("tag","unit","start","period","interval"))
            groups.setdefault(key,[]).append(i)
    if not groups:
        return []
    sources=batch["sources"]
    issuer=re.search(r"/CIK([0-9]{10})\.json$",sources.get("facts",{}).get("url",""))
    received=day_of(batch,"quarterly") if "quarterly" in sources else ""
    symbol=batch["identity"]["symbol"]
    profit="common" if a.get("common") is not None else "income"
    rows=[q for q in quarters if q["period"]>end]
    results=[]
    variants={}
    for indexes in groups.values():
        latest=max(facts[i]["filed"] for i in indexes)
        for i in indexes:
            f=facts[i]
            if f["filed"]!=latest:
                continue
            metric=SEC_FLOWS[f["tag"]]
            variants.setdefault((metric,f.get("start"),f["period"]),set()).add(f["value"])
            item=dict(fact=i,metric=metric,base=None,reason="")
            results.append(item)
            following=[q for q in rows if q["period"]<=f["period"]]
            count=len(following)
            if (not issuer or batch["identity"]["region"]!="US" or f.get("symbol",symbol)!=symbol
                    or f.get("cik",issuer[1])!=issuer[1]
                    or not sources.get("sec",{}).get("url","").endswith("/CIK"+issuer[1]+".json")
                    or not f.get("accession") or f["filed"]<f["period"]):
                item["reason"]="发行人或申报时点待核"
            elif f.get("unit")!=a["currency"]+("/shares" if metric=="eps" else ""):
                item["reason"]="披露与报表币种或单位不同"
            elif f["value"] is None:
                item["reason"]="申报金额缺失或无法识别"
            elif not count or following[-1]["period"]!=f["period"] or f["period"]>received:
                item["reason"]="缺同日截止的行情商单季"
            elif any(q["currency"]!=a["currency"] or q.get("sales") is None or q.get(profit) is None
                     for q in following):
                item["reason"]="单季收入、利润归属或币种待核"
            else:
                ends=[date.fromisoformat(x["period"]) for x in [a]+following]
                cumulative=f["interval"]=="YTD"
                previous=ends[0] if cumulative else ends[-2]
                if (f["interval"] not in ("Q","YTD") or cumulative and count not in (2,3)
                        or any(not 75<=(b-p).days<=105 for p,b in zip(ends,ends[1:]))
                        or f.get("start")!=(previous+timedelta(days=1)).isoformat()):
                    item["reason"]="起止日与连续财季不符"
                elif metric!="eps":
                    amounts=[q.get(metric) for q in (following if cumulative else following[-1:])]
                    if None in amounts:
                        item["reason"]="缺同口径单季金额"
                    else:
                        base=sum(decimal_value(v) for v in amounts)
                        item["base"]=float(base)
                        if abs(decimal_value(f["value"])-base)*100>abs(base):
                            item["reason"]="申报与单季金额差异超过 1%"
    for item in results:
        f=facts[item["fact"]]
        if len(variants[item["metric"],f.get("start"),f["period"]])>1:
            item["reason"]="最新同期间申报金额冲突"
    return results


def report(root,batch,day=None,strict=False,parameters=None,older=None,demo=False,calendar=None):
    s=batch["identity"]
    when=day_of(batch)
    today=local_day(store.now().timestamp(),s)
    day=calendar_day(day or when)
    need(day<=today or demo,"资料日还没到")
    need(not strict or when<=day,"严格模式不允许使用未来批次")
    need(all(store.decode_time(record["received"])<=store.decode_time(batch["collected"])
             for record in batch["sources"].values()),"来源时间晚于批次")
    if older:
        need(older["identity"]==s and store.decode_time(older["collected"])<store.decode_time(batch["collected"])
             and day_of(older)<=day,"上一批证券或采集顺序不符")
    data=batch["data"]
    notes=[]
    security=s["symbol"]
    historical=day<when
    if historical:
        notes.append("本次采集晚于资料日。下列事后整理数仅供回看，停用跨期估值，预期按各自采集日期截断。")
    bars=model.bars(batch,"quotes",day,calendar)
    market=model.bars(batch,"market",day,calendar)
    state=model.technical(bars,market,s["region"],calendar)
    if security==batch["benchmark"]:
        state["relative"]=None
        notes.append("标的本身就是市场对照，关闭相对收益计算。")
    last=state.get("last")
    if last and (date.fromisoformat(day)-date.fromisoformat(last)).days>7:
        notes.append("收盘价超过七个自然日未更新，暂停以现价反推。")
        current=None
    else:
        current=state.get("close")
    if last:
        end=date.fromisoformat(min(when,day))
        for i in range(8):
            expected=end-timedelta(days=i)
            if expected.isoformat()<=last:
                break
            if (simulation_calendar.session(s["region"],expected,calendar or {})
                and model.completed(batch,"quotes",expected.isoformat(),calendar)):
                notes.append(f"最新收盘尚未补齐，形态和相对强弱仅截至 {last}。")
                break
    annual,quarterly=model.financial(batch,day,notes)
    raw=data.get("quotes",{})
    asset=raw.get("asset","UNKNOWN")
    actions=[x for x in raw.get("actions",[]) if x["day"]<=day]
    alerts=[item for key in ("sec","notice","news") for item in data.get(key,[]) if item["day"]<=day]
    alerts.sort(key=lambda x:x["day"],reverse=True)
    supplements=[x for key in ("monthly","income","balance") for x in data.get(key,[]) if x["published"]<=day]
    supplements.sort(key=lambda x:x["period"],reverse=True)
    forecasts=[dict(x,source_key=key) for key in ("forecast","estimates") for x in data.get(key,[]) if day_of(batch,key)<=day]
    earnings_revisions(forecasts,older,batch)
    if any(x.get("visibility")=="采集日" for x in supplements):
        notes.append("港股累计采用利润表的报表币种与营运收入，缺独立发布日期，按实际采集日使用。")
    if not forecasts and asset=="EQUITY":
        notes.append("未取得适用的分析师预期。情景参数由使用者设定。")
    if any(x.get("change30") is not None and x["change30"]<0 for x in forecasts):
        notes.append("至少一个预测期间出现 30 天 EPS 下修，先核实盈利下行风险。")
    if any("change30" in x and x.get("revision30") is None for x in forecasts):
        notes.append("EPS 预期基数非正或转亏，只列 30 天绝对变动。")
    if asset=="ETF":
        notes.append("基金应核对成分、权重、互换和集中度，不计算单一企业盈利倍数。")
    if asset=="UNKNOWN":
        notes.append("日线未核对证券类型，暂停估值。")
    if not alerts:
        notes.append("本轮索引未发现可核对披露，不能据此断定公司没有公告。")
    if s["region"]=="US" and not data.get("sec"):
        notes.append("未取得 SEC 申报。可单独授权 SEC 直连，或导入从 EDGAR 下载的 submissions 和 companyfacts。")
    cutoff=min(day,day_of(batch,"facts")) if "facts" in batch["sources"] else day
    facts=[x for x in data.get("facts",[]) if x["filed"]<=cutoff and x["period"]<=day]
    facts.sort(key=lambda x:(x["filed"],x["period"]),reverse=True)
    sec_checks=sec_interim(batch,annual,quarterly,facts)
    revisions=disclosure_versions(facts)
    if revisions:
        notes.append("SEC 同期同指标存在多个金额版本。保留各申报原值，先查更正或口径变化。")
    calendar_id=store.digest(calendar) if calendar else None
    base_annual=annual[-1] if annual else {}
    rate,fxday=None,None
    if base_annual.get("currency")==s["currency"]:
        rate=1.0
    elif base_annual:
        fx=[x for x in data.get("fx",[]) if last and x["day"]<last and x["pair"]==base_annual["currency"]+s["currency"]]
        if fx and (date.fromisoformat(last)-date.fromisoformat(fx[-1]["day"])).days<=7:
            rate,fxday=fx[-1]["value"],fx[-1]["day"]
            notes.append("报表和交易币种不同，按报价日前最近可用汇率折算，需另查汇率变化。")
        else:
            notes.append("报表和交易币种不同，缺少七日内汇率，暂停跨币种比较。")
    split=any(v.get("day","")>base_annual.get("period","") and v["kind"]=="splits" for v in actions)
    if split:
        notes.append("年报后出现拆并股，年度股数基准待核，不比较每股估值。")
        rate=None
    opts=model.settings(parameters or {})
    price_model=dict(scenarios=[],assumptions=opts)
    if any(x["reason"] for x in sec_checks):
        msg="SEC 年报后损益无法逐期核对，暂停估值。请核对季报、累计期间与最新修订。"
        notes.append(msg)
        price_model["blocked"]=[msg]
    elif not historical and not split and asset=="EQUITY":
        price_model=model.valuation(annual,opts,current,rate,forecasts,notes,quarterly,supplements,day=day)
        price_model["fx_day"]=fxday
    checks=[]
    share_checks=compare_shares(batch,day,annual,quarterly,facts)
    if any(x["conflict"] for x in share_checks):
        notes.append("公告与行情源的同口径股数不一致，保留两份证据，不按倍数修正，暂停每股估值。")
    if annual:
        vs=next((x for x in supplements if x["period"]==base_annual["period"] and x["currency"]==base_annual["currency"]),None)
        if vs and not base_annual.get("partial"):
            for key in ("sales","income"):
                v1=base_annual.get(key)
                v2=vs.get(key)
                if v1 is not None and v2 is not None:
                    checks.append(dict(metric=key,base=v1,external=v2,period=base_annual["period"],
                                       change=mismatch(v2,v1),source="当地披露"))
        for key in ("sales","income","common","eps"):
            if base_annual.get(key) is None or base_annual["currency"]!="USD":
                continue
            rows=[x for x in facts if x["interval"]=="FY" and
                  x.get("unit","USD")==("USD/shares" if key=="eps" else "USD") and
                  x["tag"] in (("sales","alt_sales") if key=="sales" else (key,)) and
                  abs((date.fromisoformat(x["period"])-date.fromisoformat(base_annual["period"])).days)<=10]
            if not rows:
                continue
            filed=rows[0]["filed"]
            variants=set()
            for record in rows:
                if record["filed"]!=filed or record["value"] in variants:
                    continue
                variants.add(record["value"])
                checks.append(dict(metric=key,base=base_annual[key],external=record["value"],period=record["period"],
                                   change=mismatch(record["value"],base_annual[key]),source="SEC 申报 "+filed,
                                   accession=record.get("accession"),tag=record["tag"]))
                if record["period"]!=base_annual["period"]:
                    notes.append("SEC 财年截止日与行情服务的月末口径不同，已保留两个日期。")
            if len(variants)>1:
                notes.append("SEC 最新同日申报有互相冲突的金额，暂停估值。")
    if (any((x["change"] is not None and abs(x["change"])>1) or (x["base"]==0 and x["external"]!=0) for x in checks)
            or any(x["conflict"] for x in share_checks)
            or any(len({x["external"] for x in checks if x.get("tag") and x["metric"]==k})>1
                   for k in ("sales","income","common","eps"))):
        msg="来源间同类字段差异超过 1% 或版本有冲突，检查合并范围和版本，暂停估值。"
        notes.append(msg)
        price_model=dict(scenarios=[],assumptions=opts,blocked=price_model.get("blocked",[])+[msg])
        for x in forecasts:
            x.pop("model_delta",None)
            x.pop("forward_pe",None)
    if not demo and base_annual and not historical:
        notes.append("财务期间按数据源当次呈现，重列可能改变历史值。预期口径可能与法定每股收益不同。")
    if demo:
        notes.insert(0,"本页使用虚构数字演练，不代表任何上市公司。")
    if not demo and security in ("000660.KS","005930.KS","DRAM.US","MU.US"):
        import memory_research
        industry=memory_research.summary(root,security,day,strict=strict,demo=False)
    else:
        industry=None
    evidence=None
    if not demo:
        import study_evidence
        method,hits=study_evidence.knowledge(dict(symbol=security,day=day,strict=strict,market=s["region"],
                                                 asset="etf" if asset=="ETF" else "stock"),state.get("signal"))
        evidence=dict(method=method,mentions=hits)
    answer=dict(version=VERSION,valuation_policy=4,sec_checks=sec_checks,disclosure_versions=revisions,share_checks=share_checks,demo=demo,symbol=security,day=day,identity=s,asset=asset,name=raw.get("name"),
                benchmark=batch["benchmark"],batch=store.digest(batch),collected=batch["collected"],strict=strict,
                historical=historical,source=batch["sources"],issues=batch["issues"],signal=state,
                rows=len(bars),market_rows=len(market),from_day=bars[0]["date"] if bars else None,
                actions=actions,annual=annual,quarterly=quarterly,supplements=supplements,estimates=forecasts,
                model=price_model,checks=checks,facts=facts,alerts=alerts,industry=industry,evidence=evidence,
                risks=list(dict.fromkeys(notes+state["risks"])),comparison=store.digest(older) if older else None)
    if calendar_id:
        answer["session_calendar"]=calendar_id
    answer["fingerprint"]=store.digest(answer)
    answer["markdown"]=render(answer)
    return answer


def render(r):
    t=r["signal"]
    lines=["# "+r["symbol"]+" · "+r["day"]+" 公司研究","",
           "虚构演练" if r["demo"] else "批次采集 "+r["collected"]+" · "+("严格截点" if r["strict"] else "事后回看"),
           "批次 "+r["batch"]+" · 报告 "+r["fingerprint"],"",
           "## 价格与市场","",f"价格日 {t.get('last','缺')}，收盘 {fmt(t.get('close'))} {r['identity']['currency']}。"
           f"基准 {r['benchmark']}，市场{t['environment']}，20 日相对 {fmt(t['relative'])} 个百分点。",
           f"阶段{t['stage']}，信号{t['signal']}，防线 {fmt(t.get('line'))}。"]
    for row in t["checks"]:
        lines.append("- "+row["label"]+" · "+row["evidence"]+"。反证为"+row["counter"])
    lines.extend(["","## 经营与资金",""])
    for label,key in (("年度","annual"),("单季","quarterly")):
        for x in r[key][-6:]:
            lines.append(f"- {label} {x['period']} {x['currency']} · 收入 {fmt(x.get('sales'))}，净利润 {fmt(x.get('income'))}，经营现金 {fmt(x.get('ocf'))}，库存 {fmt(x.get('inventory'))}。")
    lines.extend(["","## 预期与业绩差异",""])
    for x in r["estimates"]:
        lines.append(f"- {x['provider']} {x['target']} {x['currency']} · 收入预期 {fmt(x.get('sales'))}，EPS 预期 {fmt(x.get('eps',x.get('prior')))}，实际 {fmt(x.get('actual'))}，30 天修订 {fmt(x.get('revision30'))}%。")
        if "change30" in x:
            lines.append(f"  - 30 天绝对变动 {fmt(x['change30'])} {x['currency']}"+("，仅看绝对额。" if x.get("revision30") is None else "。"))
    labels=dict(growth="收入增速 %",margin="净利率 %",dilution="股数变化 %",pe="市盈率",stress="收入变化百分点",margin_stress="净利率变化百分点",discount="折现率 %",terminal="永续增速 %")
    lines.extend(["","## 下一年度情景","",
        "参数为演练假设。"+ "，".join(labels[k]+"="+("沿用年报" if v is None else str(v)) for k,v in r["model"]["assumptions"].items())])
    m=r["model"]
    if m.get("target"):
        lines.append(f"基期 {m['period']}，目标财年末 {m['target']}（按基期推算）。每股模型采用{m['profit_basis']}。")
        for item in m["share_history"]:
            lines.append(f"- 期末股数 {item['period']} · {fmt(item['shares'])}，相对基期 {fmt(item['change'])}%。")
    segment=r["model"].get("bridge")
    if segment and segment["months"]:
        lines.append(f"截至 {segment['through']}，已披露收入 {fmt(segment['reported'])}，净利 {fmt(segment['earned'])}。剩余期间以{segment['basis']}为基础，假设只作用于未报告部分。")
    if segment and segment.get("fixed_months"):
        lines.append(f"另有 {len(segment['fixed_months'])} 个月已披露收入 {fmt(segment['fixed_sales'])}，不再估计这部分收入，对应利润仍采用情景假设。")
    for x in r["model"]["scenarios"]:
        lines.append(f"- {x['name']} · 收入增速 {fmt(x['rate'])}%，净利率 {fmt(x['margin'])}%，每股盈利 {fmt(x['eps'])} {r['model']['currency']}，估算价格 {fmt(x['quote_value'])} {r['identity']['currency']}。")
    if not r["model"]["scenarios"]:
        lines.append("缺少可比口径，未给出每股估值。请查看下方风险与缺项。")
    for x in r["model"].get("cash_sensitivity",[]):
        lines.append(f"- 现金流敏感性 · 折现率 {fmt(x['discount'])}%，折算每股 {fmt(x['quote'])}，终值占比 {fmt(x['terminal_pct'])}%。")
    if r["model"].get("cash_sensitivity"):
        lines.append("按年度自由现金流外推五年，未单独调整资本结构，仅作敏感性分析。")
    if r["checks"] or r["alerts"]:
        lines.extend(["","## 来源核对与最近披露",""])
        for x in r["checks"]:
            lines.append(f"- {x['period']} {x['source']} · {x['metric']} · 主表 {fmt(x['base'])}，对照 {fmt(x['external'])}。")
        for x in r["alerts"][:10]:
            title=re.sub(r"[<>\[\]*\x60]","",x["title"])
            lines.append(f"- {x['day']} {x['kind']} · {title} {x['url']}")
    if r.get("sec_checks"):
        lines.extend(["","## SEC 年报后损益核对",""])
        labels={"income":"净利润","common":"普通股归属利润","sales":"收入","operating":"营业利润","eps":"稀释每股盈利"}
        for item in r["sec_checks"]:
            f=r["facts"][item["fact"]]
            status=item["reason"] or ("仅核对披露进度" if item["metric"]=="eps" else "已核对")
            lines.append(f"- {f.get('start') or '待核'} 至 {f['period']} · {labels[item['metric']]} {fmt(f['value'])} {f.get('unit','待核')}，"
                         f"单季核算 {fmt(item['base'])}。申报 {f['filed']} · {f.get('accession','待核')} · {status}。")
    if r.get("share_checks"):
        lines.extend(["","## 公告股数核对",""])
        for x in r["share_checks"]:
            label="期末在外普通股" if x["kind"]=="ordinary_end" else "全年稀释加权股数"
            lines.append(f"- {x['period']} {label} · {x['provider']} {x['published']} · 行情源 {fmt(x['base'])} 股，披露 {fmt(x['value'])} 股。{x['url']}")
            lines.append(f"  - 采集 {x['received']} · SHA-256 {x['sha256']}")
            if "issued" in x:
                lines.append(f"  - 已发 {fmt(x['issued'])} 股减库存 {fmt(x['treasury'])} 股。期内平均 {fmt(x['average_ytd'])} 股另列。")
    if r.get("disclosure_versions"):
        lines.extend(["","## SEC 同期披露金额变化",""])
        for x in r["disclosure_versions"]:
            lines.append(f"- {x['period']} {x['tag']} {x['unit']} · {x['first']} 首见 {fmt(x['first_value'])}，{x['latest']} 最新 {fmt(x['latest_value'])}。")
    if r["industry"]:
        lines.extend(["","## 存储专题",""]+["- "+x for x in r["industry"]["facts"]+r["industry"]["risks"]])
        lines.extend(["- "+x["title"]+" "+x["url"] for x in r["industry"]["sources"]])
    if r["evidence"]:
        lines.extend(["","## 方法与原段",""]+["- "+x["ref"]+" "+x["claim"]+"。"+x["counter"] for x in r["evidence"]["method"]])
    lines.extend(["","## 反面证据与缺项",""]+["- "+x for x in r["risks"]])
    lines.extend(["- "+store.CODE_NAMES[k]+" "+x for k,x in r["issues"].items()])
    lines.extend(["","## 资料和来源",""]+["- "+x["name"]+" "+x["url"]+" · "+x["received"]+" · "+x["sha256"] for x in r["source"].values()])
    lines.extend(["","仅供研究。价格按拆股调整，未计股息与摩擦。模拟及假设均不保证成交或未来表现。"])
    return "\n".join(lines)+"\n"
