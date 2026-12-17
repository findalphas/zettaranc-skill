"""V2 收官版。静态研究、技术触发和实际可新增分别检查，结果只取自原始报告。"""
from datetime import date
from source_layout import method_sources
from functools import lru_cache
import json
import company_store as store
from company_store import need

CASH_FLOOR=100
VERSION="综合研究 2.16.3"
NEGATIVE=("收缩","量缩累库","收缩去库")


def quality_label(cash):
    if cash is None:
        return "待核"
    return "现金覆盖" if cash>=CASH_FLOOR else "现金转化偏低"


@lru_cache(maxsize=1)
def identity():
    # 指纹同时覆盖公司估值、行业阶段、量价与本页的判定依据。
    files=("decision_policy","research_lens","dossier","research_report","engine","company_model",
           "company_report","company_research","research_inputs","trading_calendar","simulation_calendar","research_records")
    return store.digest(method_sources(files))


def combine(values):
    return None if None in values else all(values)


def verdict(value):
    return {True:"入选",False:"拒绝",None:"缺项"}[value]


def evaluate(r):
    """项目定义的可证伪假设。严格区分未知、未通过及个人资金约束。"""
    a,gate,v,c=r["assumptions"],r["gates"],r["valuation"],r["cycle"]
    facts=r["rule_facts"]
    price=r["price"]
    mode=a.get("mandate","dynamic")
    need(mode in ("dynamic","integrated"),"研究用途无效")
    def field(key):
        value=a.get(key,"")
        need(isinstance(value,str) and len(value)<=300 and (not value or value.isprintable()),"研究依据限单行 300 字")
        return value.strip()
    stamp=field("evidence_day")
    lead=field("leader")
    need(lead in ("","yes","no"),"请选择龙头核对结果")
    if stamp:
        need(date.fromisoformat(stamp).isoformat()==stamp and stamp<=r["day"],"依据日期不可晚于研究日")
    rows=[]
    def add(section,key,label,value,rule):
        rows.append(dict(section=section,key=key,label=label,passed=value,rule=rule))
    if r["asset"]=="etf":
        add("选股","fund","基金穿透",None,"企业选股规则不适用。另核同日成分、互换及净敞口")
    else:
        stage=c["stage"]
        # 分化与累库不入选，缺失不当作未通过。
        add("选股","supply","行业供需",None if stage=="证据不足" else stage in ("扩张","降价去库"),
            stage+" · 要求扩张或降价去库。手录量价为假设")
        # 行业收入与公司 EPS 可以背离。仅在预测方向相反时让研究者补充解释。
        basis=field("earnings_basis")
        forecast=next((x.get("eps") for x in v.get("scenarios", ()) if x["name"]=="基准"), None)
        if (stage=="降价去库" and (c.get("revenue_change") or 0) < -1e-8
                and v.get("eps") is not None and forecast is not None and forecast>=v["eps"]):
            add("选股","earnings_basis","量价与盈利",True if basis else None,
                "量价推算收入下降，预测每股盈利未下降。"+("研究者解释："+basis if basis else "请补充产品结构、成本或股数等解释及出处"))
        proof=bool(field("advantage") and field("evidence_source") and stamp)
        add("选股","leader","龙头依据",lead=="yes" if proof and lead else None,
            "须明确是否领先并保存竞争优势、来源与依据日期，属于研究者判断")
        # 当期亏损或没有正盈利证据时，不能靠填写一个正比率确认现金覆盖。
        add("选股","cash","现金转化",None if v.get("cash_pct") is None or not v.get("positive_income")
            else quality_label(v["cash_pct"])=="现金覆盖",
            "要求正的当期盈利（手录核对 EPS），经营现金流 / 正净利润至少 100%，缺数待核")
        valid=not v.get("blocked") and not v.get("share_sensitivity") and v.get("value") and price
        add("选股","valuation","盈利与估值",price<=v["value"] if valid else None,
            "正盈利且基准估值不低于收盘。股数或口径有疑点先停用")
        add("选股","counter","未解除的反证",not bool(field("contrary")),
            "已填反证时暂停入选。空白仅表示未填报")
    aligned=facts["aligned"]
    env=gate["environment"]
    add("时机","market","市场",None if not aligned or env in ("防守待核","未知","待核") else
        env!="防守" and not r["local"]["conflict"],"同日市场不防守且无跨市场背离")
    relative=gate["relative"]
    add("时机","sector","行业强度",relative>0 if relative is not None and facts["sector_aligned"] else None,
        "行业近 20 日领先同日市场基准")
    add("时机","signal","入场与防线",facts["trigger"] if facts["warmed"] else None,
        "当日新触发有效 B 序列，收盘高于形态防线")
    add("时机","danger","量价风险",not facts["danger"] if facts["warmed"] else None,
        "无危险或陷阱标记")
    add("时机","calendar","交易日",True if facts["calendar"] else None,"交易日、日线连续性与年表已核")
    selection,timing=[combine([x["passed"] for x in rows if x["section"]==k]) for k in ("选股","时机")]
    overall=combine([selection,timing])
    missing=[x["label"] for x in rows if x["passed"] is None]
    rejected=[x["label"] for x in rows if x["passed"] is False]
    reasons=(["缺项 · "+"、".join(missing)] if missing else [])+(["未过 · "+"、".join(rejected)] if rejected else [])
    return dict(method=identity(),version=VERSION,mode=mode,checks=rows,selection=selection,
                timing=timing,triggered=overall,decision=verdict(overall),
                reason="。".join(reasons) or "行业、公司、估值及当日时机均通过",
                note="个人预算只限制模拟新增。专题摘录和相似案例作旁证，不自动判定龙头。")


