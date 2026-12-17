"""六地研究台 · 存储供需、价格传导、三大厂商与基金。只输出研究证据和可证伪情景。"""
import argparse
from price_math import decimal_value, per_share
from collections import defaultdict
import csv
from datetime import date, datetime, timedelta, timezone
import io
import json
import math
from pathlib import Path
import re
from statistics import mean, median

import memory_feeds as feed
import memory_cycles as review
from casebook import VERSION, check

ROOT = Path(__file__).resolve().parents[2]
PRODUCTS = ("DRAM", "NAND", "HBM")
CODES = {"MU.US":"美光","000660.KS":"SK 海力士","005930.KS":"三星电子","DRAM.US":"Roundhill Memory ETF"}
ALIASES = {"MU":"MU.US","000660":"000660.KS","005930":"005930.KS","DDR4":"DRAM",
           "海力士":"000660.KS","SK海力士":"000660.KS","三星":"005930.KS","美光":"MU.US"}
TEMPLATE = "date,published,sku,unit,spot,contract,bits,stock,capacity,yield_pct\n"
MONTHLY_TEMPLATE = "product," + TEMPLATE
DEFAULTS = dict(price=-20, devices=0, density=25, share=0, cost_delta=-10, fixed=10,
                variable=50, tax=25, multiple=12, multiple_delta=0, dilution=0,
                anchor=100, shares=10, exposure=100)
BOUNDS = dict(price=(-99,500), devices=(-100,500), density=(-100,1000), share=(-100,500),
              cost_delta=(-100,500), fixed=(0,500), variable=(0,500), tax=(0,100), multiple=(.1,1000),
              multiple_delta=(-99,500), dilution=(-99,500),anchor=(.001,1e12),shares=(.001,1e12),exposure=(0,100))


def issuer(x):
    check(isinstance(x,str), "请填写证券代码或产品")
    v=x.strip().upper()
    return ALIASES.get(v,v)


def sign(x):
    return "未知" if x is None else f"{x:+.2f}%"


def value(x):
    return "待核" if x is None else f"{x:,.2f}"


def visible(ref, day, strict):
    # 公告仅有日期时，从次日开始使用。无公告日的历史材料必须标为回看。
    p=ref.get("published")
    if p and p>=day:
        return False
    return not strict or bool(p and str(feed.instant(ref["collected"]).date())<day)


def change(curr, prev):
    return None if curr is None or prev in (None,0) else (curr/prev-1)*100


def scenario(overrides=None):
    """金额和股数使用同一数量级。固定支出、变动成本均为原总收入百分比。"""
    overrides={} if overrides is None else overrides
    check(isinstance(overrides,dict) and set(overrides)<=set(DEFAULTS),"存在未知情景字段")
    v={k:feed.number(overrides.get(k,x),*BOUNDS[k]) for k,x in DEFAULTS.items()}
    source=v
    v={k:decimal_value(value) for k,value in source.items()}
    scale=lambda k:1+v[k]/100
    qty=scale("devices")*scale("density")*scale("share")
    mix=v["exposure"]/100
    cost=v["variable"]/100
    overhead=v["fixed"]/100
    sales=v["anchor"]*(1-mix+mix*qty*scale("price"))
    cogs=v["anchor"]*cost*(1-mix+mix*qty*scale("cost_delta"))
    gross=sales-cogs
    profit=gross-v["anchor"]*overhead
    net=profit-max(0,profit)*v["tax"]/100
    shares=v["shares"]*scale("dilution")
    eps=per_share(net,shares)
    pe=v["multiple"]*scale("multiple_delta")
    required=100*(1/scale("price")-1)
    contribution=scale("price")-cost*scale("cost_delta")
    keep=100*((1-cost)/contribution-1) if contribution>0 and cost<1 and mix>0 else None
    return dict(inputs=source,bits=float((qty-1)*100),required_bits=float(required) if mix>0 else None,
                required_profit_bits=None if keep is None else float(keep),
                sales=float(sales),sales_change=float(change(sales,v["anchor"])),
                gross=float(gross),profit=float(profit),eps=eps,pe=float(pe),
                implied=per_share(net,shares,pe) if eps>0 else None,
                caveat="固定费用不变、无亏损税盾。成本和变动份额为假设，单一产品的价格冲击无法直接代入基金。")


