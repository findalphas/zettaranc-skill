"""同一证券、同一批次的量价、披露、预期及三情景。所有计算使用原币原单位。"""
from datetime import date, timedelta
from calendar import monthrange
from statistics import mean
from fractions import Fraction
import re
import engine
import simulation_calendar
import company_store as store
from company_feeds import identify, need, number, calendar_day, local_day
from price_math import per_share, decimal_value, price_product, pct


def ratio(a,b,scale=100):
    return float(decimal_value(a)*decimal_value(scale)/decimal_value(b)) if a is not None and b is not None and b>0 else None


def growth(a,b):
    return (a/b-1)*100 if a is not None and b is not None and b>0 else None


def eps_change(new,old):
    """EPS 由盈转亏或基数非正时仅看绝对额。"""
    return growth(new,old) if new is not None and new>=0 else None


def fmt(x):
    return "待核" if x is None else f"{x:,.2f}"


def completed(batch,key,day,calendar=None):
    s=batch["identity"]
    stamp=store.decode_time(batch["sources"][key]["received"])
    final=local_day(stamp.timestamp(),s)
    # session 返回项目年表定义的日线可用时刻，已经包含收盘后的等待时间。
    if day>final:
        return False
    times=simulation_calendar.session(s["region"],date.fromisoformat(day),calendar or {})
    if day<final:
        # 内置和自备年表都排除已知休市。无年表的历史日线保留，技术分析另标未核。
        return times is None or bool(times)
    return bool(times and stamp>=times[-1])


def bars(batch,key,day,calendar=None):
    raw=batch["data"].get(key,{}).get("bars",[])
    return [x for x in raw if x["date"]<=day and completed(batch,key,x["date"],calendar)]


def engine_rows(items):
    return [dict(date=x["date"],o=x["open"],c=x["close"],h=x["high"],l=x["low"],v=x["volume"],
        turnover=None,breadth=None,amv=None,needle=None,yellow=None,white=None,chip_low=None,chip_high=None,holders=None)
        for x in items]


def technical(rows,base,region,calendar=None):
    """对照缺口前后分别预热，保留整段价格回撤的统计范围。"""
    result=dict(signal="资料不足",stage="待辨",relative=None,environment="待核",events=[],checks=[],risks=[])
    if not rows:
        result["risks"].append("未取得已收盘的日线，不能计算价格或形态。")
        return result
    high=0
    worst=0
    for item in rows[-252:]:
        high=max(high,item["close"])
        worst=min(worst,growth(item["close"],high))
    end=rows[-1]["date"]
    inputs=[{r["date"]:r for r in block if r["date"]<=end} for block in (rows,base)]
    days=sorted(set(inputs[0])|set(inputs[1]))
    cutoff=0
    market_after=""
    missing=0
    unverified=False
    first=date.fromisoformat(days[max(0,len(days)-340)])
    last=date.fromisoformat(end)
    for i in range((last-first).days+1):
        actual=first+timedelta(days=i)
        market=simulation_calendar.session(region,actual,calendar or {})
        d=actual.isoformat()
        if market is None:
            unverified=True
        if (market or d in inputs[0]) and d not in inputs[1]:
            market_after=d
        if (market or d in inputs[1]) and d not in inputs[0]:
            missing+=1
            cutoff=sum(k<=d for k in days)
    result.update(last=end,drawdown=worst,count=len(rows),close=rows[-1]["close"],missing=missing)
    if unverified:
        result["risks"].append("部分日期缺交易所年表，信号仅按可见日线演示。")
    if missing:
        result["risks"].append("发现缺失交易日，形态只用最后一个缺口之后的日线。")
    x=engine_rows([inputs[0][d] for d in days[cutoff:] if d in inputs[0]])
    y=engine_rows([inputs[1][d] for d in days if d>market_after and d in inputs[1]])
    market=engine.indicators(y)
    mode="cn" if region=="CN" else "other"
    same=market.get(end)
    if same and len(y)>=61 and all(d in inputs[1] for d in days[-61:]):
        status,description,warning=engine.environment(same,None,mode)
        result.update(environment=status,market_detail=description)
        result["risks"].append(warning)
    else:
        result["risks"].append("缺同日基准或对照缺行，市场状态留空。")
        market={}
    engine.indicators(x)
    if len(x)<91:
        result["risks"].append("连续量价不足 91 根，不产生新信号。")
        return result
    engine.signals(x,market,{},mode)
    r=x[-1]
    if market and x[-21]["date"]==y[-21]["date"]:
        result["relative"]=r["r20"]-same["r20"]
    active=r.get("active")
    result.update(signal=active["type"] if active else "无有效序列",day_move=r["chg"],stage=r["stage"],
                  j=r["j"],ma20=r["ma20"],ma60=r["ma60"],change20=r["r20"],
                  line=active["line"] if active else None,
                  checks=[dict(label=k,passed=ok,evidence=msg,counter=counter) for k,(ok,msg,counter) in r["tests"].items()],
                  conditions=r["checks"])
    for i,v in enumerate(x[90:],90):
        if not v.get("today") or not v.get("active"):
            continue
        later=x[i+20] if i+20<len(x) else None
        result["events"].append(dict(day=v["date"],label=v["active"]["type"],line=v["active"]["line"],
            end=later["date"] if later else None,change=growth(later["c"],v["c"]) if later else None))
    return result


