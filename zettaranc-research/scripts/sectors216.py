"""六个产业专题。只读发行人披露摘要，实际数据和自设压力情景分开。"""
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
import json
import math
import re

from casebook import check
from memory215_feed import digest, serial, iso, instant


HOSTS = set("""
www.sec.gov investors.broadcom.com nvidianews.nvidia.com investor.lumentum.com
ir.coherent.com www.asml.com investors.axt.com investor.asml.com ir.amkor.com
www.ibiden.com investor.tsmc.com www.umc.com investors.gf.com
www.constellationenergy.com blog.google investors.vertiv.com ir.amd.com investor.equinix.com
""".split())
LIMIT_DAYS = 150
METHOD = "同一份披露内复算。金额、比率、流量和余额各用原单位。跨公司不能直接相加。"
GATE = "严格日截点要求披露及采集 UTC 日期都早于资料日。"
REPLAY = "事后回看含当日披露及后来采集的材料，不能复原盘中信息。"
CAUTION = "公告只说明交易安排。保障供应的成本与普通股股东的买入价和回报须分开估算。"


def _number(x):
    return type(x) in (int, float) and -1e15 < x < 1e15 and math.isfinite(x)


def _catalog(root):
    path = Path(root) / "zettaranc-research" / "data" / "sectors216.json"
    data = json.loads(path.read_bytes())
    topics = data["topics"]
    check(data["format"] == 1 and topics.keys() == DRIVERS.keys(), "产业资料版本不一致")
    seen = set()
    for row in data["rows"]:
        h = digest(serial({k: v for k, v in row.items() if k != "sha256"}))
        check(h == row["sha256"] and row["key"] not in seen, "产业资料校验失败或有重复记录")
        seen.add(row["key"])
        check(row["sect"] in topics and row["codes"] and
              set(row["codes"]) <= {x[0] for x in topics[row["sect"]]["tickers"]}, "披露对象不一致")
        check(iso(row["period"]) <= iso(row["published"]) <= instant(row["collected"]).date().isoformat(),
              "产业资料日期顺序有误")
        for url in (row.get("index"), row["url"]):
            if url is not None:
                u = urlsplit(url)
                check(u.scheme == "https" and u.netloc in HOSTS and len(url) <= 600 and
                      not any(c in url for c in '\\<>"\r\n()'), "产业资料外链未核准")
        if "response_sha256" in row:
            check(re.fullmatch("[a-f0-9]{64}", row["response_sha256"]), "原始响应指纹格式有误")
        check(len(row["pair"]) == 2 and row["pair"][1] and row["table"], "期间说明缺失")
        for label, unit, base, value in row["table"]:
            check(label and unit and (base is None or (row["pair"][0] and _number(base))) and
                  _number(value), "产业资料单位、基期或数据有误")
    return data


def _match(topics, q):
    if not isinstance(q, str):
        return None, None
    q = q.upper().strip().lstrip("$")
    for key, t in topics.items():
        if q in {x.upper() for x in [key, t["title"], *t["aliases"]]}:
            return key, None
        for code, *names in t["tickers"]:
            terms = {x.upper() for x in [code, *names]}
            if code == "4062.T":
                terms.add("4062.JP")
            else:
                terms.add(code + ".US")
                if code == "GOOG":
                    terms.add("GOOGL.US")
            if q in terms:
                return key, code
    return None, None


def _metric(label, unit, base, value):
    delta = value - base if base is not None else None
    growth = (value / base - 1) * 100 if base and base > 0 and value >= 0 and unit != "%" else None
    text = ""
    if growth is not None:
        text = f"{growth:+.2f}%"
    elif delta is not None:
        text = f'{delta:+.2f} ' + ("个百分点" if unit == "%" else unit)
    return dict(label=label, unit=unit, base=base, value=value, delta=delta, growth=growth,
                change=text or "无比较值")


