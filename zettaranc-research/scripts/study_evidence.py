"""一键研究的公司证据、方法参考和经营情景。只使用给定时点可见的知识。"""
import public_facts
from casebook import check
import thesis
from research_inputs import number
from price_math import decimal_value, per_share
import quotes

TERMS = {"AAPL.US":"苹果", "NVDA.US":"英伟达", "MU.US":"美光", "000660.KS":"海力士",
         "005930.KS":"三星", "0700.HK":"腾讯", "9988.HK":"阿里", "601138.SH":"工业富联",
         "MSFT.US":"微软","TSLA.US":"特斯拉","WDC.US":"西部数据","SNDK.US":"闪迪"}
CHANGES = ("price_change","bits_change","unit_cost_change","share_change","pe_change")


def knowledge(s, signal):
    history = thesis.research("",s["day"],s["strict"],100)
    topics = ["市场环境","失败复盘"]
    if s["asset"]=="etf":
        topics += ["资产配置","资金边界"]
    else:
        topics += ["龙头筛选","基本面与估值"]
    if s["market"]!="CN":
        topics.append("跨市场适用性")
    if signal:
        topics += ["B1 反例","B1 个股差异"] if "B1" in signal else ["补票与突破"]
    method = {x["topic"]:{k:x[k] for k in ("topic","ref","claim","trigger","counter","link")}
              for x in history["decisions"] if x["topic"] in topics}
    # 词语相同不能证实证券身份，尤其不能把存储产品当作同名基金。
    name = None if s["asset"]=="etf" else TERMS.get(s["symbol"])
    hits = thesis.research(name,s["day"],s["strict"],5)["mentions"] if name else []
    return list(method.values()),dict(term=name,items=hits,
        limitation="字面提及仅供回查，需对照原段确认对象和语境。未找到提及不等于被淘汰。")


def stress(s,a,close):
    """以每股口径演算一个期间。只对同期间、同范围、同币种手动情景负责。"""
    fields = dict(base_sales=(1e-8,1e12),base_cost=(0,1e12),period_expense=(0,1e12),
                  tax_rate=(0,100),share_count=(1e-8,1e12),pe=(.01,1000),
                  price_change=(-100,1000),bits_change=(-100,1000),unit_cost_change=(-100,1000),
                  share_change=(-99,1000),pe_change=(-99,1000))
    if not any(a.get(k) not in (None,"") for k in fields if k!="pe"):
        return None
    check(s["asset"]=="stock","基金不适用单一企业的经营情景")
    inputs = {k:number(a.get(k),k,*limits) for k,limits in fields.items()}
    missing = [k for k,v in inputs.items() if v is None]
    if missing:
        return dict(missing=missing,rows=[],text="经营假设缺项，暂停量价、成本及股本联动估算。")
    inputs = {k:decimal_value(v) for k,v in inputs.items()}
    results=[]
    for label, apply in (("原假设",0),("变动后",1)):
        asp, bits, cost, dilution, multiple = [1+apply*inputs[k]/100 for k in CHANGES]
        sales = inputs["base_sales"]*asp*bits
        variable = inputs["base_cost"]*cost*bits
        profit = sales-variable-inputs["period_expense"]
        net = profit - max(profit,0)*inputs["tax_rate"]/100
        shares = inputs["share_count"]*dilution
        pe = inputs["pe"]*multiple
        eps = per_share(net,shares)
        price = per_share(net,shares,pe) if eps>0 else None
        needed = (inputs["period_expense"]+variable)/(inputs["base_sales"]*asp*bits) if asp*bits else None
        results.append(dict(name=label,sales=float(sales),cost=float(variable),net=float(net),eps=eps,multiple=float(pe),value=price,
                            gap=100*(price/close-1) if close and price else None,
                            break_even_asp_pct=float(100*(needed-1)) if needed is not None else None))
    def line(x):
        price = f"{x['value']:.2f}" if x["value"] else "盈利非正，停用 PE"
        return f"{x['name']}收入 {x['sales']:.2f}，净利 {x['net']:.2f}，EPS {x['eps']:.3f}，估算值 {price}"
    return dict(rows=results,missing=[],text="。".join(map(line,results))+
                "。纯手录年度情景，固定期间费用，亏损不抵税。产品收入不能代替全公司口径。")