def custom_rows(raw, day, strict, product=None):
    if not raw:
        return []
    check(not strict, "个人 CSV 没有外部采集凭证，严格模式请清空文件")
    check(isinstance(raw,str) and len(raw)<200000, "单份 CSV 最多 200 KB")
    rd=csv.DictReader(io.StringIO(raw.lstrip("\ufeff")), strict=True)
    columns=TEMPLATE.strip().split(",")
    check(rd.fieldnames in (columns, ["product"]+columns),"请使用模板列顺序")
    result=[]
    identity=None
    last=""
    for r in rd:
        d,p=feed.iso(r["date"]),feed.iso(r["published"])
        check(None not in r and d<=p and d[:7]>last and len(result)<360, "每月仅一行，按月顺排，发布日期不得早于资料日")
        last=d[:7]
        check(None not in r.values(),"请核对月报列数，缺值请保留空列")
        selected,binding=review.bind(r["sku"],r.get("product"),product)
        current=r["sku"],r["unit"],selected
        check(all(re.fullmatch(r"[\w /×.+-]{1,55}",item) and item.strip() for item in current[:2]) and
              identity in (None,current),"请保持同一规格、币种和计量单位")
        identity=current
        if p>=day:
            continue
        v={k:feed.number(r[k],0,100 if k=="yield_pct" else 1e15) if r[k] else None
           for k in columns[4:]}
        check(v["spot"]!=0 and v["contract"]!=0 and any(z is not None for z in v.values()), "价格必须大于零，缺项请留空")
        result.append(dict(period=d,published=p,sku=r["sku"],unit=r["unit"],product=selected,binding=binding,**v))
    out=[]
    for i,row in enumerate(result):
        prior=result[i-1] if i and result[i-1]["period"][:7]==feed.month(row["period"],-1)[:7] else {}
        out.append(dict(row,changes={k:change(row[k],prior.get(k)) for k in columns[4:]}))
    return out


def lead_test(spot, contract):
    """同步和滞后 1、2、3 月，不补空，不选择最优窗口。"""
    out=[]
    windows=list(review.lag_windows(spot, contract))
    for lag in range(4):
        detail=[x for x in windows if x["lag"]==lag]
        pairs=[(x["spot"],x["contract"]) for x in detail]
        fell=[b for a,b in pairs if a<0]
        others=[b for a,b in pairs if a>=0]
        out.append(dict(lag=lag,windows=detail,pairs=len(pairs),declines=len(fell),follow=sum(y<0 for y in fell),
                        flat=sum(y==0 for y in fell), opposite=sum(y>0 for y in fell),
                        decline_mean=mean(fell) if fell else None, other_n=len(others),
                        other_mean=mean(others) if others else None))
    return out


def elasticity(pairs):
    """仅报告降价段销量联动。按涨跌幅复合检验能否抵消；中位数不暗示供需求解已识别。"""
    observed=[]
    for d,q,p in pairs:
        if q is None or p is None or p>=0 or q<=-100 or p<=-100:
            continue
        eq=math.log1p(q/100)/math.log1p(p/100)
        observed.append(dict(period=d,bits=q,price=p,implicit=eq,revenue=100*((1+p/100)*(1+q/100)-1)))
    n=len(observed)
    return dict(count=n,up=sum(y["bits"]>0 for y in observed),both_down=sum(y["bits"]<0 for y in observed),
                offset=sum(y["revenue"]>=0 for y in observed),
                median=median(y["implicit"] for y in observed) if n else None,rows=observed)


def _source(ref, period, published=None, url=None):
    return dict(title=ref["title"],url=feed.validlink(url or ref["url"]),period=period,
                published=published or ref["published"],collected=ref["collected"],sha256=ref["sha256"],
                scope="人工核对字段摘要" if ref.get("manual") else "采集响应")


BASE = {"server_share":50, "phone_share":25, "server_units":0, "server_bits":0,
        "phone_units":0,"phone_bits":0,"pc_units":0,"pc_bits":0,"wafer":0,
        "before":20,"after":20,"productivity":0,"pass_before":80,"pass_after":80,
        "gpu_before":8,"gpu_after":8,"memory_before":180,"memory_after":180,
        "assembly":0}