def apply(r,last,stock,idx):
    g=r["gates"]
    checks=r["checks"]
    def aligned(code):
        return bool(code and checks.get(code,{}).get("end")==r["day"])
    signal=last.get("active")
    anchors={code:bars[-1]["c"] for code,bars in ((r["symbol"],stock),(r["benchmark"],idx))
             if bars and aligned(code)}
    r["rule_facts"]=dict(anchors=anchors,aligned=aligned(r["benchmark"]) and aligned(r["symbol"]),
        sector_aligned=aligned(r["sector"]),warmed=bool(last and aligned(r["symbol"])),
        trigger=bool(signal and signal["date"]==r["day"] and signal["line"]<last["c"]),
        danger=bool(last.get("danger") or last.get("trap")),
        calendar=not any("缺交易" in x or "年份未核定" in x or "日历断档" in x for x in r["notes"]))
    rule=r["policy"]=evaluate(r)
    # 综合条件只能进一步收紧动态仓许可。预算与只读权限一律保留。
    if rule["mode"]=="integrated" and rule["triggered"] is not True:
        g["reasons"].append("综合研究"+rule["decision"]+" · "+rule["reason"])
        g["passed"]=False


def appendix(r):
    policy=r.get("policy")
    if not policy:
        return []
    purpose="综合研究" if policy["mode"]=="integrated" else "动态观察"
    return ["","## 研究规则与执行范围","",policy["version"]+" · "+policy["method"],
            "模拟用途为"+purpose+"。综合研究"+policy["decision"]+"。"+policy["reason"],policy["note"],""]+[
        "- "+x["section"]+" · "+x["label"]+" · "+verdict(x["passed"])+"。"+x["rule"] for x in policy["checks"]]


def receipt_path(root,key):
    return store.safe(root,"local","records216","receipts",key+".json")


def seal(root,key,r):
    """只在用户保存新快照时记录本机首次保存时间。旧版记录不能追认为当日保存。"""
    if not r.get("policy"):
        return
    path=receipt_path(root,key)
    if path.exists():
        return
    signed=dict(id=key,report=r["fingerprint"],saved=store.now().isoformat(),method=r["policy"]["method"],
                symbol=r["symbol"],day=r["day"],mode=r["policy"]["mode"],company=bool(r.get("global_review")))
    store.atomic(path,dict(signed,sha256=store.digest(signed)))


def receipt(root,key,r):
    path=receipt_path(root,key)
    if not path.is_file():
        return None
    x=json.loads(path.read_bytes())
    fingerprint=x.pop("sha256")
    need(fingerprint==store.digest(x) and (x["id"],x["report"],x["method"])==
         (key,r["fingerprint"],r["policy"]["method"]),"保存回执与研究快照不符")
    return store.decode_time(x["saved"])


def checked(r):
    need(r.get("policy",{}).get("method")==identity(),"旧方法，原件仅回看")
    rule=evaluate(r)
    need(rule==r["policy"],"规则复判与原件不符")
    return rule


def first_saved(items):
    # 未齐时不自动封存。一旦资料齐备，入选和拒绝有完全相同的优先级。
    return min(items,key=lambda x:(x[3]["triggered"] is None,x[0],x[1]))