def financial(batch,day,risks):
    content=batch["data"]
    eps={x["period"]:x for x in content.get("earnings",[])}
    results=[]
    for interval in ("annual","quarterly"):
        group=[]
        records=list(content.get(interval,[]))
        if interval=="annual" and batch["identity"]["region"]=="CN":
            # 年报序列漏掉最近财年时，只从同年度累计报表和独立的每股数据恢复可比字段。
            latest=max((x["period"] for x in records),default="")
            for row in content.get("income",[]):
                period=row["period"]
                e=eps.get(period,{})
                if (not period.endswith("-12-31") or period<=latest or row["published"]>day or period>day
                        or row["currency"]!="CNY" or not row.get("sales") or row.get("income") is None
                        or not e.get("unit_shares") or not e.get("unit_sales") or e.get("eps") is None):
                    continue
                factor=row["sales"]/e["unit_sales"]
                unit=min((1,1000,1000000),key=lambda scale:abs(factor/scale-1))
                implied=e["eps"]*e["unit_shares"]*unit
                if (abs(factor/unit-1)>.002 or abs(row["income"]-implied)>.01*abs(row["income"])):
                    continue
                records.append(dict(period=period,currency="CNY",sales=row["sales"],income=row["income"],
                                    common=row["income"],partial=True,basis="当地累计及独立稀释股数"))
                risks.append("年报序列缺最新财年，采用当地年度累计并以收入及稀释每股数交叉核对。现金流和资产负债留空。")
                latest=period
        for rec in sorted(records,key=lambda x:x["period"]):
            if rec["period"]>day:
                continue
            x=dict(rec)
            if x.get("revenue") is not None:
                x["sales"]=x["revenue"]
            if interval=="annual" and x["period"] in eps:
                row=eps[x["period"]]
                factor=ratio(x.get("sales"),row.get("unit_sales"),1)
                if factor is not None and any(abs(factor/n-1)<0.002 for n in (1,1000,1000000)):
                    x["eps"]=row.get("eps")
                    if row.get("unit_shares") and row["unit_shares"]>0:
                        x["diluted"]=row["unit_shares"]*min((1,1000,1000000),key=lambda k:abs(factor/k-1))
                else:
                    risks.append("同年度营收或单位无法对齐，停用来源网页的稀释每股数据。")
            if x.get("fcf") is None and x.get("ocf") is not None and x.get("capex") is not None:
                x["fcf"]=x["ocf"]-abs(x["capex"])
            sales=x.get("sales")
            x.update(gross_pct=ratio(x.get("gross"),sales),op_pct=ratio(x.get("operating"),sales),
                     net_pct=ratio(x.get("income"),sales),conversion=ratio(x.get("ocf"),x.get("income")),
                     leverage=ratio(x.get("liabilities"),x.get("assets")),rd_pct=ratio(x.get("rd"),sales),
                     liquidity=ratio(x.get("current_assets"),x.get("current_liabilities"),1),
                     fcf_pct=ratio(x.get("fcf"),sales))
            for prev in reversed(group):
                if prev["currency"]!=x["currency"]:
                    continue
                elapsed=(date.fromisoformat(x["period"])-date.fromisoformat(prev["period"])).days
                if 340<=elapsed<=390:
                    x["year_pct"]=growth(sales,prev.get("sales"))
                    x["profit_pct"]=growth(x.get("income"),prev.get("income"))
                    x["stock_pct"]=growth(x.get("inventory"),prev.get("inventory"))
                    if interval=="annual":
                        if x.get("inventory") is not None and prev.get("inventory") is not None:
                            x["inventory_days"]=ratio(mean([x["inventory"],prev["inventory"]]),x.get("cost"),elapsed)
                        if x.get("equity") is not None and prev.get("equity") is not None:
                            x["roe"]=ratio(x.get("common"),mean([x["equity"],prev["equity"]]))
                    break
            group.append(x)
        results.append(group)
    if results[0]:
        last=results[0][-1]
        if (last.get("stock_pct") is not None and last.get("year_pct") is not None
                and last["stock_pct"]>last["year_pct"]):
            risks.append("年末库存金额增速高于营收，需拆分备货、成本与滞销影响。")
        if last.get("conversion") is not None and last["conversion"]<80:
            risks.append("经营现金流不足净利的八成，请核查应收、预付款和存货。")
        if last.get("fcf") is not None and last["fcf"]<0:
            risks.append("年度自由现金流为负，扩产回报和融资需求待核。")
    return results