def balance(product, user=None):
    """基期位元需求和供应分别归一，测算相对变化，不用销售额假冒位元份额。"""
    user={} if user is None else user
    check(isinstance(user,dict) and set(user)<=set(BASE),"供需情景字段有误")
    limits = {"server_share":(0,100),"phone_share":(0,100),"before":(.01,99.99),
              "after":(0,100),"pass_before":(.01,100),"pass_after":(0,100),
              "gpu_before":(1,8192),"gpu_after":(1,8192),"memory_before":(.01,1e5),"memory_after":(.01,1e5)}
    keys={"wafer","productivity","pass_before","pass_after","server_units"}
    if product!="NAND":
        keys.update(("before","after"))
    if product=="HBM":
        keys.update(("gpu_before","gpu_after","memory_before","memory_after","assembly"))
    else:
        keys.update(("server_share","phone_share","server_bits","phone_units","phone_bits","pc_units","pc_bits"))
    check(not set(user)-keys,"所选产品与输入字段不匹配")
    v={k:feed.number(user.get(k,BASE[k]),*limits.get(k,(-100,1000))) for k in sorted(keys)}
    scale=lambda k: 1+v[k]/100
    if product=="HBM":
        check(v["gpu_before"].is_integer() and v["gpu_after"].is_integer(), "每台卡数需为整数")
        ratio=v["gpu_after"]*v["memory_after"]/(v["gpu_before"]*v["memory_before"])
        demand=scale("server_units")*ratio
        mix=v["after"]/v["before"]
        parts={"HBM 设备":(demand-1)*100}
    else:
        w={"server":v["server_share"],"phone":v["phone_share"]}
        w["pc"]=100-w["server"]-w["phone"]
        check(w["pc"]>=0,"基期服务器和手机需求份额合计不可超过 100%")
        parts={k:(scale(k+"_units")*scale(k+"_bits")-1)*weight for k,weight in w.items()}
        demand=1+sum(parts.values())/100
        mix=(100-v["after"])/(100-v["before"]) if product=="DRAM" else 1.
    fab=scale("wafer")*mix*scale("productivity")*v["pass_after"]/v["pass_before"]
    supply=min(fab,scale("assembly")) if product=="HBM" else fab
    return dict(inputs=v,demand=(demand-1)*100,output=(fab-1)*100,supply=(supply-1)*100,gap=(demand-supply)*100,
                parts=parts, constrained=supply<fab,
                caveat="全部为用户情景。基期有效供需各设为 100，差值是增速差，未考虑原有库存、预定长约和交付时滞。"
                       "预填良率仅演示，未使用媒体传闻。")


def sequential(rows, r, code):
    """仅用于描述季度金额环比。按财季序号验证美光的 52/53 周会计季度。"""
    if not rows:
        return {}
    prev=rows[-1]
    if code=="MU.US":
        a,b=[int(x["quarter"][2:6])*4+int(x["quarter"][-1]) for x in (prev,r)]
        if b-a!=1:
            return {}
    elif feed.month(prev["period"],3)!=r["period"]:
        return {}
    return {k:change(r.get(k),prev.get(k)) for k in ("sales","inventory","capex")}


def finance(db, code, day, strict, cite, issuer_facts):
    batch=db[code]
    rows=[]
    for r in batch["rows"]:
        ref=r.get("ref",batch["ref"])
        if r["period"]>day or not visible(dict(ref,published=r["published"]),day,strict):
            continue
        item={k:v for k,v in r.items() if k not in ("ref","url")}
        item["cite"]=cite(_source(ref,r["period"],r["published"],r.get("url")))
        item["changes"]=sequential(rows,r,code)
        rows.append(item)
    specifics=[]
    if code=="000660.KS":
        for r in issuer_facts:
            if r["symbol"]==code and r["period"]<=day and visible(r,day,strict):
                x=r["facts"]
                ref=feed.source("SK 海力士 · 合并业绩",r["url"],r["collected"],r["sha256"],r["published"])
                specifics.append(dict(period=r["period"],revenue=x["revenue"],operating=x["operating"],
                                      cite=cite(_source(ref,r["period"]))))
    else:
        for r in db["mu_mix" if code=="MU.US" else "sam_mix"]:
            if r["period"]<=day and visible(r["ref"],day,strict):
                specifics.append({**{k:v for k,v in r.items() if k not in ("ref","announcement")},
                                  "cite":cite(_source(r["ref"],r["period"]))})
    return dict(code=code, rows=rows, detail=specifics)