def _original(root,plan,code,day,instant,calendar):
    import research_records
    import simulation_calendar as clock
    need(plan.get("policy")==identity(),"该观察计划的综合规则已变更")
    calendar=calendar or {}
    session=clock.session(plan["market"],date.fromisoformat(day),calendar)
    need(session,"交易日待核")
    matches=[]
    # 先按回执确定当日首份完整综合研究，再找相应批次。后到行情不能改选。
    for file in store.safe(root,"local","records216","receipts").glob("*.json"):
        # 回执只包含定位信息。无关的快照损坏不应影响全名单登记。
        if len(file.stem)!=64 or not all(c in "0123456789abcdef" for c in file.stem):
            continue
        try:
            ticket=json.loads(receipt_path(root,file.stem).read_bytes())
        except (OSError,ValueError):
            continue
        if not isinstance(ticket,dict) or (ticket.get("symbol"),ticket.get("day"),ticket.get("mode"),ticket.get("company"))!=(
                code,day,"integrated",True):
            continue
        r=research_records.read(root,file.stem)
        if (r["symbol"],r["day"],r["benchmark"])!=(code,day,plan["benchmark"]):
            continue
        if r.get("policy",{}).get("mode")!="integrated" or r["policy"]["method"]!=identity():
            continue
        g=r.get("global_review",{})
        if not g.get("batch") or g.get("report",{}).get("historical"):
            continue
        collected=store.decode_time(g["collected"])
        if not session[1]<=collected<=instant or str(clock.localday(plan["market"],collected))!=day:
            continue
        plan_key=r["assumptions"].get("prospect_id")
        stamp=receipt(root,file.stem,r)
        if not stamp or not collected<=stamp<=instant or store.decode_time(plan["created"])>=stamp:
            continue
        if plan_key:
            import prospect_ledger as ledger
            if not ledger.calendar_matches(ledger.load(root,plan_key), plan, day, stamp,
                                           g["report"].get("session_calendar"), calendar):
                continue
        elif day[:4] in calendar:
            continue
        matches.append((stamp,file.stem,r,checked(r)))
    return first_saved(matches) if matches else None


def first_batch(root,plan,code,day,instant,calendar):
    item=_original(root,plan,code,day,instant,calendar)
    return item[2]["global_review"]["batch"] if item else None


def _match(root,plan,code,day,instant,b,calendar):
    item=_original(root,plan,code,day,instant,calendar)
    need(item and item[2]["global_review"]["batch"]==store.digest(b),
         "等待当日同批次的综合研究快照。请生成报告并保存")
    return item


def ready(root,plan,code,day,now,b,calendar=None):
    try:
        return _match(root,plan,code,day,now,b,calendar or {})[-1]["triggered"] is not None
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        return False


def candidate(root,plan,code,day,instant,b,report,calendar,evidence):
    """只返回参与判断的摘要和指纹，不将个人预算或持仓复制到全名单。"""
    signal=report["signal"]
    try:
        need(not evidence.get("replay") and not evidence.get("late"),"晚到批次不能复原事前综合研究")
        stamp,key,r,rule=_match(root,plan,code,day,instant,b,calendar)
        need(set(r["rule_facts"]["anchors"])=={code,plan["benchmark"]} and
             signal.get("last")==day and signal.get("close")==r["price"] and
             report["batch"]==r["global_review"]["batch"],"收盘或批次与综合报告不符")
        evidence=dict(evidence,policy=rule["method"],snapshot=key,study=r["fingerprint"],anchors=r["rule_facts"]["anchors"],
                      study_financial=r["decision"]["financial"],saved=stamp.isoformat(),
                      study_calendar=r["global_review"]["report"].get("session_calendar"),
                      selection=rule["selection"],timing=rule["timing"])
        return dict(symbol=code,triggered=rule["triggered"],decision=rule["decision"],reason=rule["reason"],
                    environment=r["gates"]["environment"],stage=signal.get("stage"),signal=r["gates"]["signal"],
                    line=r["gates"]["line"],close=r["price"],conditions={x["key"]:x["passed"] for x in rule["checks"]},
                    evidence=evidence)
    except (ValueError,OSError,KeyError,TypeError,IndexError) as exc:
        return dict(symbol=code,triggered=None,decision="缺项",
                    reason=str(exc)[:150] if isinstance(exc,ValueError) else "研究原件待核",evidence=evidence)