DEFAULTS=dict(growth=5,margin=None,dilution=0,pe=15,stress=15,margin_stress=3,discount=10,terminal=2)
LIMITS=dict(growth=(-80,250),margin=(-100,100),dilution=(-50,300),pe=(1,300),stress=(0,50),
            margin_stress=(0,30),discount=(1,70),terminal=(-10,20))


def settings(params):
    need(isinstance(params,dict) and set(params)<=set(DEFAULTS),"存在未知估值参数")
    opts=dict(DEFAULTS)
    for k,v in params.items():
        if v is None or v=="":
            continue
        n=number(v)
        low,high=LIMITS[k]
        need(n is not None and low<=n<=high,k+" 参数超过范围")
        opts[k]=n
    need(opts["discount"]>opts["terminal"] and decimal_value(opts["growth"])-decimal_value(opts["stress"])>-100,
         "贴现率须大于永续增速，压力后收入须为正")
    return opts


def bridge(a,quarters,filings,risks,*,common=False):
    """保留已报累计利润与收入，月收入不能再次预测或被当作已报利润。"""
    def index(day):
        return int(day[:4])*12+int(day[5:7])
    start=index(a["period"])
    same={index(q["period"])-start:q for q in quarters if q.get("currency")==a["currency"]}
    # 任一损益字段（含零和亏损）即表明该季已有披露。只有股数的记录另在股本核对中处理。
    periods=[k for k,v in same.items() if k>0 and any(v.get(key) is not None for key in ("sales","common","income","operating","eps"))]
    if any(k%3 for k in periods):
        risks.append("季度与财年不能按月对齐，暂停估值。")
        return None
    cumulative={}
    monthly={}
    for record in filings:
        if record.get("currency")!=a["currency"]:
            continue
        period=record["period"]
        if record["kind"]=="月营收" and record.get("sales") is not None:
            month=index(period)-start
            if 1<=month<=12:
                if record["sales"]<0 or monthly.get(month,record["sales"])!=record["sales"]:
                    risks.append("月营收冲突或出现负值，暂停外推。")
                    return None
                monthly[month]=record["sales"]
        if record["kind"]=="本年累计" and a["period"][5:7]=="12":
            delta=(int(period[:4])*12+3*int(period[-1]) if re.fullmatch(r"\d{4}Q[1-4]",period) else index(period))-start
            if delta>0:
                if delta in cumulative and any(
                        cumulative[delta].get(k)!=record.get(k) for k in ("sales","income")):
                    risks.append("同一期间存在多份金额不同的累计披露，待核版本后再估值。")
                    return None
                cumulative[delta]=record
    stop=max([0]+periods+list(cumulative))
    if stop>=12:
        risks.append("公司数据跨越下一财年，等待对应年报后再估值。")
        return None
    if any(k%3 for k in cumulative):
        risks.append("季度与财年不能按月对齐，暂停估值。")
        return None
    result={}
    used_cumulative=False
    for field,label in (("sales","收入"),("income","利润")):
        key="common" if common and field=="income" else field
        total=decimal_value(0)
        for month in range(3,stop+1,3):
            value=same.get(month,{}).get(key)
            actual=cumulative.get(month,{}).get(field)
            # 累计值只补到该期末，之后的单季单独累加。缺口不能用 0 代替。
            if total is not None and value is not None:
                total+=decimal_value(value)
                if actual is not None and 100*abs(total-decimal_value(actual))>abs(total):
                    risks.append("单季"+label+"合计与当地本年累计披露相差超过 1%，暂停外推。")
                    return None
            else:
                total=decimal_value(actual) if actual is not None else None
                used_cumulative |= actual is not None
        if total is None:
            risks.append("本财年已披露部分损益，缺连续单季"+label+"及对应累计披露，暂停全年外推。")
            return None
        result[field]=Fraction(total)
    if used_cumulative:
        risks.append("单季序列不完整，使用当地累计披露，无法逐季核对。")
    reported,earned=result["sales"],result["income"]
    if stop and reported<=0:
        risks.append("已报收入非正，暂停外推。")
        return None
    last=[same.get(i,{}) for i in range(stop-9,1,3)]
    if not stop:
        reference,basis=Fraction(str(a["sales"])),"完整上一财年"
    elif all(q.get("sales") is not None and q["sales"]>0 for q in last):
        reference=sum(Fraction(str(q["sales"])) for q in last)
        basis="上一财年剩余同季"
    else:
        reference=reported*(12-stop)/stop
        basis="已报告期间月均收入"
        risks.append("缺少去年相同季度，用当前月均收入外推，未反映季节性。")
    fixed={k:v for k,v in monthly.items() if k>stop}
    if fixed:
        reference=reference*(12-stop-len(fixed))/(12-stop)
        basis+="按未披露月数均摊"
        risks.append("已披露月收入单独加回，收入增速只作用于剩余月份。月度利润尚未披露，仍按情景估算。")
    marker=cumulative.get(stop,same.get(stop,a))["period"] if stop else a["period"]
    return dict(months=stop,through=marker,reported=reported,earned=earned,reference=reference,
                basis=basis,fixed_sales=sum((Fraction(str(v)) for v in fixed.values()),Fraction()),fixed_months=sorted(fixed))