def _derive(key, table):
    """按披露内字段名复算，禁止跨主体、跨报告相乘。"""
    v = {m["label"]: m["value"] for m in table}
    if key in ("nv", "nvQ", "avgoQ"):
        a = "AI 半导体收入" if key == "avgoQ" else "数据中心收入"
        b = "合并收入" if key == "avgoQ" else "营收"
        value = v[a] / v[b] * (1000 if key == "nv" else 1)
        return f"按披露精度折算，{a}占{b}约 {value:.2%}"
    if key == "amdQ":
        return f'数据中心分部营业利润率约 {v["数据中心营业利润"] / v["数据中心收入"]:.2%}'
    if key in ("axcap", "liteeq", "cohreq"):
        count = v[table[0]["label"]]
        return f'股数 × 发行价约 {count * v["发行价"] / 1e6:,.2f} 百万美元，未扣费用'
    if key == "aaoi1":
        return f'按签发条款，余下 {v["最多可购"] - v["初始已归属"]:,} 股有待归属'
    if key in ("amkr", "amkrQ", "amkr23"):
        return f'先进产品占公司销售约 {v["先进产品销售"] / v["总销售"]:.2%}'
    if key in ("tsm", "tsmQ", "tsm23"):
        return f'合并收入除以约当片数为 {v["营收"] / v["12 英寸约当出货"] * 1e6:,.0f} 新台币/片，含非晶圆业务'
    if key in ("vrt", "vrtQ"):
        return f'按披露精度计算，营业利润率约 {v["营业利润"] / v["净销售"]:.2%}'
    if key == "eqix":
        return f'经常性收入占合并营收约 {v["经常性收入"] / v["营收"]:.2%}'
    if key in ("cohr", "cohr27"):
        return f'数据中心与通信占两分部合计收入约 {v["数据中心与通信收入"] / sum(v.values()):.2%}'
    return ""


def _visible(r, day, strict):
    if strict:
        return r["published"] < day and instant(r["collected"]).date().isoformat() < day
    return r["published"] <= day


def _observation(row, cite):
    m = [_metric(*args) for args in row["table"]]
    item = {k: row[k] for k in ("key", "sect", "codes", "period", "published", "title", "kind",
                                 "pair", "note", "risk")}
    item.update(cite=cite, metrics=m, derived=_derive(row["key"], m))
    snippets = []
    for z in m:
        prefix = f'{z["base"]:,} → ' if z["base"] is not None else ""
        suffix = "（" + z["change"] + "）" if z["base"] is not None else ""
        snippets.append(f'{z["label"]} {prefix}{z["value"]:,} {z["unit"]}{suffix}')
    item["fact"] = " · ".join([row["title"], " → ".join(filter(None, row["pair"])),
                            "，".join(snippets)]) + f'〔{cite}〕'
    return item


# 对比同份披露内两类变量的方向。避免不同公司的基期、币种或财政年度误配。
PAIRS = (("营收", "毛利率"), ("营业利润率", "稀释每股收益"), ("数据中心与通信收入", "工业收入"),
         ("净销售额", "售出新光刻机"), ("净销售额", "净订单额"), ("先进产品销售", "毛利率"),
         ("计算业务占比", "先进产品销售"), ("订单同比", "营业利润"))


def _counterexamples(rows):
    examples = []
    for row in rows:
        by = {x["label"]: x for x in row["metrics"]}
        for a, b in PAIRS:
            if a not in by or b not in by:
                continue
            left, right = by[a], by[b]
            # 个别订单只公布同比增速，以该增速本身判断方向。
            d1 = left["value"] if a == "订单同比" else left["delta"]
            d2 = right["delta"]
            if d1 is None or d2 is None or d1 * d2 >= 0:
                continue
            first = f'{d1:+g}%' if a == "订单同比" else left["change"]
            examples.append(f'{row["title"]} · {a} {first}，{b} {right["change"]}〔{row["cite"]}〕')
    return examples


