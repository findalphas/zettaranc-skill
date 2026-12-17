"""按已收盘日线复盘，缺证据时停在观察层。运行示例见 references/rules.md。"""
import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path
sys.dont_write_bytecode = True
from engine import PROFILES, load_bars, indicators, signals, environment, pct
from quote_identity import check_csv
from paper_engine import exact
from history import analogues
from note_history import norm, proof, timeline, articles
from review import review, summary
import casebook

VERSION = "2.16.5"


def add_review_options(p):
    casebook.options(p)
    p.add_argument("--term", help="已核实的原词，按最后行情日检索纪要和观点变化")
    p.add_argument("--strict-notes", action="store_true", help="排除仅有来稿日的纪要")
    p.add_argument("--profile",choices=PROFILES,default="base",help="主分析采用的序列规则")
    p.add_argument("--compare",action="store_true",help="在同一数据截面独立运行六套规则")
    p.add_argument("--replay",type=int,default=0,help="逐日展示最近 N 根，包含版本比较")


def val(x):
    if isinstance(x,bool): return "是" if x else "否"
    if x is None: return "缺"
    return f"{x:.3f}".rstrip("0").rstrip(".") if isinstance(x,float) else str(x)


def points(x):
    return "数据缺失" if x is None else f"{x:+.3f}个百分点"


def make_parser():
    p=argparse.ArgumentParser(description=__doc__)
    add_review_options(p)
    p.add_argument("--symbol",help="跨证券比较或标的日线含证券代码列时提供完整代码")
    p.add_argument("--market-symbol",help="基准日线含证券代码列时填写完整代码")
    p.add_argument("--sector-symbol",help="行业日线含证券代码列时填写完整代码")
    p.add_argument("--kind",choices=casebook.KINDS)
    p.add_argument("--basis",choices=casebook.BASES)
    p.add_argument("--case-at",help="案例库最晚可见时间，带时区")
    p.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    p.add_argument("stock",nargs="?",help="个股日线 CSV，省略则仅看市场")
    for x in ("market","sector","name","source"):
        p.add_argument("--"+x)
    p.add_argument("--as-of",type=date.fromisoformat,required=True)
    p.add_argument("--mode",choices=["cn","other"],default="other",help="仅 cn 启用 A 股 0AMV")
    p.add_argument("--book",choices=["trade","core"],default="trade")
    for x in ("cost","stop","budget","fee"):
        p.add_argument("--"+x,type=float)
    for x in ("shares","days"):
        p.add_argument("--"+x,type=int)
    p.add_argument("--entry",type=date.fromisoformat)
    p.add_argument("--format",choices=["md","json"],default="md")
    return p