def target_end(period):
    """按上期财年末推算一年。52/53 周财年须按公司披露另核。"""
    prev=date.fromisoformat(period)
    year=prev.year+1
    last=monthrange(year,prev.month)[1]
    day=last if prev.day==monthrange(prev.year,prev.month)[1] else min(last,prev.day)
    return date(year,prev.month,day).isoformat()


def valuation_basis(annual,quarters,day):
    a=annual[-1]
    period=a["period"]
    target=target_end(period)
    later=[q for q in quarters if q["period"]>period]
    blocks=[]
    warnings=[]
    if day and day>=target:
        blocks.append("目标财年已到期，缺少更新年报，暂停估值与现价比较。")
    if any(q.get("currency")!=a["currency"] for q in later):
        blocks.append("年报后出现币种不同的单季记录，暂停外推。")
    if len({q["period"][:7] for q in [a]+later})!=len(later)+1:
        blocks.append("同月存在多份单季记录，等待核实报告期。")
    shares=a.get("diluted") or a.get("shares")
    base_shares=a.get("shares") or shares
    if base_shares and shares and shares>0 and abs(pct(base_shares,shares))>5:
        warnings.append("年末普通股与稀释加权股数相差超过 5%。核实增发、拆并及加权期间。两种分母仅供敏感性对照，暂停据此新增。")
    trajectory=[]
    for q in later:
        current=q.get("shares")
        if current is None:
            continue
        change=pct(current,base_shares) if base_shares and base_shares>0 else None
        trajectory.append(dict(period=q["period"],shares=current,change=change))
        if current<=0 or change is None or abs(change)>5:
            blocks.append("年报后股数变化超过 5% 或基数异常。请核对增发、回购、拆并股及加权时间，暂停每股估值。")
    if not trajectory:
        warnings.append("缺年报后单季期末股数，未验证近期股本变化。")
    elif any(abs(row["change"] or 0)>1e-8 for row in trajectory):
        warnings.append("季末股数与基期有变化。估值仍取年报股数及手动假设，期末股数不能替代稀释加权股数。")
    common=a.get("common")
    use_common=common is not None
    if use_common and common!=a.get("income"):
        warnings.append("普通股归属利润与净利润有差异。每股模型采用普通股归属利润，单列净利润。")
    if not use_common:
        warnings.append("缺普通股归属利润，按净利润近似。需核对少数股东、优先股与其他分配。")
    if use_common and any(q.get("income") is not None and q.get("common") is None for q in later):
        warnings.append("有单季缺普通股归属利润，优先核对当地累计，不能混用单季净利润。")
    profit=common if use_common else a.get("income")
    if a.get("eps") is not None and a.get("diluted") and a["diluted"]>0 and profit is not None:
        implied=profit/a["diluted"]
        if abs(implied-a["eps"])>max(.01,abs(a["eps"])*.01)+1e-9:
            blocks.append("稀释 EPS、利润与加权股数无法勾稽，暂停每股估值。")
    return dict(period=period,target=target,profit_basis="普通股归属利润" if use_common else "净利润近似",
                profit=profit,share_anchor=base_shares,share_history=trajectory,
                blocked=list(dict.fromkeys(blocks)),warnings=warnings)