def _snapshot(data, sector, symbol, day, strict):
    iso(day)
    check(type(strict) is bool, "请选择严格或回看")
    t = data["topics"][sector]
    candidates = [r for r in data["rows"] if
                  (symbol in r["codes"] if symbol else r["sect"] == sector) and _visible(r, day, strict)]
    rows, refs, facts, risks = [], [], [], []
    for r in sorted(candidates, key=lambda r: (r["published"], r["period"], r["key"]), reverse=True):
        ref = {k: r[k] for k in ("key", "title", "url", "period", "published", "collected", "sha256",
                                "index", "response_sha256") if k in r}
        ref["hash_scope"] = "人工核对字段摘要"
        refs.append(ref)
        row = _observation(r, len(refs))
        rows.append(row)
        facts.append(row["fact"])
        risks.append(row["title"] + " · " + row["risk"] + f'〔{len(refs)}〕')
    financial = [r["period"] for r in rows if r["kind"] in ("季报", "年报")]
    age = (date.fromisoformat(day) - date.fromisoformat(max(financial))).days if financial else None
    status = "截至该日缺少披露" if not rows else "仅有事件或余额" if age is None else (
        "历史资料已过期" if age > LIMIT_DAYS else "部分披露可核")
    counterexamples = _counterexamples(rows)
    risks = ["同份披露方向相反 · " + s for s in counterexamples] + risks
    risks.insert(0, (GATE if strict else REPLAY) + " " + CAUTION)
    if age is None or age > LIMIT_DAYS:
        risks.insert(0, "缺近 150 日经营期末数据，不能据此判断当前景气。")
    result = dict(symbol=symbol or sector, sector=sector, topic=t["title"], day=day, strict=strict,
                  status=status, age=age, facts=facts, risks=risks, sources=refs, observations=rows,
                  counterexamples=counterexamples)
    result["fingerprint"] = digest(serial(result))
    return result


def record(root, q, day, strict=False):
    """统一报告只取直接关联的公司披露。同一公司可横跨多个专题。"""
    data = _catalog(root)
    sector, symbol = _match(data["topics"], q)
    if not sector:
        return None
    result = _snapshot(data, sector, symbol, day, strict)
    result.pop("observations")
    result["fingerprint"] = digest(serial({k: v for k, v in result.items() if k != "fingerprint"}))
    return result


def _field(label, default=0, low=-100, high=500):
    return dict(label=label, default=default, low=low, high=high)


def _pair(key, label, value, low=.01, high=100):
    return {key + str(i): _field(stage + label, value, low if i == 0 else 0, high)
            for i, stage in enumerate(("原", "新"))}


CAP = _field("合格供给变化 %")
DEMAND = _field("订单量变化 %", 10)
DRIVERS = {
    "compute": ({"servers": _field("投产服务器变化 %", 10), **_pair("chips", "单机卡数", 8, 1, 256),
                 "capacity": CAP},
                "卡需求 = 投产服务器 × 单机卡数。交付受合格供给约束。分别模拟 GPU 或定制芯片。"),
    "optics": ({"cards": _field("互联卡数变化 %", 20), **_pair("ports", "每卡连接数", 4, .01, 256),
                **_pair("optical", "光连接占比 %", 50), "capacity": CAP},
               "光口需求 = 互联卡数 × 每卡连接数 × 光连接占比。两期采用相同端口口径。"),
    "tools": ({"orders": DEMAND, **_pair("accept", "可验收或获批比例 %", 80), "capacity": CAP},
              "可交付需求 = 订单量 × 验收或许可比例。设备与衬底分开试算。"),
    "package": ({"orders": DEMAND, "area": _field("可加工面积变化 %", 20),
                 **_pair("yield", "良率 %", 80), "size": _field("单件面积变化 %", 10, -90)},
                "合格供给 = 可加工面积 × 良率 ÷ 单件面积。只模拟一道封装或载板工序。"),
    "foundry": ({"orders": DEMAND, "wafers": _field("名义月产能变化 %"),
                 **_pair("util", "计划稼动率 %", 85)},
                "排产上限 = 名义月产能 × 计划稼动率。假设两期可售约当片比例一致。"),
    "power": ({"orders": _field("所需 IT 负载变化 %", 15), "grid": _field("可用并网功率变化 %"),
               "pue0": _field("原 PUE", 1.3, 1, 5), "pue1": _field("新 PUE", 1.2, 1, 5)},
              "可服务 IT 功率 = 可用并网功率 ÷ PUE。只模拟可交付负载，不代表设备收入。")
}
COMMON = {"price": _field("单位售价变化 %", -10), "cost": _field("单位变动成本变化 %"),
          "gross": _field("基期毛利率假设 %", 40, -100, 100),
          "fixed": _field("固定经营费用占原收入 %", 20, 0, 200),
          "shares": _field("股数变化 %", 10, -90),
          "premium": _field("买入价相对基期价格变化 %", 0, -90, 1000)}


