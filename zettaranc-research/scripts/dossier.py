"""按同一截点生成一键研究报告。图形成立、研究假设和风险预算分别判断。"""
import argparse
import json
from pathlib import Path

from casebook import VERSION, check
import paper
import quotes
import research_inputs
import research_report
import decision_policy
from research_lens import environment, industry, valuation, holding, fmt
import study_evidence


ROOT = Path(__file__).resolve().parents[2]
FIELDS = ("q benchmark sector day at product asset mode basis cost shares nav risk_pct cap_pct "
          "used_risk overlap stop global_return eps forecast pe cash margin asp volume inventory lot "
          "base_sales base_cost period_expense tax_rate share_count price_change bits_change unit_cost_change share_change pe_change advantage contrary earnings_basis evidence_source evidence_day mandate leader prospect_id").split()


def _text(a, key):
    value = a.get(key, "")
    check(isinstance(value,str) and len(value) <= 300 and (not value or value.isprintable()),
          "请将依据限制在单行 300 字内")
    return value.strip()


def _gates(s, a, last, local, cycle, finance, position):
    signal = last.get("active")
    name = signal["type"] if signal else "无有效序列" if last else "资料不足"
    stock, idx, group = s["series"]
    relative = (group[-1]["r20"]-idx[-1]["r20"] if len(group)>=61 and len(idx)>=61 else None)
    reasons = []
    if not signal or signal["date"] != s["day"]:
        reasons.append("无当日新信号")
    if local["status"] in ("防守","未知") or local["conflict"]:
        reasons.append("市场防守、未知或跨市场背离")
    if relative is None or relative <= 0:
        reasons.append("行业相对强度缺失或未领先")
    if last.get("danger") or last.get("trap"):
        reasons.append("量价风险尚未解除")
    if position["cap"] is not None and position["shares"] >= position["cap"]:
        reasons.append("无新增风险额度")
    if position["state"] != "预算内":
        reasons.append("个人计划"+position["state"])
    if signal and signal["line"] >= last["c"]:
        reasons.append("形态防线无正距离")
    if any("年表" in x or "日历断档" in x for x in s["notes"]):
        reasons.append("日历待核")
    if s["asset"] == "etf":
        long = "按成分与重叠敞口复核"
    elif cycle["stage"] in decision_policy.NEGATIVE or finance["quality"] == "现金转化偏低":
        long = "存在经营反证"
    elif (not finance["value"] or not stock or cycle["stage"] == "证据不足"
          or finance["quality"]=="待核" or not _text(a,"advantage") or not _text(a,"evidence_source")):
        long = "配置依据不足"
    elif finance["value"] < stock[-1]["c"] or _text(a,"contrary"):
        long = "估值或竞争证据有分歧"
    else:
        long = "待核对长期假设"
    if finance.get("blocked"):
        reasons.append("公司估值口径待核")
    if finance.get("share_sensitivity"):
        reasons.append("稀释加权股数与期末差异待核，暂停模拟新增")
    if long == "存在经营反证":
        reasons.append(long)
    return dict(shape=name, environment=local["status"], relative=relative, allocation=long,
                budget=position["state"], passed=not reasons, reasons=reasons,
                signal=signal["type"] if signal else "", line=signal["line"] if signal else None)