def observations(p, day, strict, product, cite):
    rows=[]
    for rec in p["rows"]:
        if (product=="HBM" or rec["period"]>day or rec["change"] is None or
            (rec["kind"] in ("mlc","tlc"))!=(product=="NAND")):
            continue
        ref=p["refs"][rec["source"]]
        if strict:
            # 汇编缺可核首发日，不能充当严格历史行情；当前变化还依赖上月汇编。
            continue
        if rec["source"]=="history_weekly.csv" and rec["seen"]>=day:
            continue
        if rec["source"]=="prices.csv" and rec["seen"]>day:
            continue
        if ref.get("published") and ref["published"]>=day:
            continue
        c=cite(_source(ref,rec["period"],url=rec["url"]))
        rows.append(dict(kind=rec["kind"], name=feed.PRICE_NAMES[rec["kind"]], period=rec["period"],
                         previous=rec["previous"], change=rec["change"], seen=rec["seen"],
                         feed=rec["source"], cite=c))
    return sorted(rows,key=lambda r:(r["period"],r["kind"]))


def match_issuer(q):
    k=issuer(q)
    check(k in CODES or k in PRODUCTS, "请选美光、海力士、三星、DRAM.US 或存储产品")
    return k



def cycle(prices, custom, day, product):
    now={}
    for r in prices:
        now[r["kind"]]=r
    a,b=({"DRAM":("d4","pc"),"NAND":("tlc","mlc"),"HBM":(None,None)})[product]
    ap,bp=now.get(a,{}),now.get(b,{})
    combined={}
    for r in prices:
        combined.setdefault(r["period"][:7],{})[r["kind"]]=r["change"]
    tests=[]
    note="HBM 没有可核的同规格连续现货及合约序列。"
    label="缺少完整对照"
    if a and b:
        note=("DDR4 现货与 PC 合约速度、交期和取样不同，仅供方向检验。"
              if product=="DRAM" else "512Gb TLC 晶圆与 128Gb MLC 合约规格不同，禁止计算配对传导。")
        if product=="DRAM":
            tests=lead_test({k:v.get(a) for k,v in combined.items()},{k:v.get(b) for k,v in combined.items()})
            common=[k for k,v in combined.items() if a in v and b in v and k<day[:7]]
            if common:
                t=combined[max(common)]
                left,right=t[a],t[b]
                state="分化" if left*right<0 else "同降" if max(left,right)<0 else "同升" if min(left,right)>0 else "有一项持平"
                label=max(common)+" 现货与合约"+state
    phase="供需未定"
    if custom:
        x=custom[-1]["changes"]
        pc=x["contract"]
        bits=x["bits"]
        stock=x["stock"]
        if None not in (pc,bits,stock):
            if pc<0 and bits<0 and stock>0:
                phase="价量齐跌、库存积压"
            elif pc<0 and bits>0 and stock<0:
                phase="降价去库"
            elif pc>0 and bits>0 and stock<0:
                phase="量价齐升、库存下降"
            else:
                phase="信号分歧"
        tests=lead_test({r["period"][:7]:r["changes"]["spot"] for r in custom},
                        {r["period"][:7]:r["changes"]["contract"] for r in custom})
        label="自备同规格 · "+custom[-1]["sku"]
        note="自备数据按月计算，假设规格与单位一致，未确认外部采集时间。"
    last=custom[-1]["period"] if custom else None
    age=(date.fromisoformat(day)-date.fromisoformat(last)).days if last else None
    stale=bool(last and age>review.MAX_AGE)
    historical=phase
    if stale:
        phase="供需未定"
        note+=f" 自备月报已过期（{age} 天），历史阶段仅供复核。"
    if custom and custom[-1]["binding"]=="旧模板手选":
        note+=" 旧模板未声明品类，按本次手选产品解释，建议补 product 列。"
    return dict(spot=ap,contract=bp,comparison=label,phase=phase,note=note,lead=tests,
                sample_end=last,age=age,stale=stale,historical_phase=historical)