def _scenario(sector, supplied):
    drivers, rule = DRIVERS[sector]
    fields = {**drivers, **COMMON}
    check(type(supplied) is dict and supplied.keys() <= fields.keys(), "情景参数不属于当前专题")
    v = {k: supplied.get(k, x["default"]) for k, x in fields.items()}
    for k, x in fields.items():
        check(_number(v[k]) and x["low"] <= v[k] <= x["high"], f'{x["label"]} 超出范围或缺失')
    def ratio(k):
        return 1 + v[k] / 100
    def change(k):
        return v[k+"1"] / v[k+"0"]
    if sector == "compute":
        demand, cap = ratio("servers") * change("chips"), ratio("capacity")
    elif sector == "optics":
        demand = ratio("cards") * change("ports") * change("optical")
        cap = ratio("capacity")
    elif sector == "tools":
        demand, cap = ratio("orders") * change("accept"), ratio("capacity")
    elif sector == "package":
        demand, cap = ratio("orders"), ratio("area") * change("yield") / ratio("size")
    elif sector == "foundry":
        demand, cap = ratio("orders"), ratio("wafers") * change("util")
    else:
        demand, cap = ratio("orders"), ratio("grid") / change("pue")
    units = min(cap, demand)
    sales = 100 * units * ratio("price")
    costs = (100 - v["gross"]) * units * ratio("cost") + v["fixed"]
    profit0, profit = v["gross"] - v["fixed"], sales - costs
    # 仅在基期、情景均盈利时比较买入价对应的每股营业利润率。
    relative = (profit / profit0 / ratio("shares") / ratio("premium") - 1) * 100 if (
        profit0 > 0 and profit > 0) else None
    floor = (costs + profit0 * ratio("shares") * ratio("premium")) / units - 100 if (
        profit0 > 0 and units > 0) else None
    return dict(fields=fields, rule=rule, inputs=v, demand=(demand-1)*100, supply=(cap-1)*100,
                units=(units-1)*100, revenue=sales, baseline=profit0, operating=profit,
                per_share=profit / ratio("shares"), relative=relative, price_floor=floor,
                bound="平衡" if math.isclose(demand, cap) else "供给受限" if cap < demand else "需求受限",
                note="演练以基期供需平衡、收入 100 和股数 1 为起点。销售成本随量变化，经营费用固定。"
                     "每股营业利润与买入价之比仅用来比较经营负担，未计税、利息、资本开支或估值变化，不能当成投资收益。")


def _fmt(x):
    return "不可比" if x is None else f"{x:+.2f}%"