def valuation(annual,options,price,fx,estimates,risks,quarters=(),filings=(),*,day=None):
    out=dict(assumptions=options,scenarios=[],fx=fx)
    if not annual:
        risks.append("缺年度财报，不能据此估算盈利。")
        return out
    a=annual[-1]
    share=a.get("diluted") or a.get("shares")
    sales=a.get("sales")
    basis=valuation_basis(annual,quarters,day)
    out.update(basis)
    risks.extend(basis["warnings"]+basis["blocked"])
    if basis["blocked"]:
        return out
    historical_margin=ratio(basis["profit"],sales) if basis["profit"] is not None else a.get("net_pct")
    base=options["margin"] if options["margin"] is not None else historical_margin
    out.update(period=a["period"],currency=a["currency"],shares=share,
               share_basis="稀释加权股数" if a.get("diluted") else "期末普通股数近似",margin=base)
    price_local=price/fx if price and fx else None
    out["trailing_pe"]=ratio(price_local,a.get("eps"),1)
    out["implied_eps"]=price_local/options["pe"] if price_local else None
    if not share or share<=0 or not sales or sales<=0 or base is None:
        risks.append("缺收入、净利率或可用股数，不能核实每股估值。")
        return out
    if not a.get("diluted"):
        risks.append("使用期末股数近似，缺少稀释加权股数。")
    segment=bridge(a,quarters,filings,risks,common=a.get("common") is not None)
    if segment is None:
        basis["blocked"].append(risks[-1])
        return dict(assumptions=options,scenarios=[],**basis)
    # 月均收入等可能为循环小数。保留分数参与估值，展示值不回流。
    out["bridge"]={k:float(v) if isinstance(v,Fraction) else v for k,v in segment.items()}
    last_eps=[x.get("target","") for x in estimates if x.get("actual") is not None]
    period=int(a["period"][:4])*12+int(a["period"][5:7])+segment["months"]
    for label in last_eps:
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}",label) and int(label[-4:])*12+int(label.split("/")[0])>period:
            risks.append("已公布 EPS 的期间晚于可核实营收和利润，外推包含已结束但缺报表的期间。")
            break
    # 增速、股数和利润均按输入的十进制数推算。折算价一次乘完 EPS、倍数、汇率。
    projected=decimal_value(share)*(100+decimal_value(options["dilution"]))/100
    n=float(projected)
    for idx,name in ((-1,"压力"),(0,"基准"),(1,"改善")):
        rate=decimal_value(options["growth"])+idx*decimal_value(options["stress"])
        delta=idx*decimal_value(options["margin_stress"])
        margin=decimal_value(base)+delta
        if not -150<=margin<=150:
            risks.append("净利率情景超出适用范围，暂停情景估值。")
            return dict(assumptions=options,scenarios=[])
        multiple=Fraction(str(options["pe"]))*(5+idx)/5
        remaining=segment["fixed_sales"]+segment["reference"]*(100+Fraction(rate))/100
        sales_next=float(segment["reported"]+remaining)
        if options["margin"] is None and basis["profit"] is not None:
            # 沿用年报净利率时，先乘后除，避免循环小数先舍入再乘回收入。
            additional=remaining*Fraction(str(basis["profit"]))/Fraction(str(sales))+remaining*Fraction(delta)/100
        else:
            additional=remaining*Fraction(margin)/100
        net=segment["earned"]+additional
        if idx==0:
            baseline_net=net
        profit=float(net)
        eps=float(net/Fraction(projected))
        target=per_share(net,projected,multiple) if eps>0 else None
        price_est=per_share(net,projected,multiple,fx) if target and fx else None
        out["scenarios"].append(dict(name=name,rate=growth(sales_next,sales),sales=sales_next,margin=ratio(profit,sales_next),income=profit,eps=eps,
            remaining=float(remaining),remaining_growth=float(rate),remaining_margin=float(margin),
            pe=float(multiple),local_value=target,quote_value=price_est,change=growth(price_est,price)))
    baseline=out["scenarios"][1]
    # 期末数是替代假设，不是预测稀释加权数。只改变分母，保持利润和倍数相同。
    anchor=basis["share_anchor"]
    if anchor and anchor>0 and abs(pct(anchor,share))>5:
        closing_eps=per_share(baseline_net,anchor)
        out["share_sensitivity"]=dict(weighted=share,closing=anchor,projected=n,
            difference=growth(anchor,share),projected_eps=baseline["eps"],
            projected_value=baseline["quote_value"],closing_eps=closing_eps,
            closing_value=per_share(baseline_net,anchor,options["pe"],fx) if closing_eps>0 and fx else None)
        x=out["share_sensitivity"]
        msg=(f"股本敏感性 · 稀释加权 {share:,.0f} 股，假设预测 {n:,.0f} 股，"
             f"年末 {anchor:,.0f} 股。基准与按年末股数估算的每股盈利分别为 {baseline['eps']:.4f} 和 {closing_eps:.4f}。")
        if x["closing_value"] is not None:
            msg+=f" 折合估值 {x['projected_value']:.2f} 与 {x['closing_value']:.2f}。"
        out["warnings"].append(msg)
        risks.append(msg)
    out["implied_margin"]=ratio(out["implied_eps"]*n if out["implied_eps"] is not None else None,baseline["sales"])
    for row in estimates:
        if row.get("currency")==a["currency"] and (row.get("eps") or 0)>0 and price_local is not None:
            row["forward_pe"]=price_local/row["eps"] if re.search(r"Year|^FY",row["target"]) else None
        if (row.get("currency")==a["currency"] and re.search(r"Year|^FY",row["target"]) and
                str(int(a["period"][:4])+1) in row["target"]):
            row["model_delta"]=eps_change(baseline["eps"],row.get("eps"))
    if a.get("fcf") is not None and a["fcf"]>0:
        terminal=decimal_value(options["terminal"])/100
        for delta in (-1,0,1):
            r=(decimal_value(options["discount"])+delta)/100
            if r<=terminal or r<=0:
                continue
            payouts=[decimal_value(a["fcf"])*(1+decimal_value(options["growth"])/100)**t/(1+r)**t for t in range(1,6)]
            terminal_value=payouts[-1]*(1+terminal)/(r-terminal)
            total=sum(payouts)+terminal_value
            out.setdefault("cash_sensitivity",[]).append(dict(discount=float(r*100),local=float(total/projected),
                quote=price_product(total/projected,fx) if fx else None,terminal_pct=float(terminal_value/total*100)))
    return out