def position(a,rows,gated):
    r=rows[-1]
    c=r["c"]
    held=a.cost is not None
    facts=["底仓" if a.book=="core" else "动态仓"]
    flags=[]
    if held:
        facts.append(f"成本{a.cost:g}，收盘浮动{pct(c,a.cost):+.2f}%")
        if a.shares: facts.append(f"数量{a.shares}，价差损益{(c-a.cost)*a.shares:+.2f}")
    else:
        facts.append("成本缺失，按未建仓情景，不推断实仓")
    hard=False
    if a.entry:
        life=[x for x in rows if x["date"]>=str(a.entry)]
        if not life or life[0]["date"]!=str(a.entry): raise ValueError("入场日必须在输入的交易日内")
        facts.append(f"入场日起{len(life)}根，最高收盘{max(x['c'] for x in life):.3f}")
        if a.book=="trade":
            if a.days and len(life)>=a.days and max(x["c"] for x in life[:a.days])<=a.cost:
                flags.append("约定期内未出现盈利收盘")
            won=False
            for x in life:
                if won and x["c"]<=a.cost:
                    flags.append(x["date"]+"首次浮盈回到成本或以下")
                    break
                won |= x["c"]>a.cost
    else:
        life=[r]
        if held: facts.append("缺入场日，无法追溯历史触线或盈转亏")
    if a.stop is not None:
        facts.append(f"预设收盘线{a.stop:g}")
        hit=next((x for x in life if x["c"]<=a.stop),None)
        if hit:
            hard=held
            if held:
                flags.append(hit["date"]+"已触线，核对是否执行，后续修复不能消除该记录")
            else:
                facts.append("参考价已触及或跌破预设线，空仓假设作废，不计算风险上限")
        elif min(x["l"] for x in life)<=a.stop:
            facts.append("区间盘中触线，收盘规则未触发，核对入场时刻")
        if not hit:
            facts.append(f"当前至线空间{pct(a.stop,c):+.2f}%")
            distance=exact(c)-exact(a.stop)
            cost=distance+exact(a.fee or 0)
            if a.shares:
                facts.append(f"按线成交的价格风险{distance*a.shares:.2f}，未计摩擦")
                if a.budget is not None and a.fee is None:
                    if distance*a.shares > exact(a.budget):
                        flags.append("未计费用已超预算")
                    else:
                        facts.append("费用未知，含费用风险能否满足预算待核")
            if a.shares and a.fee is not None:
                risk=cost*a.shares
                facts.append(f"现价至线风险{risk:.2f}，线下再跳空5%则{risk+exact(a.stop)*a.shares/20:.2f}")
                if a.budget is not None and risk>exact(a.budget):
                    flags.append("当前至线风险超预算")
            if a.budget is not None and a.fee is not None:
                facts.append(f"仅按风险预算的理论总量上限{exact(a.budget)//cost}单位，未扣现金与交易单位限制")
    else:
        facts.append("未给事前止损，不以事后低点补填")
    if a.budget is not None and (a.stop is None or not a.shares):
        facts.append("缺预设线或数量，无法核定持仓总风险")
    if hard:
        action="退出条件已触发，优先复核原计划与可成交性，暂停新增"
    elif flags:
        action="复核预案偏差和风险，停止扩大敞口"
    elif a.book=="core":
        action="单独核对行业、份额、现金流、估值和集中度，证伪或超预算时复核退出，资料不足暂缓增配"
    elif not held:
        action="仅观察，待信号、环境和预算均可核实"
        facts.append("若已有浮盈则核对保护线，若在成本以下则复核最初退出理由，不能靠摊低成本修复失效")

    elif gated:
        action="动态仓防守，暂停新增，" + ("核对浮盈保护线" if c>a.cost else "核对时间和价格条件" if c==a.cost else "核对预定失效线，勿摊低成本")
    elif c>a.cost:
        action="浮盈阶段按既定防线跟踪，重评利润回吐和同链风险"
    else:
        action="成本附近或浮亏，等相对强度恢复，按原时间与价格界限处理"
    if flags: facts.extend(flags)
    return action,"，".join(facts),"跳空、停牌、滑点会扩大损失。成本线无支撑含义，次日按原规则检查，交易失败不可改记底仓"