def _sections(s, a, r, last):
    result = []
    def add(title, text, counter, source):
        result.append(dict(title=title,fact=text,counter=counter,source=source))
    env, cycle, val, pos, gates = (r[k] for k in ("local","cycle","valuation","position","gates"))
    record = s["source"]+" · "+s["revision"][:12]
    model = "日线规则 · engine.py"
    assumption = _text(a,"evidence_source") or "未提供独立出处"
    stock, idx, sec = s["series"]
    add("数据质量",f"{s['symbol']} · {s['currency']} · {s['basis']}。标的、基准、行业分别有 "+
        " / ".join(str(len(x)) for x in s["series"])+" 根日线。"+" ".join(s["notes"]),
        "检查最近交易日、版本和价格单位，缺项不能用上一期替代。",record)
    add("全球与当地市场", "近 20 期状态 "+" → ".join(env["states"])+"。"+env["fact"]+
        "。全球参照手录同期 "+fmt(env["global_return"],"%")+"。",
        ("内外方向不一致。" if env["conflict"] else "")+env["counter"],record+"，全球参照为用户假设")
    add("行业生命周期",cycle["summary"]+" 对市场近 20 日相对变化 "+fmt(gates["relative"]," 个百分点"),
        cycle["counter"],record+"，手录数字仅作情景")
    add("竞争优势与配置",gates["allocation"]+"。"+(_text(a,"advantage") or "缺少市场份额、客户或成本曲线证据。"),
        _text(a,"contrary") or "需要核实替代供应商、资本开支与客户议价权。不能由相对强势推定龙头。",assumption)
    add("财务质量和盈利预测",val["quality"]+"。"+val["summary"],val["counter"],record+" / "+assumption)
    quote_currency=s["currency"]
    eps_currency=val.get("currency",quote_currency)
    add("估值和隐含预期","基准情景 "+fmt(val["value"])+" "+quote_currency+
        "，当前价格要求 EPS "+fmt(val["implied"])+" "+eps_currency+"。",
        "缺可比盈利、有效倍数或股本资料时暂停估算。ETF 需查持仓。","使用者倍数假设和同口径每股盈利")
    add("资金与筹码", (f"量比 {fmt(last['ratio'])}，近 20 日涨跌 {fmt(last['r20'],'%')}，"
        f"换手 {fmt(last.get('turnover'),'%')}，活跃市值变化 {fmt(last.get('amv'),'%')}。" if last else "缺连续可比量价。"),
        "量比无法识别资金身份。沪深以外市场禁用沪深活跃市值阈值。",model)
    add("阶段竞争假设", last.get("stage","待辨")+"。"+" ".join(
        k+("符合" if v[0] else "未满足")+"，"+v[1] for k,v in last.get("tests",{}).items()),
        " ".join(k+" · "+v[2] for k,v in last.get("tests",{}).items()) or "至少需要 91 根连续日线。", model)
    add("买点与变体",gates["shape"]+"。"+" / ".join(x["label"]+" "+x["name"] for x in r["variants"]),
        "；".join(k+" 缺或未过 "+"、".join(i for i,v in row.items() if not v)
                 for k,row in last.get("checks",{}).items() if not all(row.values())) or "结合失效线和前态确认。",model)
    add("相似案例和反例", "。".join(
        f"{x['day']} {x['stage']}，{x['start']} 开盘至 {x['end']} 收盘 {x['gross']:+.2f}%"
        for x in r["cases"]) or "没有达到相似度和到期要求的历史窗口。",
        "同股近邻可能重叠，未扣费。未检出反例不代表没有风险。",record)
    if s["comparison"]:
        text = " ".join(s["comparison"]["summary"][1:])
        objection = " ".join(card["name"]+" "+card["counter"][0] for card in s["comparison"]["cards"] if card["counter"])
        src = "七视角 "+s["comparison"]["fingerprint"][:12]
    else:
        text = f"配置 {gates['allocation']}。趋势 {last.get('stage','待辨')}。供需 {cycle['stage']}。"
        objection = "完整七视角需要同批次股票与市场 ETF。缺项不计作中性或一致。"
        src = record
    add("方法分歧",text,objection,src)
    add("持仓与组合风险",pos["state"]+"。"+pos["summary"],pos["counter"],"本机成本和预算假设")
    add("三种情景", "。".join(
        f"{x['name']} EPS {fmt(x['eps'])} {eps_currency}，{fmt(x['multiple'])} 倍，"
        f"折合 {fmt(x['value'])} {quote_currency}，相对现价 {fmt(x['gap'],'%')}"
        for x in val["scenarios"]) or "缺正的预测每股收益或估值倍数，无法计算公司情景。",
        "固定倍数，预测盈利上下浮动 20%。不代表概率或目标价。","情景敏感性")
    add("观察、防守与退出","形态失效线 "+fmt(gates["line"])+"，个人防线 "+fmt(pos["stop"])+"。"+
        ("；".join(gates["reasons"]) or "达到模拟观察条件，等待下一交易日行情。"),
        "收盘触线后复核失效，若环境转弱、供需逆转或现金流恶化，重查配置和动态仓。",model)
    add("登记与后续验证",r["registration"],"缺后续行情时保留待核。补录单独统计，不计入事前记录。","本机模拟账本")
    return result