def report(root, q, day, product=None, strict=False, demo=False, inputs=None, custom="", stress=None, market=None):
    root=Path(root).resolve()
    symbol=match_issuer(q)
    product=product or (symbol if symbol in PRODUCTS else "DRAM")
    check(product in PRODUCTS and (symbol not in PRODUCTS or product==symbol),"产品与研究对象不一致")
    check(isinstance(strict,bool) and isinstance(demo,bool),"模式参数有误")
    day=feed.iso(day)
    check(day<=str(datetime.now(timezone.utc).date()+timedelta(days=1)), "未来日期无法验证")
    check(not demo or not custom, "模拟模式不读取个人文件")
    db=feed.archived(root)
    updates,warnings={},[]
    if not demo:
        db,updates,warnings=feed.merge(root,db,day,strict)
    issuer_facts=json.loads((root/"zettaranc-research"/"data"/"public-facts.json").read_text("utf8"))
    sources=[]
    def cite(s):
        if s not in sources:
            sources.append(s)
        return sources.index(s)+1
    manual=custom_rows(custom,day,strict,product)
    check(not custom or manual,"资料日之前没有已发布的自备数据，请检查日期")
    prices=observations(db["prices"],day,strict,product,cite)
    conditions=cycle(prices,manual,day,product)
    history=[]
    if product!="HBM":
        for k in ("history","proxy"):
            for r in db[k]:
                if r["period"]<=day and visible(r["ref"],day,strict):
                    q_change,p_change=r[product]
                    history.append(dict(period=r["period"],bits=q_change,price=p_change,
                                        measured=k=="history",cite=cite(_source(r["ref"],r["period"]))))
    data=elasticity([(r["period"],r["bits"],r["price"]) for r in history if r["measured"]])
    personal=elasticity([(x["period"],x["changes"]["bits"],x["changes"]["contract"]) for x in manual])
    company={code:finance(db,code,day,strict,cite,issuer_facts) for code in CODES if code!="DRAM.US"}
    hbm=[]
    for r in db["hbm"]:
        if r["period"]<=day and visible(r["ref"],day,strict) and (
                r["ref"]["published"] or str(feed.instant(r["ref"]["collected"]).date())<=day):
            hbm.append({**{k:v for k,v in r.items() if k!="ref"},"cite":cite(_source(r["ref"],r["period"]))})
    ledger={}
    for row in db["fund"]:
        if row["period"]<=day and visible(row["ref"],day,strict):
            ledger[row["period"]]=row
    holdings=[]
    shock=None
    if stress is not None:
        check(isinstance(stress,dict) and set(stress)<=set(feed.NAMES),"未知基金成分")
        shock={k:feed.number(v,-100,1000) for k,v in stress.items()}
    for period,r in sorted(ledger.items()):
        holdings.append(review.holding(r,shock,day,cite(_source(r["ref"],period))))
    if symbol=="DRAM.US":
        check(not inputs,"请在公司研究中使用单股盈利假设")
        economic=None
    else:
        economic=scenario(inputs)
    evidence=[]
    for r in db["terminal"]:
        if r["period"]<=day and visible(r["ref"],day,strict):
            evidence.append({**{k:v for k,v in r.items() if k!="ref"},"cite":cite(_source(r["ref"],r["period"]))})
    evidence.sort(key=lambda x:x["period"],reverse=True)
    historical=review.archive(root,day,product,strict,history,cite,visible,_source,elasticity)
    if historical.get("warning"):
        warnings.append(historical["warning"])
    pressure=balance(product,market)
    facts=[]
    risks=list(warnings)
    if symbol=="DRAM.US":
        if holdings:
            x=holdings[-1]
            if x["stale"]:
                risks.append(f'持仓表相距 {x["age"]} 天，超过七天，仅按历史持仓演练，不代表当前仓位。')
            if x["unmatched"]:
                risks.append("所填冲击在该期没有映射，未计入贡献："+"、".join(x["unmatched"])+"。")
            if shock and x["omitted"]:
                risks.append("未设置冲击的映射成分："+"、".join(x["omitted"])+"，不按零收益解释。")
            facts.append(f'{x["period"]} 持仓表三大厂合计 {x["selected"]:.2f}%，已识别权益与互换净敞口 {x["mapped"]:.2f}%。〔{x["cite"]}〕')
            if x["contribution"] is not None:
                facts.append(f'冲击对象净敞口 {x["affected"]:.2f}%，占已映射绝对敞口 {value(x["coverage"])}%，'
                             f'已指定成分合计贡献 {x["contribution"]:+.2f} 个百分点。')
        else:
            risks.append("无可用持仓表，不能测算基金集中度。")
        risks.append("直接持股、存托凭证和互换按发行人合并。抵押品、费用、汇率和冲击未指定的成分未纳入情景。")
    if symbol in company:
        x=company[symbol]
        if x["detail"]:
            r=x["detail"][-1]
            if (date.fromisoformat(day)-date.fromisoformat(r["period"])).days>180:
                risks.append("距离最新已收录业务数据期末超过 180 天，请核对后续报告。")
            if symbol=="MU.US":
                label=f'美光 DRAM 与 NAND 季度收入分别为 {r["DRAM"]:,}、{r["NAND"]:,} 百万美元。'
            elif symbol=="005930.KS":
                label=f'三星存储业务收入 {r["memory"]:,.0f} 十亿韩元，合并库存 {r["inventory"]:,.1f} 十亿韩元。'
            else:
                label=f'海力士季度合并收入 {r["revenue"]:,.1f} 十亿韩元，营业利润率 {100*r["operating"]/r["revenue"]:.2f}%。'
            facts.append(r["period"]+" "+label+f'〔{r["cite"]}〕')
        else:
            risks.append("该公司的细分业务或季度公告尚不可用。")
        if x["rows"]:
            r=x["rows"][-1]
            facts.append(f'{r["period"]} 合并库存 {value(r["inventory"])}、资本开支 {value(r["capex"])} {r["unit"]}。〔{r["cite"]}〕')
        else:
            risks.append("该公司的库存与资本开支在当前截点无法确认。")
        risks.append("合并库存是账面金额。存储业务成本、产品组合、代工及其他业务会影响跨厂比较。")
    for k in ("spot","contract"):
        x=conditions[k]
        if x:
            facts.append(f'{x["period"]} {x["name"]}较 {x["previous"]} 变化 {sign(x["change"])}。〔{x["cite"]}〕')
            if (date.fromisoformat(day)-date.fromisoformat(x["period"])).days>45:
                risks.append(x["name"]+"距资料日超过 45 天。")
    if product=="HBM":
        for x in hbm:
            if x["category"]=="share":
                facts.append("2026 年第三季度 HBM 营收份额估计 · "+
                             "、".join(CODES[k]+f" {v}%" for k,v in x["share"].items())+f'。〔{x["cite"]}〕')
            elif x["category"]=="capacity":
                facts.append("三大厂 HBM 占 DRAM 投片 / 位元供应的年末估计 · "+
                             "、".join(f"{y} 年 {a}% / {b}%" for y,a,b in zip(x["years"],x["wafer"],x["output"]))+
                             f'。〔{x["cite"]}〕')
            else:
                facts.append(f'2026 年 9 月展望估计 {x["year"]} 年 HBM 混合均价同比 {sign(x["change"])}。〔{x["cite"]}〕')
        risks.append("投片份额、位元份额与营收份额口径不同，均无法据此反算真实良率。混合均价预测不能当作已执行价格。")
    if data["count"]:
        facts.append(f'海力士 2015–2020 年已收录的 {product} 降价季有 {data["count"]} 个，'
                     f'其中 {data["both_down"]} 个量价齐跌，{data["offset"]} 个出货增长抵消了降价。')
    if manual:
        facts.append(f'自备资料 {manual[-1]["period"]} · '+conditions["phase"]+"。")
    if evidence and product=="HBM":
        risks.append("已核材料未提供三家厂商同口径的量产良率与逐客户成交价。测试和量产、晶圆与封装良率需分别验证。")
    risks.append(conditions["note"])
    if not manual or conditions["stale"] or len(manual)<2 or any(
            r[k] is None for r in manual[-2:] for k in ("bits","stock","capacity","yield_pct")) or (
            manual[-2]["period"][:7]!=feed.month(manual[-1]["period"],-1)[:7]):
        risks.append("缺少近期同规格连续的出货、库存、产能和良率验证，整条产业链阶段仍待核。")
    risks.append("需求、供给、竞争和产品升级同时变化。企业的量价联动不等于可识别的需求价格弹性。")
    if strict:
        risks.append("严格日截点排除首发日未知、当日才公告或尚未在此前采集的资料。")
    else:
        risks.append("当前为事后回看。未核实首发日的价格汇编、基金表和韩国库存不代表当时可获。")
    present=(bool(holdings) if symbol=="DRAM.US" else bool(company[symbol]["detail"] or company[symbol]["rows"])
             if symbol in company else bool(prices or manual or (hbm and product=="HBM")))
    result=dict(version=VERSION,symbol=symbol,product=product,day=day,strict=strict,demo=demo,
                status="部分可核" if present else "对象证据不足",facts=facts,risks=risks,sources=sources,
                historical=historical,
                prices=prices,cycle=conditions,company=company,history=history,elasticity=data,auxiliary=manual,
                user_elasticity=personal,scenario=economic,market=pressure,terminal=evidence,hbm=hbm,fund=holdings,stress=shock,updates=updates)
    result["fingerprint"]=feed.digest(feed.serial(result))
    return result