def analyze(a):
    for k in ("cost","stop","fee","budget","shares","days"):
        x=getattr(a,k)
        if x is not None and (not math.isfinite(x) or x<0 or (x==0 and k!="fee")):
            raise ValueError("检查参数 "+k)
    if (a.entry or a.shares) and not a.cost or a.days and not a.entry:
        raise ValueError("持有数量或入场日需要成本，时间窗需要入场日")
    if a.stock and not a.market and a.sector: raise ValueError("板块比较需要 --market")
    if not a.stock and (not a.market or any([a.cost,a.entry,a.stop,a.budget,a.shares])):
        raise ValueError("提供个股日线，或仅用 --market 分析环境")
    roles = {}
    observed_basis = a.basis
    for path, key, flag in ((a.stock,"symbol","--symbol"), (a.market,"market_symbol","--market-symbol"),
                            (a.sector,"sector_symbol","--sector-symbol")):
        requested = getattr(a,key,None)
        if not path:
            if requested:
                raise ValueError(f"{flag} 缺对应日线文件")
            continue
        expected = None
        if requested:
            expected, region, _ = casebook.identity(requested)
            if a.mode == "cn" and region != "CN":
                raise ValueError(f"{flag} 的证券代码 {expected} 与 --mode cn 冲突，非沪深市场请用 --mode other")
            if expected in roles or (roles and region not in roles.values()):
                raise ValueError("请使用同一市场、互不相同的标的、基准和行业代码")
            roles[expected] = region
        try:
            observed_basis = check_csv(Path(path).read_text("utf-8-sig"),expected,a.as_of,observed_basis)
        except ValueError as exc:
            raise ValueError(f"{flag} 对应日线 {exc}") from exc
    rows=load_bars(a.stock,a.as_of)
    market=indicators(load_bars(a.market,a.as_of))
    sector=indicators(load_bars(a.sector,a.as_of))
    if a.stock and len(rows)<91 or not a.stock and not market:
        raise ValueError("个股需要至少91根，单独研究基准需要至少61根已收盘日线")
    t=rows[-1]["date"] if rows else max(market)
    m,s=market.get(t),sector.get(t)
    env,detail,counter=environment(m,s,a.mode)
    report=dict(version=VERSION,name=a.name or Path(a.stock or a.market).stem,as_of=str(a.as_of),date=t,
                source=a.source or "输入文件，行情源、复权及可见时间待核",
                files=[Path(x).name for x in (a.stock,a.market,a.sector) if x],
                notes=[],judgments=[],events=[],cases={})
    warn=report["notes"]
    warn.extend(getattr(a,"data_warnings",[]))
    if t!=str(a.as_of): warn.append("截止日与最后行情日不同，检查休市、停牌或数据陈旧")
    if a.market and not m: warn.append("基准不同日或历史不足，未向前填值")
    if a.sector and not s: warn.append("板块不同日或历史不足")
    if a.mode!="cn": warn.append("通用模式禁用0AMV，A股阈值迁移只供研究")
    if a.stock and not a.market: warn.append("未输入市场，环境和系统冲击不可判定")
    if not a.source: warn.append("先核行情来源、复权和时区")
    if rows and len(rows)<120: warn.append("少于120根，预热不足")
    if rows and m and [x["date"] for x in rows[-21:]]!=list(k for k in market if k<=t)[-21:]:
        warn.append("个股与基准近21日历不齐，超额只可作粗略比较")
    if s and m and [k for k in sector if k<=t][-21:]!=[k for k in market if k<=t][-21:]:
        warn.append("板块与基准近21日历不齐，暂停扩散判断")
        if env=="扩散进攻候选":env="偏强待核"
    end = t.replace("-", "")
    strict = getattr(a, "strict_notes", False)
    report["note_cutoff"] = dict(day=end, strict=strict)
    if getattr(a, "term", None) is not None:
        if not norm(a.term):
            raise ValueError("--term 需要已核实的原词")
        report["timeline"] = timeline(end, a.term, a.term, strict=strict)
    def add(topic,title,obs,against):
        report["judgments"].append(dict(topic=topic,verdict=title,evidence=obs,counter=against,
            method="references/rules.md", source_file="scripts/engine.py",
            knowledge=proof(topic, end, strict)))
    add("环境",env,detail,counter)
    if not rows:
        if a.compare or a.replay or a.profile!="base" or a.casebook:
            raise ValueError("对照或回放需要标的日线")
        return report
    indicators(rows)
    events=signals(rows,market,sector,a.mode,a.profile)
    report["review"]=review(rows,market,sector,a.mode,a.profile,a.compare or a.replay,a.replay)
    if any(x["late"] for x in rows):
        warn.append("已排除晚于行情日才出现的辅助数据")
    r,p=rows[-1],rows[-2]
    c=r["c"]
    report["events"]=events
    report["stage"]=r["stage"]
    report["signal"]=r["active"]
    report["close"]=c
    excess=r["excess"]
    rs=r["r20"]-s["r20"] if s else None
    add("强弱", "待核板块和基准" if rs is None and excess is None else "待核板块" if rs is None else "待核基准" if excess is None else "双重领先" if min(rs,excess)>0 else "未同时领先",
        f"个股20日{r['r20']:+.2f}%，相对基准{points(excess)}，相对行业{points(rs)}",
        "权重贡献可能掩盖行业走弱，复核等权表现、龙头和跟随者，反弹落后削弱洗盘解释")
    for k,(yes,obs,against) in r["tests"].items():
        add(k,"形态相容" if yes else "依据不足",obs.replace("True","是").replace("False","否"),against)
    white,yellow=r["white"],r["yellow"]
    lines="双线口径缺失" if None in (white,yellow) else ("白在黄上" if white>yellow else "白未在黄上")+("且守黄" if c>yellow else "且未守黄")
    add("防线",lines,f"白/黄 {val(white)}/{val(yellow)}，BBI {val(r['bbi'])}，双EMA10 {val(r['ema2'])}，DIF/DEA {val(r['dif'])}/{val(r['dea'])}",
        f"替代均线不能冒充原图。S1 {val(r['s1'])}，突破后首阴量警报 {val(r['trap'])}，强判伪 {val(r['failed'])}，没有S1也可先破线")
    def flag(ok): return "本日形态命中" if ok else "本日未触发"
    add("B1",flag(r["b1"])+"，周线过滤"+val(r["patch"]),
        f"J {val(r['j'])}（{PROFILES[a.profile]}），量/前5均{r['ratio']:.2f}，企稳{val(r['stable'])}，回撤结构{val(r['wash'])}，推进段中长阳累计换手 {val(r['turn'])}（%），最大量三根合计 {val(r['three'])}（%），三根双30 {val(r['dual30'])}，过热{val(r['hot'])}",
        "低J可能钝化，回撤破起点或再放量下杀否决。缺换手、周线或黄线时不得称完美B1")
    add("再入","SB1 "+flag(r["reclaim"])+"，超级B1 "+flag(r["special"]),
        "保留原失败记录，"+("处在破位后观察窗" if r["broken"] else "已反包或企稳" if r["reclaim"] or r["special"] else "没有可用破位窗口"),
        "跌穿冲击低点或三日内未修复就放弃，缩量反弹不算放量反包")
    prior=(r["prior"] or {}).get("type","无")
    add("B2",flag(r["b2"]),f"前态{prior}，涨幅{r['chg']:+.3f}%，量/昨{r['dayvol']:.3f}，J {val(p['j'])}→{val(r['j'])}，上影占{r['upper']:.0%}，突破前20高{val(r['breakout'])}",
        "无有效B1不能倒推。长上影削弱确认，次日无推进复核，首阴量异常或破结构线见事件表")
    b3risk=("仍低于前20日高点，" if c<=r["cap"] else "")+("本日量低于昨日，" if r["dayvol"]<1 else "")
    add("B3","中继版 · "+flag(r["b3"]),f"前态{prior}，本日实体{pct(c,r['o']):+.2f}%，日低{r['l']:.3f}",
        (b3risk if r["b3"] else "")+"须在有效B2后继续抬高收盘。收盘触"+
        ("B2实体中点" if a.profile=="midpoint" else "B3低点")+"失效，防线须事前固定")
    deep="缺基准" if not m else "系统冲击与深跌未齐" if not r["deep"] else ("待核原图" if r["needle"] is None else "针形共现" if r["needle"] else "无针")
    add("位置版","B2次低"+flag(r["second"])+"，B3深坑"+deep,
        f"前段低{r['pit']:.3f}，昨日低/高{p['l']:.3f}/{p['h']:.3f}，个股距高{r['dd']:.1f}%，外部单针{val(r['needle'])}",
        "次低再破昨日低失效。系统冲击后再创新低则深坑企稳假设失效，单针与红砖需原指标核实")
    blocked = bool(warn or env!="扩散进攻候选" or r["s1"] or r["trap"] or r["danger"] or not r["active"]
                   or rs is None or rs<=0 or not m or None in m["flows"] or m["flows"][-1]<m["flows"][-2]
                   or None in (white,yellow) or min(c,white)<=yellow or r["hot"])
    action,facts,against=position(a,rows,blocked)
    if events and events[-1]["date"]==t and "失效" in events[-1]["event"]:
        facts+="，今日"+events[-1]["event"]+"，模型防线与个人预案分开"
    if a.book=="trade" and blocked:
        reasons=[]
        if warn: reasons.append("数据提示待核")
        if env!="扩散进攻候选": reasons.append("环境未确认扩散")
        if rs is None or rs<=0: reasons.append("未证实跑赢行业")
        if not m or a.mode!="cn" or None in m["flows"] or m["flows"][-1]<m["flows"][-2]: reasons.append("资金持续性未确认")
        if None in (white,yellow) or min(c,white)<=yellow: reasons.append("原双线未确认强势")
        if not r["active"]: reasons.append("无有效序列")
        if r["s1"] or r["trap"] or r["danger"] or r["hot"]: reasons.append("存在量价警报")
        facts+="，新增受限于"+"、".join(reasons)
    add("持仓",action,facts,against)
    report["cases"]=analogues(rows,market)
    if a.casebook:
        if not (a.symbol and a.kind and a.basis):
            raise ValueError("跨证券比较需要 --symbol、--kind 和 --basis")
        if (casebook.identity(a.symbol)[1]=="CN") != (a.mode=="cn"):
            raise ValueError("跨证券比较中沪深标的须用 --mode cn，其他市场使用 other")
        report["cross_cases"] = casebook.search(
            casebook.read_book(a.casebook),casebook.state(r),a.symbol,a.kind,a.basis,
            a.profile,a.case_limit,a.case_at,a.independent_dates,a.exclude_id)
    elif a.case_at or a.independent_dates or a.exclude_id or a.case_limit!=5:
        raise ValueError("跨证券参数需要 --casebook")
    sample=report["cases"]["nearest"]
    losses=[y for y in sample if y["returns"]["20"]<0]
    bad=min(losses,key=lambda y:y["returns"]["20"]) if losses else report["cases"]["adverse"]
    example=(("近邻下行样本" if losses else "另选反例")+f" {bad['date']}，20日{bad['returns']['20']:+.2f}%。" if bad else "未得到独立下行反例。")
    add("比较",f"同标的可比较窗口{report['cases']['eligible']}个","按截点相似度排序后取互不重叠区间，核查时间和市场差异",
        example+"不同阶段和远距离只作对照，结果不等于成交收益，样本不支持胜率承诺")
    return report