def render(r):
    g = r["gates"]
    lines = [f"# {r['symbol']} 一键研究 · {r['day']}", "",
             f"V{r['version']} · {r['source']} · 可用截止 {r['at']} · {r['currency']} · {r['basis']}",
             f"资料批次 {r['revision']}，入库 {r['imported'] or '未核实'}。",
             f"研究指纹 {r['fingerprint']}", "",
             f"形态 {g['shape']} / 环境 {g['environment']} / 个人预算 {g['budget']} / 长期配置 {g['allocation']}"]
    lines.extend(research_report.appendix(r))
    lines.extend(decision_policy.appendix(r))
    for n,b in enumerate(r["sections"],1):
        lines.extend(["",f"## {n}　{b['title']}","",b["fact"],"","复核　"+b["counter"],"","依据　"+b["source"]])
        lines.extend("- "+x for x in b.get("facts",[]))
        fields=r.get("decision",{}).get("fields",[])
        if n<=len(fields) and fields[n-1].get("first_visible"):
            entry=fields[n-1]
            lines.extend(["","首次可见或可用下界　"+entry["first_visible"]+"。采集　"+entry["collected"],
                          "","假设　"+entry["assumption"],"","失效条件　"+entry["invalidation"]])
    lines.extend(["","## 数据出处与截点",""])
    for symbol, window in r["checks"].items():
        lines.append(f"- {symbol} · {window['count']} 根 · {window['start'] or '缺'} 至 {window['end'] or '缺'}")
    for x in r["sources"]:
        lines.append(f"- {x['kind']} {x['date']} · 可见 {x['known']} · 采集 {x.get('collected','未核')} · {x['source']}")
    lines.extend(study_evidence.appendix(r))
    if r.get("global_review"):
        review=r["global_review"]
        lines.extend(["","## 同批公司研究 · 一键判断按收盘日回看","",
                      ("本页股票估值沿用附件的口径与假设。形态和个人预算另算。" if r.get("decision") and r["asset"]=="stock"
                       else "公司附件独立保留估值与采集口径。一键研究的个人假设、形态和预算另算。"),review["summary"]])
        if review.get("original"):
            lines.extend(["","## 原始公司研究 · 资料日与收盘日不同，未用于当日判断","",review["original"]["markdown"]])
    lines.extend(["","## 知识出处与反证","","以下是方法依据，不构成个股经营证据。"])
    lines.extend(x["ref"]+"　"+x["claim"]+"。"+x["counter"]+"\n" for x in r["references"])
    if not r["references"]:
        lines.append("截点内缺可核对的纪要，保留项目计算规则。")
    if r.get("receipt"):
        lines.extend(["",r["receipt"]])
    lines.extend(["","仅供研究。模拟结果不代表实际持仓、成交或未来收益。"])
    return "\n".join(lines)+"\n"