def attach(s,a,result):
    check(s["symbol"] not in public_facts.SITES or
          s["asset"]==("etf" if s["symbol"]=="DRAM.US" else "stock"), "证券类型与发行人资料冲突，请核实股票和基金")
    online = a.get("check_public",False)
    check(type(online) is bool and (not online or (not s["demo"] and not s["strict"])),
          "联网复核须单独授权，演示和严格采集模式禁止联网补披露")
    items, notes = public_facts.evidence(s,online)
    result["references"],result["mentions"] = knowledge(s,result["gates"]["signal"])
    result["disclosures"] = dict(items=items,notes=notes,summary=public_facts.summary(items))
    result["product_record"] = product_record(s,a)
    result["stress"] = stress(s,a,result["price"])
    result["evidence_id"] = quotes.digest([result["disclosures"],result["mentions"],result["sources"],result["product_record"]])


def product_record(s,a):
    # 人工核对的 10-K，量增是公司披露区间，不能把近似值当精确月度数据。
    product = a.get("product")
    if (s["demo"] or s["symbol"]!="MU.US" or s["asset"]!="stock" or s["strict"] or
            s["day"]<="2026-10-09" or product not in ("DRAM","NAND")):
        return None
    revenue, asp = {"DRAM":(252,180),"NAND":(274,200)}[product]
    return dict(period="2026-09-03", published="2026-10-09", product=product,
                url="https://www.sec.gov/Archives/edgar/data/723125/000072312526000023/mu-20260903.htm",
                summary=f"美光 2026 财年 {product} 收入同比增加 {revenue}%，平均售价约升 {asp}%，"
                        "按位元计的出货量增幅在 20% 至 30% 区间中部。"
                        "仅作年度对照，不能替代当月同规格合约价或全行业库存。")


def annotate(result):
    sections = result["sections"]
    info = result["disclosures"]
    idx = 3 if result["asset"]=="etf" else 4
    for i,row in enumerate(sections):
        row["facts"] = []
        row["evidence_kind"] = ("行情与规则" if i in (0,1,6,7,8,9) else
                                "预算或研究计划" if i in (11,13,14) else "分析假设与批次证据")
        types = {2:("supply",),3:("event","holding"),4:("statement","estimate"),
                 5:("statement","estimate","action"),12:("estimate",)}.get(i,())
        for item in result["sources"]:
            if item["kind"] in types:
                row["facts"].append(f"{item['kind']} {item['date']} · {item['source']} · 可见 {item['known']}")
    if info["items"]:
        row=sections[idx]
        row["facts"].extend(info["summary"])
        row["source"]+="。另见发行人披露对照，单独展示，不替代原始批次。"
        row["counter"]+=" "+" ".join(info["notes"])
    if result["product_record"]:
        sections[2]["facts"].append(result["product_record"]["summary"])
        sections[2]["source"]+="。年报经营讨论，人工复核。"
    if result["stress"]:
        sections[12]["facts"].append(result["stress"]["text"])
    if result["asset"]=="etf":
        sections[3].update(title="基金成分与敞口",fact="核对持仓日期、直接持股、互换与未覆盖成分。",
                           counter="成分会变动。"+ " ".join(info["notes"]))
        sections[5].update(fact="公司 PE 与单一每股盈利不适用基金。",source="成分穿透与覆盖率")
        sections[12].update(fact="单股盈利情景不适用 ETF。请在组合页按成分集中度和板块冲击复核。",
                            counter="检查未识别成分及衍生合约风险。")
    return sections


def appendix(r):
    if "disclosures" not in r:
        return []
    d=r["disclosures"]
    lines=["","## 对象证据与方法分工","", "披露及查证指纹 "+r["evidence_id"]]
    if r.get("product_record"):
        lines.append("[美光 2026 财年 10-K 产品分解 · 2026-10-09]("+r["product_record"]["url"]+")")
    lines.extend(d["notes"])
    for v in d["items"]:
        lines.extend(["",f"- [{r['symbol']} · {v['period']}]({v['url']}) · 公告 {v['published'] or '未核'} · 采集 {v['collected']}",
                      "  原始响应 SHA-256 "+v["sha256"]])
    if not d["items"]:
        lines.append("本版发行人资料未覆盖这一对象或时点。请核实质量批次和原始文件。")
    lines.append(r["mentions"]["limitation"])
    lines.extend(x["ref"]+" · "+x["excerpt"].replace("\n"," ") for x in r["mentions"]["items"])
    if not r["mentions"]["items"]:
        lines.append("未匹配可靠的对象纪要。")
    return lines