def summary(root,q,day,strict=False,demo=False):
    if not isinstance(q,str) or issuer(q) not in set(CODES)|set(PRODUCTS):
        return dict(symbol=q,day=day,product=None,status="未覆盖",facts=[],risks=["该对象不在存储专题内。"],sources=[])
    return _compact(report(root,q,day,strict=strict,demo=demo))


def _compact(result):
    result=dict(result)
    ids=list(dict.fromkeys(int(x) for s in result["facts"] for x in re.findall("〔([0-9]+)〕",s)))
    result["sources"]=[result["sources"][n-1] for n in ids]
    result["facts"]=[re.sub(r"〔([0-9]+)〕",lambda t:f"〔{ids.index(int(t[1]))+1}〕",s) for s in result["facts"]]
    keep=("symbol","day","product","status","facts","risks","sources","fingerprint")
    return {k:result[k] for k in keep}


def record(root,q,day,strict=False,demo=False,product=None):
    """为同一份研究记录提供可序列化的证据快照。基金档案仅作对照，不合并至可下单仓位。"""
    if not isinstance(q,str) or issuer(q) not in set(CODES)|set(PRODUCTS):
        return dict(summary(root,q,day,strict,demo),strict=strict,fund=None,cycle=None,historical=[])
    report_data=report(root,q,day,product=product,strict=strict,demo=demo)
    latest=None
    if report_data["symbol"]=="DRAM.US" and report_data["fund"]:
        x=report_data["fund"][-1]
        ref=report_data["sources"][x["cite"]-1]
        latest={k:x[k] for k in ("period","selected","mapped","components","stale","age")}
        latest.update({k:ref[k] for k in ("collected","published","url","sha256")})
        latest.update(source_scope="已识别持股、存托凭证和互换的净敞口。仅作档案回看。",eligible=False)
    return dict(_compact(report_data),strict=strict,fund=latest,
                cycle={k:report_data["cycle"][k] for k in ("phase","comparison","note")},
                historical=report_data["historical"]["groups"])