def run(root, a):
    check(isinstance(a,dict) and type(a.get("record",False)) is bool, "登记开关有误")
    check(not a.get("record") or not a.get("demo"), "模拟演示不会写入个人账本")
    active_global=a.get("mode")=="global215"
    check(not a.get("prospect_id") or (active_global and not a.get("demo") and a.get("mandate")=="integrated"),
          "补充年表计划只用于全球批次的综合研究")
    read_only=not a.get("demo") and (research_report.extended(a.get("q")) or bool(active_global and a.get("prospect_id")))
    if active_global:
        import company_research
        check(not a.get("strict") and not a.get("at"),"全球批次按收盘日回看，严格时点请在全球数据页选择对应版本")
        a=dict(a,demo=a.get("demo",False))
    if read_only:
        a,s=research_report.world(root,a)
    else:
        if active_global:
            a=company_research.for_study(root,a)
        s=research_inputs.prepare(root,a)
    bundle=company_research.attachment(root,a) if active_global else None
    if active_global:
        s.update(source="全球公开批次 · "+a["global_batch_id"][:12],mode="global215",imported=bundle["collected"])
    stock, idx, sec = s["series"]
    price = stock[-1]["c"] if stock else None
    local, last, variants, cases = environment(s,a)
    cycle = industry(s,a)
    val = research_report.company_value(bundle,s,price) if bundle and s["asset"]=="stock" else valuation(s,a,price)
    pos = holding(s,a,price,(last.get("active") or {}).get("line"))
    gates = _gates(s,a,last,local,cycle,val,pos)
    if read_only:
        gates["passed"]=False
        gates["reasons"].append("此页只读回看，不能登记")
    result = {key:s[key] for key in ("symbol","market","currency","at","day","demo","asset","source",
             "basis","benchmark","sector","captures","revision","imported","strict","notes","fund")}
    active_facts = ("kind","id","date","known","collected","source","sha256","product","period")
    result["sources"] = [{k:x[k] for k in active_facts if k in x} for x in s["evidence"]]
    result["checks"] = {code:dict(count=len(rows),start=rows[0]["date"] if rows else None,
                                  end=rows[-1]["date"] if rows else None)
                        for code,rows in zip((s["symbol"],s["benchmark"],s["sector"]),s["series"]) if code}
    result.update(schema="dossier-1", version=VERSION, price=price, gates=gates, cycle=cycle,read_only=read_only,
                  valuation=val, local=local, position=pos, variants=variants, cases=cases,
                  assumptions={k:a[k] for k in FIELDS if a.get(k) not in ("",None)},
                  metrics=dict(direction="trailing",benchmark=s["benchmark"], end=s["day"],
                               start=stock[-21]["date"] if len(stock)>=21 else None, price="close",cost="gross"),
                  comparison=(s["comparison"] or {}).get("fingerprint"))
    study_evidence.attach(s,a,result)
    result["themes"]=research_report.thematic(root,s,a,bundle)
    decision_policy.apply(result,last,stock,idx)
    result["permission"]=research_report.permission(root,result)
    trial = result["permission"]["block"] if read_only else paper.preview(root/"local"/"paper",result)
    identity = {k:result[k] for k in ("day","symbol","price","basis","assumptions","gates","position","version")}
    if active_global:
        result["global_review"]=bundle
        identity["global"]=result["global_review"]["fingerprint"]
        if result["global_review"].get("origin_fingerprint"):
            identity["global_origin"]=result["global_review"]["origin_fingerprint"]
    identity["themes"]=quotes.digest(result["themes"])
    identity["permission"]=result["permission"]
    identity["policy"]=result["policy"]
    identity["prices"] = quotes.digest(s["series"])
    identity["snapshot"] = quotes.digest([s["evidence"],s["fund"],result["mentions"],result["product_record"]])
    identity["disclosed"] = [v["sha256"] for v in result["disclosures"]["items"]]
    result["plan_id"] = quotes.digest([identity,trial])
    if a.get("record") and "plan_id" in a:
        check(a["plan_id"]==result["plan_id"],"行情、证据或预算已变化。请重新预览计划。")
    result["registration"] = ("" if read_only else "教学演示，不登记个人计划。" if s["demo"] else
                              "缺当日行情或可用会话，暂不登记。" if not result["permission"]["can_record"] else
                              "已选择登记，结果以本机模拟账本记载为准。" if a.get("record") else
                              "仅预览。个人模式可在研究时勾选登记，或为收盘计划启用自动跟踪。")
    result["registration"] += " " + trial
    result["sections"] = _sections(s,a,result,last)
    study_evidence.annotate(result)
    research_report.evidence(result)
    result["fingerprint"] = quotes.digest(result)
    if a.get("record"):
        check(result["permission"]["can_record"],result["permission"]["block"])
        decision = dict(symbol=s["symbol"],date=s["day"],close=price,benchmark=s["benchmark"],
                        signal=gates["signal"],environment=local["status"],passed=gates["passed"],
                        reason="、".join(gates["reasons"]) or "通过模拟观察条件",stop=pos["stop"],
                        source=result["fingerprint"],sector=s["sector"],basis=s["basis"])
        if a.get("lot"):
            lot = research_inputs.number(a["lot"],"交易单位",1,1000000)
            check(lot.is_integer(), "交易单位必须为整数")
            decision["lot"] = int(lot)
        bars = {s["symbol"]:stock}
        if idx:
            bars[s["benchmark"]] = idx
        folder = root/"local"/"paper"
        book=paper.summary(folder)
        def original(entries):
            return next((x for x in entries if x["symbol"]==s["symbol"] and x["date"]==s["day"]
                         and x.get("channel")==paper.plans_api.MANUAL),None)
        existing=original(book["rows"])
        if existing:
            check(existing.get("source")==result["fingerprint"],
                  "同日同股研究已封存，未改写。原研究指纹 "+existing.get("source","待核"))
        frozen = {k:v for k,v in result.items() if k!="fingerprint"}
        report = paper.update(folder,[decision],bars,research=frozen,**(book["config"] or {}))
        row=original(report["rows"])
        check(row and row.get("source")==result["fingerprint"] and row.get("has_research"),
              "本次研究与登记记录不一致，请打开模拟账本核对原始指纹。")
        result["receipt"] = (("沿用既有登记，未重复写入。" if existing else "")+
                             row["mode"]+" · "+row["status"]+"。登记研究指纹 "+row["source"]+
                             "。账本校验 "+report["head"])
        if row.get("personal"):
            result["receipt"] += f"。个人计划 {row['personal']['planned']} 股，标准模拟 {row['planned']} 股，仅作模拟，按各自条件复核。"
    result["markdown"] = render(result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version",action="version",version="zettaranc-research "+VERSION)
    for key in FIELDS:
        p.add_argument("--"+key.replace("_","-"))
    p.add_argument("--check-public",action="store_true")
    for key in ("online","demo","strict","record","json"):
        p.add_argument("--"+key, action="store_true")
    for key in ("stock","market","sector"):
        p.add_argument("--"+key+"-csv",type=Path)
    a = {k:v for k,v in vars(p.parse_args()).items() if v is not None}
    try:
        for k,v in list(a.items()):
            if k.endswith("_csv"):
                a[k] = v.read_text("utf-8-sig")
        report = run(ROOT,a)
        print(json.dumps(report,ensure_ascii=False,indent=2) if a["json"] else report["markdown"])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