def note_link(ref, prefix):
    if ref in articles():
        return f"[{ref}]({articles()[ref]['url']})"
    day, _, anchor = ref.partition(":")
    if day.isdigit() and day and anchor:
        return f"[{ref}]({prefix}data/notes/{day}.md#{anchor})"
    return ref


def render(x,prefix=""):
    lines=[f"# {x['name']}　{x['date']} 收盘复盘",f"研究版本 {x['version']}　·　请求截止 {x['as_of']}　·　{x['source']}　·　{' / '.join(x['files'])}",
           "> 采用现行整理规则回看历史。仅基于输入数据和公开版规则。未引入个人纪要，阈值与表现有待独立验证。"]
    lines.extend("> "+w for w in x["notes"])
    js=x["judgments"]
    if "stage" in x:
        z=x["signal"]
        sig=f"{z['type']}（{z['date']}，收盘防线 {z['line']:.3f}）" if z else "无有效序列"
        lines.extend([f"**{js[0]['verdict']}　·　{x['stage']}　·　收盘 {x['close']:.3f}　·　{sig}**",
                      "**"+js[-2]["verdict"]+"**","四种阶段可以重叠，均为量价解释，无法识别资金身份。"])
        lines.extend(summary(x["review"],prefix))
    if "note_cutoff" in x:
        cutoff = x["note_cutoff"]
        mode = "排除只有来稿日期的材料" if cutoff["strict"] else "L 段使用来稿日期，未核实当日公开时间"
        lines.append(f"纪要检索截至 {cutoff['day']}，{mode}。下列出处供查证方法，不能据此认定讲者对本标的有相同判断。")
    for j in js:
        refs=f"[规则与失效条件]({prefix}references/rules.md) · [计算代码]({prefix}scripts/engine.py)"
        if "knowledge" in j:
            k = j["knowledge"]
            evidence = [note_link(ref,prefix) for ref in k["notes"] + k["materials"]]
            refs += " · " + (" · ".join(evidence) if evidence else "截点内无对应材料")
        lines.extend([f"### {j['topic']}　{j['verdict']}",j["evidence"],"**反证与边界**　"+j["counter"],refs])
    if x.get("timeline"):
        lines.append("## 纪要原词与观点演变")
        for group in x["timeline"]:
            lines.append("### " + group["title"])
            for ref, text in group["steps"]:
                lines.append(note_link(ref,prefix)+"　"+text)
    if x["events"]:
        lines.append("## 最近事件与当时防线")
        lines.append("\n".join(f"- {e['date']}　{e['event']}　{e['line']:.3f}" for e in x["events"][-8:]))
    if x["cases"]:
        lines.append("## 行情近邻　以当日收盘为基准")
        cases=x["cases"]
        rows=["|起止日|距离|阶段、环境与有效序列|最大标准化差项（当时 对 本次）|5 / 10 / 20 日涨跌 %|20日低 / 高 %|20日超额百分点|","|---|---:|---|---|---:|---:|---:|"]
        for y in cases["nearest"]+([cases["adverse"]] if cases["adverse"] else []):
            note="另选反例 " if y is cases["adverse"] else ""
            ret=" / ".join(str(v) for v in y["returns"].values())
            rows.append(f"|{note}{y['date']} 至 {y['through']}|{y['distance']}|{y['stage']} · {y['environment']} · {y['signal']}|{y['difference']}|{ret}|{y['low']} / {y['high']}|{val(y['excess20'])}|")
        lines.append("\n".join(rows) if len(rows)>2 else "可用历史不足，未给出近邻。")
        if cases["same_step"] is not None:
            lines.append(f"近邻中同一信号阶段 {cases['same_step']} / {len(cases['nearest'])}。其余仅作形态对照，不计为同战法实例。")
        if not any(y["returns"]["20"]<0 for y in cases["nearest"]) and not cases["adverse"]:
            lines.append("未找到独立的20日下跌反例，保留样本偏差警告。")
    if "cross_cases" in x:
        lines.extend(casebook.summary(x["cross_cases"],prefix))
    return "\n\n".join(lines)+"\n"


if __name__=="__main__":
    p=make_parser()
    args=p.parse_args()
    try:
        report=analyze(args)
        print(render(report) if args.format=="md" else json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    except (ValueError,KeyError,TypeError,OSError) as e:
        p.error(str(e))