def markdown(r):
    sim = r["simulation"]
    lines = [f'# {r["topic"]} · {r["symbol"]} · {r["day"]}', "", r["status"], "",
             r["flow"], "", r["watch"], "", r["counter"], "", METHOD, "",
             "## 披露与反证", "", *["- " + line for line in r["risks"] if "〔" not in line], ""]
    if r["counterexamples"]:
        lines += ["同一披露的方向差异，按表内基期复算。", "", *["- " + s for s in r["counterexamples"]], ""]
    for x in r["observations"]:
        lines += ["- " + x["fact"], "  - " + x["note"], "  - " + x["risk"]]
        if x["derived"]:
            lines += ["  - " + x["derived"]]
    lines += ["", "## 压力演练 · 自设参数", "", sim["rule"], "", sim["basis"], "", sim["note"], "",
              *[f'- {a["label"]}　{sim["inputs"][k]}' for k, a in sim["fields"].items()],
              "", f'需求 {_fmt(sim["demand"])}，供给 {_fmt(sim["supply"])}，交付 {_fmt(sim["units"])}，{sim["bound"]}。',
              f'情景收入 {sim["revenue"]:.2f}，营业利润 {sim["baseline"]:.2f} → {sim["operating"]:.2f}，'
              f'新每股营业利润 {sim["per_share"]:.2f}。',
              f'每股营业利润与买价之比变化 {_fmt(sim["relative"])}，维持原比值所需售价变化 {_fmt(sim["price_floor"])}。',
              "", "## 资料与时间", "", "摘要指纹只校验结构化字段。另列的响应指纹校验原始字节。", ""]
    for i, ref in enumerate(r["sources"], 1):
        index = f' · [提交时间]({ref["index"]})' if "index" in ref else ""
        lines += [f'- 〔{i}〕[{ref["title"]}]({ref["url"]}){index} · 截至 {ref["period"]} · '
                  f'披露 {ref["published"]} · 采集 {ref["collected"]} · 字段摘要 {ref["sha256"]}']
        if ref.get("response_sha256"):
            lines += ["  - 原始响应 " + ref["response_sha256"]]
    return "\n".join(lines + ["", "报告指纹 " + r["fingerprint"], ""])


def report(root, day, sector=None, q=None, strict=False, inputs=None, anchor=None):
    data = _catalog(root)
    topics = data["topics"]
    check(sector in (None, "") or (isinstance(sector, str) and sector in topics), "请选择六个专题之一")
    detected, code = _match(topics, q)
    check(q in (None, "") or detected, "该对象没有专题档案，请按专题查看")
    sector = sector or detected or "compute"
    t = topics[sector]
    check(not detected or detected == sector or code in {a[0] for a in t["tickers"]}, "对象与专题不符")
    result = _snapshot(data, sector, code, day, strict)
    result.pop("fingerprint")
    check(inputs is None or type(inputs) is dict, "情景输入格式有误")
    values = dict(inputs or {})
    basis = "毛利率为自设假设"
    if anchor not in (None, ""):
        matches = [(r, z) for r in result["observations"] if anchor == r["key"] for z in r["metrics"]
                   if z["label"] == "毛利率" and z["unit"] == "%"]
        check(len(matches) == 1, "资料日或对象下没有对应毛利率，请重新选取")
        row, gross = matches[0]
        check("gross" not in values or values["gross"] == gross["value"], "不能同时指定不同的毛利率")
        values["gross"] = gross["value"]
        basis = f'只借用 {row["title"]} 的合并毛利率〔{row["cite"]}〕，不代表专题内其他公司'
    result.update(flow=t["flow"], watch=t["watch"], counter=t["counter"], method=METHOD,
                  topics={k: {"title": v["title"], "codes": [a[0] for a in v["tickers"]]}
                          for k, v in topics.items()},
                  simulation=dict(_scenario(sector, values), anchor=anchor or None, basis=basis))
    result["fingerprint"] = digest(serial(result))
    result["markdown"] = markdown(result)
    return result


def dispatch(root, action, obj):
    check(action in ("sectors216", "sectors216.report") and type(obj) is dict, "仅支持读取产业专题")
    check(type(obj.get("demo", False)) is bool and not ("inputs" in obj and obj["inputs"] is None),
          "模式或参数有误")
    return report(root, day=obj.get("day"), sector=obj.get("sector"), q=obj.get("q"),
                  strict=obj.get("strict", False), inputs=obj.get("inputs"), anchor=obj.get("anchor"))