def markdown(r):
    a=r["scenario"]
    e=r["elasticity"]
    c=r["cycle"]
    parts=[f'# 存储产业研究 · {r["symbol"]} · {r["day"]}', "",
           r["product"]+" · "+r["status"]+" · "+("严格日截点" if r["strict"] else "事后回看"),
           "","## 证据与反证","", *["- "+s for s in r["facts"]],"",
           *["- "+s for s in r["risks"]],"","## 价格传导","", c["comparison"]+" · "+c["phase"],
           "", "|滞后月数|配对|现货下降|合约续降|持平|上涨|", "|---|---|---|---|---|---|"]
    parts.extend(f'|{x["lag"]}|{x["pairs"]}|{x["declines"]}|{x["follow"]}|{x["flat"]}|{x["opposite"]}|'
                 for x in c["lead"])
    parts+=["","## 降价与出货","",f'历史降价季度 {e["count"]} 个，量增 {e["up"]} 次，量价齐跌 {e["both_down"]} 次，'
            f'量价相乘未降 {e["offset"]} 次。同期出货和均价的对数变化比中位数 {value(e["median"])}。']
    parts+=review.notes(r["historical"])
    b=r["market"]
    parts+=["","## 终端需求和供给情景","",f'需求 {sign(b["demand"])}，可交付供应 {sign(b["supply"])}，增速相差 {value(b["gap"])} 个百分点。',
            b["caveat"],"参数 "+json.dumps(b["inputs"],ensure_ascii=False),"",
            *[f'- {x["period"]} · {x["label"]} · {x["segment"]} · {x["scope"]} · {x["text"]}。{x["caution"]}〔{x["cite"]}〕' for x in r["terminal"]]]
    if r["symbol"]!="DRAM.US":
        parts+=["","## 自设情景 · 独立于公司公告","",
                "原始假设（字段含义见使用指南）","", "`"+json.dumps(a["inputs"],ensure_ascii=False)+"`",
                "",f'预计出货变化 {sign(a["bits"])}，收入变化 {sign(a["sales_change"])}，'
                f'保收入所需出货变化 {sign(a["required_bits"])}，保毛利额所需变化 {sign(a["required_profit_bits"])}。',
                f'每股盈利 {value(a["eps"])}，给定倍数下每股价值 {value(a["implied"])}。'+a["caveat"]]
    if r["fund"]:
        t=r["fund"][-1]
        parts+=["",f'## DRAM.US 按发行人归并 · {t["period"]}',"","|代码|直接或存托凭证 %|互换 %|合计 %|",
                "|---|---|---|---|",*[f'|{k}|{x["direct"]}|{x["swap"]}|{x["combined"]}|' for k,x in t["components"].items()]]
        if r["stress"]:
            parts+=["","自设冲击 % · "+json.dumps(r["stress"])]
    parts+=["","## 原始出处",""]
    for i,s in enumerate(r["sources"]):
        url=s["url"].replace("(","%28").replace(")","%29")
        parts.append(f'{i+1}. [{s["title"]}]({url}) · {s["period"]} · 发布 {s["published"] or "待核"} · 采集 {s["collected"]}')
    parts+=["","研究指纹 "+r["fingerprint"],"完整序列、输入、来源和摘要见同次 JSON 导出。仅作研究。"]
    return "\n".join(parts)+"\n"


def dispatch(root,action,obj):
    check(type(obj) is dict and isinstance(obj.get("demo"),bool),"请指定模拟或个人模式")
    if action=="memory215.refresh":
        check(not obj["demo"] and obj.get("confirmed") is True,"个人模式确认后才能访问网络")
        return feed.refresh(Path(root).resolve())
    check(action=="memory215.report", "未知存储研究操作")
    try:
        r=report(root,obj.get("q","DRAM.US"),obj.get("day") or str(datetime.now(timezone.utc).date()),
                 obj.get("product"),obj.get("strict",False),obj["demo"],obj.get("inputs"),
                 obj.get("custom",""),obj.get("stress"),obj.get("market"))
    except (TypeError, KeyError, AttributeError, OverflowError, csv.Error, IndexError) as e:
        raise ValueError("存储输入异常，请检查字段、单位和资料格式。") from e
    r["markdown"]=markdown(r)
    return r


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--q",default="DRAM.US")
    cli.add_argument("--day")
    cli.add_argument("--product",choices=PRODUCTS)
    cli.add_argument("--strict",action="store_true")
    cli.add_argument("--demo",action="store_true")
    cli.add_argument("--refresh",action="store_true",help="确认联网并建立新批次")
    cli.add_argument("--csv",type=Path,help="同规格月度数据")
    cli.add_argument("--params",type=Path,help="自设情景 JSON，含 inputs、stress 和 market")
    cli.add_argument("--out",type=Path,help="创建独立报告目录")
    args=cli.parse_args()
    try:
        if args.refresh:
            check(not args.demo,"离线演示不能联网")
            print(json.dumps(feed.refresh(ROOT), ensure_ascii=False))
        check(not args.demo or not args.csv,"模拟模式不能导入个人数据")
        params=json.loads(args.params.read_text("utf-8-sig")) if args.params else {}
        check(type(params) is dict and set(params)<=set(("inputs","stress","market")),"情景文件只接受 inputs、stress 和 market")
        r=dispatch(ROOT,"memory215.report",dict(q=args.q,day=args.day,product=args.product,strict=args.strict,
                   demo=args.demo, custom=args.csv.read_text("utf-8-sig") if args.csv else "",**params))
        print(r["symbol"],r["day"],r["status"])
        print("\n".join(r["facts"]+r["risks"]))
        if args.out:
            args.out.mkdir(exist_ok=False,parents=True)
            (args.out/"report.md").write_bytes(r["markdown"].encode("utf8"))
            (args.out/"report.json").write_bytes(feed.serial(r))
            (args.out/"template.csv").write_bytes(MONTHLY_TEMPLATE.encode("utf-8-sig"))
    except (OSError, ValueError, csv.Error) as e:
        cli.error(str(e))


if __name__=="__main__":
    main()
