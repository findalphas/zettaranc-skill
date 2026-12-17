"""离线独立复算公司研究的 JSON、内嵌中文报告及随附导出文件。

python -B -X utf8 tools/check_company.py 导出目录
python -B -X utf8 tools/check_company.py report.json --json
python -B -X utf8 tools/check_company.py --study . --json
默认只使用导出的数字和标准库。--study 另行调用本项目工作台，离线联测本机全球批次。
通过表示列明的关系一致，不保证原始数据准确。
"""
import argparse
import calendar
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import sys


def _hash(report):
    data = {k: v for k, v in report.items() if k not in ("fingerprint", "markdown")}
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _instant(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("时间戳必须含时区")
    return dt.astimezone(timezone.utc)


def _local(dt, region):
    if region == "US":
        sundays = lambda m: [w[6] for w in calendar.Calendar().monthdayscalendar(dt.year, m) if w[6]]
        spring = datetime(dt.year, 3, sundays(3)[1], 7, tzinfo=timezone.utc)
        autumn = datetime(dt.year, 11, sundays(11)[0], 6, tzinfo=timezone.utc)
        hours = -4 if spring <= dt < autumn else -5
    else:
        hours = {"CN": 8, "TW": 8, "HK": 8, "JP": 9, "KR": 9}[region]
    return (dt + timedelta(hours=hours)).date()


def _ratio(x, y, factor=100):
    return None if x is None or not y or y <= 0 else factor * x / y


def _outside_five(current, anchor):
    return abs(Decimal(str(current))-Decimal(str(anchor)))*20>Decimal(str(anchor))


def _value(income, shares, multiple, rate=1):
    if income<=0 or not rate:
        return None
    return float(_exact(multiple)*_exact(rate)*_exact(income)/_exact(shares))


def _exact(value):
    return Fraction(str(value))


def _change(x, y):
    return None if x is None or not y or y <= 0 else (x - y) * 100 / y


def _month(value):
    return int(value[:4]) * 12 + int(value[5:7])


def _pretty(x):
    return "待核" if x is None else format(x, ",.2f")


class Audit:
    def __init__(self, report):
        self.r = report
        policy = report.get("valuation_policy") if isinstance(report, dict) else None
        self.modern = type(policy) is int and policy in (2, 3, 4)
        self.partial = type(policy) is int and policy in (3, 4)
        self.policy4 = type(policy) is int and policy == 4
        self.errors = []
        self.limits = ["未连接数据商，无法确认原件真伪、披露完整性、外汇牌价与前批次预期。",
                       "指纹仅检验内容一致性，不构成数字签名。未重判形态、研究观点及原文。"]
        self.counts = {}

    def test(self, area, label, passed):
        self.counts[area] = self.counts.get(area, 0) + 1
        if not passed:
            self.errors.append(area + " · " + label)

    def eq(self, area, field, actual, expected):
        same = (actual == expected and type(actual) is type(expected))
        if type(expected) in (float, int):
            same = type(actual) in (float, int) and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-7)
        self.test(area, f"{field} 实得 {actual}，应为 {expected}", same)

    def timeline(self):
        r = self.r
        self.eq("指纹", "fingerprint", r["fingerprint"], _hash(r))
        version = tuple(int(k) for k in r["version"].split(".")[:3])
        if version >= (2, 16, 5):
            self.test("业务", "新版报告必须核对 SEC 年报后损益", self.policy4)
        if version >= (2, 16, 3):
            self.test("业务", "新版报告不能退回旧版季度披露口径", self.partial)
        if version >= (2, 16) or "valuation_policy" in r:
            self.test("业务", "缺少适用的估值规则版本", self.modern)
        if not self.modern:
            self.limits.append("历史报告沿用当时算式，仅校验数值关系，不适用新版财务口径检查。")
        s, day, t = r["identity"], date.fromisoformat(r["day"]), r["signal"]
        self.eq("时点", "证券", r["symbol"], s["symbol"])
        collected = _instant(r["collected"])
        past = day < _local(collected, s["region"])
        self.eq("时点", "事后回看", r["historical"], past)
        self.test("时点", "严格模式使用未来批次", not (past and r["strict"]))
        for key, row in r["source"].items():
            self.test("时点", key + " 晚于采集", _instant(row["received"]) <= collected)
            self.test("指纹", key, re.fullmatch("[0-9a-f]{64}", row["sha256"]))
        for key, fields in (("annual", ["period"]), ("quarterly", ["period"]), ("alerts", ["day"]),
                            ("supplements", ["published"]), ("facts", ["period", "filed"]), ("actions", ["day"])):
            for row in r[key]:
                for field in fields:
                    self.test("时点", key + " " + row[field], date.fromisoformat(row[field]) <= day)
        self.eq("时点", "价格记录", bool(r["rows"]), bool(t.get("last")))
        if t.get("last"):
            received = _local(_instant(r["source"]["quotes"]["received"]), s["region"])
            self.test("时点", "价格晚于接收", date.fromisoformat(t["last"]) <= received)
            self.test("时点", "价格区间", date.fromisoformat(r["from_day"]) <= date.fromisoformat(t["last"]) <= day)
            for event in t["events"]:
                self.test("时点", "信号窗口", r["from_day"] <= event["day"] <= (event["end"] or t["last"]) <= t["last"])
        for row in r["estimates"]:
            key = "forecast" if row["provider"] in ("Yahoo","教学预期") or r["demo"] else "estimates"
            if self.modern:
                self.eq("预期", "预期来源分组", row.get("source_key"), key)
            self.test("时点", "预期穿越", _local(_instant(r["source"][key]["received"]), s["region"]) <= day)
            if "eps" in row:
                change = _change(row["eps"], row.get("eps_30"))
                if self.modern:
                    if row["eps"] is not None and row["eps"] < 0:
                        change = None
                    delta = row["eps"] - row["eps_30"] if row.get("eps_30") is not None and row["eps"] is not None else None
                    self.eq("预期", "30 天绝对额", row.get("change30"), delta)
                self.eq("预期", "30 天", row.get("revision30"), change)
                if "prior_batch" in row:
                    self.eq("预期", "跨批次", row["change_batch"], row["eps"] - row["prior_batch"])
            if row.get("actual") is not None and row.get("prior") is not None:
                self.eq("预期", "业绩差", row["surprise"], row["actual"] - row["prior"])

    def finance(self):
        for section in ("annual", "quarterly"):
            rows = self.r[section]
            periods = [v["period"] for v in rows]
            self.eq("财务", section + " 期间排序", periods, sorted(set(periods)))
            for i, row in enumerate(rows):
                def check(field, expected):
                    self.eq("财务", section + row["period"] + " " + field, row.get(field), expected)
                if row.get("ocf") is not None and row.get("capex") is not None:
                    check("fcf", row["ocf"] - abs(row["capex"]))
                for metric, key in (("gross_pct", "gross"), ("op_pct", "operating"), ("net_pct", "income"),
                                    ("rd_pct", "rd"), ("fcf_pct", "fcf")):
                    check(metric, _ratio(row.get(key), row.get("sales")))
                check("conversion", _ratio(row.get("ocf"), row.get("income")))
                if self.policy4 and row.get("ocf") is not None and (row.get("income") or 0)>0:
                    coverage = Decimal(str(row["ocf"]))*100/Decimal(str(row["income"]))
                    self.test("财务","现金转化率的十进制核算",row.get("conversion")==float(coverage))
                check("leverage", _ratio(row.get("liabilities"), row.get("assets")))
                check("liquidity", _ratio(row.get("current_assets"), row.get("current_liabilities"), 1))
                for prev in reversed(rows[:i]):
                    gap = (date.fromisoformat(row["period"]) - date.fromisoformat(prev["period"])).days
                    if prev["currency"] != row["currency"] or not 340 <= gap <= 390:
                        continue
                    for metric, key in (("year_pct", "sales"), ("profit_pct", "income"), ("stock_pct", "inventory")):
                        check(metric, _change(row.get(key), prev.get(key)))
                    if section == "annual":
                        if None not in (prev.get("inventory"), row.get("inventory")):
                            check("inventory_days", _ratio(row["inventory"] + prev["inventory"], row.get("cost"), gap/2))
                        if None not in (prev.get("equity"), row.get("equity")):
                            check("roe", _ratio(row.get("common"), row["equity"] + prev["equity"], 200))
                    break

    def bridge(self, a, segment):
        year = _month(a["period"])
        q = {_month(x["period"]) - year: x for x in self.r["quarterly"] if x["currency"] == a["currency"]}
        ytd, monthly = {}, {}
        for x in self.r["supplements"]:
            if x["currency"] != a["currency"]:
                continue
            period = x["period"]
            if x["kind"] == "月营收" and x.get("sales") is not None:
                k = _month(period) - year
                if 1 <= k <= 12:
                    self.test("桥接", "月收入异常", x["sales"] >= 0 and monthly.setdefault(k, x["sales"]) == x["sales"])
            if x["kind"] == "本年累计" and a["period"][5:7] == "12":
                k = (int(period[:4])*12 + int(period[-1])*3 if "Q" in period else _month(period)) - year
                prior = ytd.setdefault(k, x)
                if self.partial and k > 0:
                    self.test("桥接", "同一期间累计披露金额冲突", all(
                        prior.get(name) == x.get(name) for name in ("sales", "income")))
        stop = max([0] + [m for m in q if q[m].get("sales") is not None] + list(ytd))
        profits = [m for m, row in q.items() if m > 0 and
                   (row.get("common") is not None or row.get("income") is not None
                    or self.policy4 and (row.get("operating") is not None or row.get("eps") is not None))]
        if self.partial:
            stop = max([stop] + profits)
            for m in set(profits) | {m for m in q if q[m].get("sales") is not None} | set(ytd):
                if m > 0:
                    self.test("桥接", "已披露期间与季末不对齐", m % 3 == 0)
        elif any(m > stop for m in profits):
            self.limits.append("旧版按收入确定季度截止期，未计入后续缺收入的已披露利润或亏损。保留原值，须重算后再判断。")
        if stop not in (0, 3, 6, 9):
            raise ValueError("季度与年报无法对齐")
        self.eq("桥接", "months", segment["months"], stop)
        actual = [q.get(k, {}) for k in range(3, stop+1, 3)]
        complete = ytd.get(stop, {}) if stop else {}
        if stop:
            self.eq("桥接", "through", segment["through"], (complete or actual[-1])["period"])
        def amount(key):
            item = "common" if self.modern and a.get("common") is not None and key == "income" else key
            values = [x.get(item) for x in actual]
            if self.partial:
                # 独立反推各个截止期。最后一个缺项之后的单季不能与同期间累计重复相加。
                known = {0: 0}
                for end in range(3, stop+1, 3):
                    published = ytd.get(end, {}).get(key)
                    terms = values[:end//3]
                    missing = max((i for i, v in enumerate(terms, 1) if v is None), default=0)
                    anchor = next((k for k in range(missing*3, end+1, 3) if k in known), None)
                    if anchor is not None:
                        parts = [known[anchor]] + terms[anchor//3:]
                        total = sum(Decimal(str(x)) for x in parts) if self.policy4 else math.fsum(parts)
                        if published is not None:
                            matches = (abs(Decimal(str(published))-total) <= abs(total)/100 if self.policy4
                                       else abs(published-total) <= abs(total)*.01)
                            self.test("桥接", "本年累计与单季数不符 " + key, matches)
                        known[end] = total
                    elif published is not None:
                        self.limits.append("缺季度明细，使用累计数复算 " + key)
                        known[end] = published
                if stop not in known:
                    self.test("桥接", "已披露损益无法补齐 " + key, False)
                    raise ValueError("已披露期间缺少完整单季或累计 " + key)
                return _exact(known[stop]) if self.policy4 else known[stop]
            if None in values:
                self.limits.append("缺季度明细，使用累计数复算 " + key)
                return complete[key]
            total = math.fsum(values)
            if complete.get(key) is not None:
                self.test("桥接", "本年累计与单季数不符 " + key, abs(complete[key]-total) <= abs(total)*.01)
            return total
        sales, earned = amount("sales"), amount("income")
        self.eq("桥接", "reported", segment["reported"], float(sales))
        self.eq("桥接", "earned", segment["earned"], float(earned))
        prior = [q.get(k - 12, {}).get("sales") for k in range(stop+3, 13, 3)]
        months = sorted(k for k in monthly if k > stop)
        if self.policy4:
            if not stop:
                monthly_base = _exact(a["sales"]) / 12
            elif all((v or 0) > 0 for v in prior):
                monthly_base = sum(map(_exact,prior)) / (12 - stop)
            else:
                monthly_base = sales / stop
            reference = monthly_base * (12 - stop - len(months))
            fixed = sum(_exact(monthly[k]) for k in months)
        else:
            reference = a["sales"] if not stop else (math.fsum(prior) if all((v or 0) > 0 for v in prior)
                                                    else sales * (12 / stop - 1))
            fixed = math.fsum(monthly[k] for k in months)
            reference -= reference * len(months) / (12 - stop)
        self.eq("桥接", "fixed_months", segment.get("fixed_months", []), months)
        self.eq("桥接", "fixed_sales", segment.get("fixed_sales", 0), float(fixed))
        self.eq("桥接", "reference", segment["reference"], float(reference))
        return sales, earned, reference, fixed

    def disclosures(self):
        r = self.r
        grouped = {}
        for fact in r["facts"]:
            key = tuple(fact.get(k) for k in ("tag","interval","start","period","unit"))
            grouped.setdefault(key, []).append(fact)
        changes = {k: rows for k, rows in grouped.items() if len({x["value"] for x in rows}) > 1}
        listed = r["disclosure_versions"]
        self.eq("披露", "版本变化数量", len(listed), len(changes))
        for item in listed:
            key = tuple(item.get(k) for k in ("tag","interval","start","period","unit"))
            if key not in changes:
                self.test("披露", "缺失或重复版本", False)
                continue
            rows = sorted(changes.pop(key), key=lambda x: (x["filed"], str(x.get("accession") or "")))
            first, last = rows[0], rows[-1]
            latest = {x["value"] for x in rows if x["filed"] == last["filed"]}
            expected = dict(first=first["filed"],latest=last["filed"],first_value=first["value"],
                            latest_value=last["value"] if len(latest)==1 else None, ambiguous=len(latest)>1,
                            accessions=[x.get("accession") for x in rows])
            for name, value in expected.items():
                self.eq("披露", name, item[name], value)
        if r["annual"]:
            anchor = r["annual"][-1]
            indexed = {v["period"]:v for v in r["quarterly"] if v["period"]>anchor["period"]}
            indexed[anchor["period"]] = anchor
            for x in r["share_checks"]:
                self.eq("披露","证券",x["symbol"],r["symbol"])
                self.eq("披露","单位",x["unit"],"shares")
                self.test("披露","披露时间",x["period"]<=x["published"]<=r["day"]
                          and _local(_instant(x["received"]),r["identity"]["region"]).isoformat()<=r["day"]
                          and _instant(x["received"])<=_instant(r["collected"]))
                self.test("披露","文档",bool(re.fullmatch("[0-9a-f]{64}",x["sha256"])) and x["url"].startswith("https://"))
                field = {"ordinary_end":"shares","diluted_mean":"diluted"}[x["kind"]]
                self.eq("披露","主表股数",x["base"],indexed[x["period"]][field])
                if "issued" in x:
                    self.eq("披露","在外股数",x["value"],x["issued"]-x["treasury"])
                    self.test("披露","发股数量异常",0<=x["treasury"]<x["issued"])
                elif x["provider"]=="SEC":
                    self.test("披露","SEC 股数版本",any(
                        f.get("accession")==x.get("accession") and f["tag"]==x["kind"]
                        and f["period"]==x["period"] and f["value"]==x["value"]
                        and f["filed"]==x["published"] for f in r["facts"]))
                delta = 100*(x["value"]-x["base"])/abs(x["base"]) if x["base"] else None
                if self.policy4 and x["base"]:
                    anchor=Decimal(str(x["base"]))
                    delta=float((Decimal(str(x["value"]))-anchor)*100/abs(anchor))
                latest = max(v["published"] for v in r["share_checks"]
                             if (x["period"],x["kind"])==(v["period"],v["kind"])) == x["published"]
                self.eq("披露","股数差",x["change"],delta)
                self.eq("披露","新旧版本",x["latest"],latest)
                self.eq("披露","公告冲突",x["conflict"],latest and (delta is None or abs(delta)>1))
        if not r["annual"] or r["annual"][-1]["currency"] != "USD":
            return
        a = r["annual"][-1]
        for metric in (("sales","income","common","eps") if self.policy4 else ("sales","income","eps")):
            if a.get(metric) is None:
                continue
            candidates = [row for row in r["facts"] if row["interval"]=="FY"
                          and (not self.policy4 or row.get("unit","USD")==("USD/shares" if metric=="eps" else "USD"))
                          and (row["tag"]==metric or metric=="sales" and row["tag"]=="alt_sales")
                          and abs((date.fromisoformat(row["period"])-date.fromisoformat(a["period"])).days)<=10]
            latest = max((x["filed"] for x in candidates), default=None)
            expected = {x["value"] for x in candidates if x["filed"] == latest}
            audit_rows = [x for x in r["checks"] if x.get("tag") and x["metric"] == metric]
            self.test("披露", "SEC 最新年报核对 "+metric, {x["external"] for x in audit_rows} == expected)
            for x in audit_rows:
                self.test("披露", "申报原件匹配", any(
                    row["filed"] == latest and row.get("accession") == x.get("accession")
                    and row["period"] == x["period"] and row["tag"] == x["tag"] and row["value"] == x["external"]
                    for row in candidates))

    def sec_interim(self, a):
        """从原始事实和单季表重建核对范围，不能只复算报告选中的行。"""
        r = self.r
        fields = {"income","common","sales","alt_sales","operating","eps"}
        facts = r["facts"]
        active = {}
        for i, row in enumerate(facts):
            if row["tag"] in fields and row["period"] > a["period"]:
                key = (row["period"],row.get("start"),row["interval"],row.get("unit"),row["tag"])
                active.setdefault(key, []).append(i)
        if not self.policy4:
            if active and r["model"]["scenarios"]:
                self.limits.append("旧版未逐季核对 SEC 年报后损益。保留原值，请用原批次另行复算。")
            return False
        selected = set()
        for indexes in active.values():
            stamp = max(facts[i]["filed"] for i in indexes)
            selected.update(i for i in indexes if facts[i]["filed"] == stamp)
        checks = r.get("sec_checks",[])
        self.eq("披露","SEC 年报后损益覆盖",sorted(x["fact"] for x in checks),sorted(selected))
        if not selected:
            return False
        entries = {x["fact"]:x for x in checks}
        sources = r["source"]
        source = sources.get("facts",{})
        received = _local(_instant(source["received"]),r["identity"]["region"]).isoformat() if source else ""
        feed = sources.get("quarterly",{})
        available = _local(_instant(feed["received"]),r["identity"]["region"]).isoformat() if feed else ""
        issuer = re.search(r"/CIK([0-9]{10})\.json$",source.get("url",""))
        quarters = {x["period"]:x for x in r["quarterly"] if x["period"] > a["period"]}
        ends = [a["period"]] + sorted(quarters)
        blocked = False
        for i in selected:
            x = facts[i]
            item = entries.get(i,{})
            name = "sales" if x["tag"] == "alt_sales" else x["tag"]
            self.eq("披露","SEC 损益归属",item.get("metric"),name)
            start, end = x.get("start"), x["period"]
            comparable = bool(issuer and sources.get("sec",{}).get("url","").endswith(issuer[0])
                             and x.get("cik",issuer[1]) == issuer[1] and x.get("symbol",r["symbol"]) == r["symbol"]
                             and r["identity"]["region"]=="US" and x.get("accession") and end<=x["filed"]<=received
                             and x.get("unit")==a["currency"]+("/shares" if name=="eps" else "")
                             and x["value"] is not None and end<=available and end in quarters)
            equivalent = {"sales","alt_sales"} if name=="sales" else {name}
            conflict = any(facts[j]["value"]!=x["value"] and facts[j]["tag"] in equivalent
                           and facts[j]["period"]==end and facts[j].get("start")==start for j in selected)
            total = None
            if comparable:
                n = ends.index(end)
                single = x["interval"]=="Q"
                anchor = ends[n-1] if single else ends[0]
                profit = "income" if a.get("common") is None else "common"
                comparable = bool((single or x["interval"]=="YTD" and n in (2,3))
                                  and start==(date.fromisoformat(anchor)+timedelta(days=1)).isoformat())
                for k in range(1,n+1):
                    days = (date.fromisoformat(ends[k])-date.fromisoformat(ends[k-1])).days
                    row = quarters[ends[k]]
                    comparable &= (75<=days<=105 and row["currency"]==a["currency"]
                                   and row.get("sales") is not None and row.get(profit) is not None)
                if comparable and name!="eps":
                    parts = [quarters[key].get(name) for key in ends[1:n+1] if key>anchor]
                    if None in parts:
                        comparable = False
                    else:
                        total = sum(Decimal(str(v)) for v in parts)
                        comparable = abs(total-Decimal(str(x["value"])))<=abs(total)/100
            self.eq("披露","SEC 对照金额",item.get("base"),float(total) if total is not None else None)
            reject = not comparable or conflict
            self.eq("披露","SEC 损益异常标记",bool(item.get("reason")),reject)
            blocked |= reject
        return blocked

    def business(self, a):
        r, m = self.r, self.r["model"]
        period = date.fromisoformat(a["period"])
        year = period.year+1
        end = calendar.monthrange(year,period.month)[1]
        if period.day < calendar.monthrange(period.year,period.month)[1]:
            end = min(period.day,end)
        target = date(year, period.month, end)
        current = date.fromisoformat(r["day"])
        reasons = []
        if self.sec_interim(a):
            reasons.append("SEC 年报后损益未核实")
        if any(x["conflict"] for x in r.get("share_checks",[])):
            reasons.append("公告股数冲突")
        if current >= target:
            reasons.append("目标财年已到期")
        if any(len({x["external"] for x in r["checks"] if x.get("tag") and x["metric"]==k})>1
               for k in ("sales","income","common","eps")):
            reasons.append("最新申报冲突")
        recent = [q for q in r["quarterly"] if q["period"]>a["period"]]
        if (any(q["currency"]!=a["currency"] for q in recent) or len({_month(q["period"]) for q in recent})<len(recent)
                or self.policy4 and any(_month(q["period"])==_month(a["period"]) for q in recent)):
            reasons.append("季度币种或月份冲突")
        anchor = a.get("shares") or a.get("diluted")
        stock = [q for q in recent if q.get("shares") is not None]
        if any(not anchor or anchor<=0 or q["shares"]<=0 or
               (_outside_five(q["shares"],anchor) if self.policy4 else abs((q["shares"]-anchor)*100)>anchor*(5+1e-8))
               for q in stock):
            reasons.append("股本变化待核")
        common = a.get("common") is not None
        profit = a.get("common" if common else "income")
        if a.get("eps") is not None and (a.get("diluted") or 0)>0 and profit is not None:
            if abs(a["eps"]-profit/a["diluted"]) > max(.01,abs(a["eps"])/100)+1e-9:
                reasons.append("利润与稀释股数不匹配")
        if reasons:
            self.test("业务", "、".join(reasons)+"仍有可比价格或估值", not m["scenarios"]
                      and not m.get("cash_sensitivity") and all(m.get(k) is None for k in ("trailing_pe","implied_eps","implied_margin"))
                      and all(x.get("model_delta") is None and x.get("forward_pe") is None for x in r["estimates"]))
            self.limits.append("已核对暂停条件 · "+"、".join(reasons))
        if m.get("target") is None and not m["scenarios"]:
            return
        self.eq("业务","目标期",m.get("target"),target.isoformat())
        self.eq("业务","股数基期",m.get("share_anchor"),anchor)
        self.eq("业务","利润归属",m.get("profit_basis"),"普通股归属利润" if common else "净利润近似")
        self.eq("业务","利润",m.get("profit"),profit)
        history = m.get("share_history",[])
        self.eq("业务","季度股本记录",len(history),len(stock))
        for item, q in zip(history,stock):
            self.eq("业务","股数日期",item["period"],q["period"])
            self.eq("业务","期末股数",item["shares"],q["shares"])
            self.eq("业务","股数偏移",item["change"],_change(q["shares"],anchor))
        if m["scenarios"]:
            self.test("业务","有拦截仍给估值",not m.get("blocked"))

    def model(self):
        r, m = self.r, self.r["model"]
        blocked = r["historical"] or r["asset"] != "EQUITY" or not r["annual"]
        for x in r["checks"]:
            other, base = x["external"], x["base"]
            gap = (other - base) * 100 / abs(base) if base else (0 if other == base == 0 else None)
            if self.policy4 and base:
                gap = float((Decimal(str(other))-Decimal(str(base)))*100/abs(Decimal(str(base))))
            self.eq("交叉核对", x["metric"], x["change"], gap)
            self.eq("交叉核对", "年报", base, r["annual"][-1].get(x["metric"]))
            blocked |= abs(gap or 0) > 1 or (base == 0 and other != 0)
        if r["annual"]:
            a = r["annual"][-1]
            blocked |= any(v["kind"] == "splits" and v["day"] > a["period"] for v in r["actions"])
        if self.modern:
            self.disclosures()
            if r["annual"]:
                self.business(a)
        if blocked:
            self.test("估值", "应暂停估值", not m["scenarios"] and not m.get("cash_sensitivity"))
        if not m["scenarios"]:
            self.test("估值", "缺失三情景却保留桥接", not m.get("bridge") and not m.get("cash_sensitivity"))
            self.limits.append("本报告未给出三情景和折现表，未对缺失数值进行估算。")
            return
        b, p, t = m["bridge"], m["assumptions"], r["signal"]
        sales, income, reference, fixed = self.bridge(a, b)
        share = a.get("diluted") or a["shares"]
        stressed = (Decimal(str(p["growth"]))-Decimal(str(p["stress"])) if self.policy4 else p["growth"]-p["stress"])
        self.test("估值", "基础假设无效", p["pe"] > 0 and stressed > -100 and
                  p["discount"] > p["terminal"] and p["dilution"] > -100 and share > 0 and a["sales"] > 0)
        self.eq("估值", "shares", m["shares"], share)
        self.eq("估值", "currency", m["currency"], a["currency"])
        self.eq("估值", "period", m["period"], a["period"])
        count = share * (100 + p["dilution"]) / 100
        large = False
        # 老报告保持原协议。新版分母复核不使用主计算器返回的变化率。
        if tuple(int(k) for k in r["version"].split(".")[:3]) >= (2, 16, 1) or "share_sensitivity" in m:
            end=a.get("shares")
            large=bool(end and end>0 and (_outside_five(end,share) if self.policy4 else abs((end-share)*100/share)>5+1e-8))
            x=m.get("share_sensitivity")
            self.test("业务","分母差异敏感性",bool(x)==large)
            if large and x:
                self.test("业务","缺分母警示",any("稀释加权股数相差" in v for v in m["warnings"]))
                base_case=m["scenarios"][1]
                closing_eps=base_case["income"]/end
                closing_value=closing_eps*p["pe"]*m["fx"] if closing_eps>0 and m.get("fx") else None
                for k,v in dict(weighted=share,projected=count,closing=end,difference=(end-share)*100/share,
                                projected_eps=base_case["eps"],projected_value=base_case["quote_value"],
                                closing_eps=closing_eps,closing_value=closing_value).items():
                    self.eq("业务","股数情景 "+k,x.get(k),v)
        profit_basis = a.get("common") if self.modern and a.get("common") is not None else a.get("income")
        base = p["margin"] if p["margin"] is not None else _ratio(profit_basis, a["sales"])
        self.eq("估值", "margin", m["margin"], base)
        fx = m.get("fx")
        last = date.fromisoformat(t["last"]) if t.get("last") else None
        close = t["close"] if last and (date.fromisoformat(r["day"])-last).days <= 7 else None
        if a["currency"] == r["identity"]["currency"]:
            self.eq("估值", "同币种汇率", fx, 1)
        elif fx:
            self.test("时点", "汇率须在报价日前七天内", fx > 0 and 1 <= (last - date.fromisoformat(m["fx_day"])).days <= 7)
        price = close / fx if close and fx else None
        implied = price / p["pe"] if price else None
        self.eq("估值", "implied_eps", m["implied_eps"], implied)
        self.eq("估值", "trailing_pe", m["trailing_pe"], _ratio(price, a.get("eps"), 1))
        self.eq("估值", "情景数", len(m["scenarios"]), 3)
        for i, name in enumerate(("压力", "基准", "改善")):
            x = m["scenarios"][i]
            rate = p["growth"] + (i - 1) * p["stress"]
            margin = base + (i - 1) * p["margin_stress"]
            multiple = (4+i) * p["pe"] / 5
            future = fixed + reference + reference * rate / 100
            total = sales + future
            profit = income + future * margin / 100
            eps = profit / count
            local = multiple * eps if eps > 0 else None
            quote = fx * local if fx and local else None
            if self.policy4:
                # 严格检查最终相乘的值，常规近似比较会放过价格恰在收盘线时的末位错误。
                expected_pe=_exact(p["pe"])*(4+i)/5
                denominator=_exact(share)*(100+_exact(p["dilution"]))/100
                forecast=fixed+reference*(1+(_exact(p["growth"])+(i-1)*_exact(p["stress"]))/100)
                rate_base=_exact(base)/100 if p["margin"] is not None else _exact(profit_basis)/_exact(a["sales"])
                net=income+forecast*(rate_base+(i-1)*_exact(p["margin_stress"])/100)
                future,total,profit,eps=map(float,(forecast,sales+forecast,net,net/denominator))
                self.test("估值",name+" 净利润",x["income"]==profit)
                self.test("估值",name+" 十进制倍数",x["pe"]==float(expected_pe))
                local=_value(net,denominator,expected_pe)
                quote=_value(net,denominator,expected_pe,fx)
                self.test("估值",name+" 十进制原币价",x["local_value"]==local)
                self.test("估值",name+" 十进制折算价",x["quote_value"]==quote)
                if i==1 and large and m.get("share_sensitivity"):
                    self.test("业务","股数敏感性折算价",m["share_sensitivity"]["closing_value"]==_value(net,end,p["pe"],fx))
            for field, expected in dict(name=name, remaining=future, remaining_growth=rate, remaining_margin=margin,
                                        sales=total, income=profit, eps=eps, margin=_ratio(profit, total), pe=multiple,
                                        rate=_change(total, a["sales"]), local_value=local, quote_value=quote,
                                        change=_change(quote, close)).items():
                self.eq("估值", name + "." + field, x[field], expected)
            if i == 1:
                self.eq("估值", "implied_margin", m["implied_margin"], _ratio(implied * count if implied else None, total))
        for row in r["estimates"]:
            if row["currency"] != a["currency"] or not re.search(r"Year|^FY", row["target"]):
                continue
            self.eq("预期", "预期市盈率", row.get("forward_pe"), _ratio(price, row.get("eps"), 1))
            if str(int(a["period"][:4])+1) in row["target"]:
                eps = m["scenarios"][1]["eps"]
                delta = None if self.modern and eps<0 else _change(eps,row.get("eps"))
                self.eq("预期", "模型差异", row.get("model_delta"), delta)
        discounts = [p["discount"] + k for k in (-1, 0, 1) if p["discount"] + k > max(p["terminal"], 0)]
        if self.policy4:
            rates = [Decimal(str(p["discount"]))+k for k in (-1,0,1)]
            discounts = [float(d) for d in rates if d>max(Decimal(str(p["terminal"])),0)]
        if (a.get("fcf") or 0) <= 0:
            discounts = []
        cash = m.get("cash_sensitivity", [])
        self.eq("折现", "情景数", len(cash), len(discounts))
        for d, row in zip(discounts, cash):
            factor = (100 + p["growth"]) / (100 + d)
            flows = [factor ** y for y in range(1, 6)]
            tail = flows[-1] * (100 + p["terminal"]) / (d - p["terminal"])
            weight = math.fsum(flows + [tail])
            value = weight * a["fcf"] / count
            for key, expected in dict(discount=d, local=value, quote=value * fx if fx else None,
                                      terminal_pct=100 * tail / weight).items():
                self.eq("折现", key, row[key], expected)

    def markdown(self):
        r = self.r
        m, t = r["model"], r["signal"]
        lines = r["markdown"].splitlines()
        def has(prefix, *parts):
            self.test("中文报告", prefix, any(line.startswith(prefix) and all(v in line for v in parts) for line in lines))
        has("# " + r["symbol"] + " · " + r["day"] + " 公司研究")
        has("批次 " + r["batch"] + " · 报告 " + r["fingerprint"])
        has("虚构演练" if r["demo"] else "批次采集 " + r["collected"] + " · " + ("严格截点" if r["strict"] else "事后回看"))
        has("价格日 " + t.get("last", "缺"), "收盘 " + _pretty(t.get("close")) + " " + r["identity"]["currency"],
            "20 日相对 " + _pretty(t["relative"]) + " 个百分点", "基准 " + r["benchmark"])
        has("阶段" + t["stage"], "信号" + t["signal"], "防线 " + _pretty(t.get("line")) + "。")
        for key, title in (("annual", "年度"), ("quarterly", "单季")):
            for x in r[key][-6:]:
                has("- " + title + " " + x["period"] + " " + x["currency"],
                    "收入 " + _pretty(x.get("sales")) + "，", "净利润 " + _pretty(x.get("income")) + "，",
                    "经营现金 " + _pretty(x.get("ocf")) + "，", "库存 " + _pretty(x.get("inventory")) + "。")
        for x in r["estimates"]:
            has("- " + x["provider"] + " " + x["target"] + " " + x["currency"],
                "收入预期 " + _pretty(x.get("sales")) + "，", "EPS 预期 " + _pretty(x.get("eps", x.get("prior"))) + "，",
                "实际 " + _pretty(x.get("actual")) + "，", "30 天修订 " + _pretty(x.get("revision30")) + "%")
            if self.modern and "change30" in x:
                has("  - 30 天绝对变动 " + _pretty(x["change30"]) + " " + x["currency"])
        if self.modern and m.get("target"):
            has("基期 " + m["period"], "目标财年末 " + m["target"], m["profit_basis"])
        labels = dict(growth="收入增速 %", margin="净利率 %", dilution="股数变化 %", pe="市盈率",
                      stress="收入变化百分点", margin_stress="净利率变化百分点", discount="折现率 %", terminal="永续增速 %")
        params = next(x for x in lines if x.startswith("参数为演练假设。")).split("。", 1)[1].split("，")
        expected = [label + "=" + ("沿用年报" if m["assumptions"][k] is None else str(m["assumptions"][k]))
                    for k, label in labels.items()]
        self.eq("中文报告", "演练假设", sorted(params), sorted(expected))
        b = m.get("bridge") or {}
        if b.get("months"):
            has("截至 " + b["through"], "已披露收入 " + _pretty(b["reported"]) + "，", "净利 " + _pretty(b["earned"]) + "。")
        if b.get("fixed_months"):
            has("另有 " + str(len(b["fixed_months"])) + " 个月已披露收入 " + _pretty(b["fixed_sales"]) + "，")
        self.eq("中文报告", "情景数量", sum(" · 收入增速 " in line for line in lines), len(m["scenarios"]))
        for x in m["scenarios"]:
            has("- " + x["name"] + " · 收入增速 " + _pretty(x["rate"]) + "%", "净利率 " + _pretty(x["margin"]) + "%",
                "每股盈利 " + _pretty(x["eps"]) + " " + m["currency"], "估算价格 " + _pretty(x["quote_value"]) + " " + r["identity"]["currency"])
        for x in m.get("cash_sensitivity", []):
            has("- 现金流敏感性 · 折现率 " + _pretty(x["discount"]) + "%", "折算每股 " + _pretty(x["quote"]) + "，",
                "终值占比 " + _pretty(x["terminal_pct"]) + "%")
        for x in r["checks"]:
            has("- " + x["period"] + " " + x["source"], "主表 " + _pretty(x["base"]) + "，",
                "对照 " + _pretty(x["external"]) + "。")
        for x in r["source"].values():
            has("- " + x["name"] + " " + x["url"], x["received"], x["sha256"])
        for risk in r["risks"]:
            has("- " + risk)

    def files(self, folder):
        self.eq("文件", "report.md", (folder/"report.md").read_text("utf-8-sig") == self.r["markdown"], True)
        closes = {"quotes": {}, "market": {}}
        for key, count in (("quotes", "rows"), ("market", "market_rows")):
            path = folder / (key + ".csv")
            if not self.r[count] and not path.exists():
                continue
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.eq("文件", key, len(rows), self.r[count])
            days = [x["date"] for x in rows]
            self.test("文件", key + " 排序或截止日", days == sorted(set(days)) and max(days) <= self.r["day"])
            retrieved = _local(_instant(self.r["source"][key]["received"]), self.r["identity"]["region"])
            self.test("文件", key + " 数据晚于接收", date.fromisoformat(days[-1]) <= retrieved)
            closes[key] = {x["date"]: float(x["close"]) for x in rows}
            self.test("文件", key + " 收盘价", all(v > 0 and math.isfinite(v) for v in closes[key].values()))
            if key == "quotes":
                self.eq("文件", "末日", days[-1], self.r["signal"]["last"])
                self.eq("文件", "首日", days[0], self.r["from_day"])
                self.eq("文件", "收盘", float(rows[-1]["close"]), self.r["signal"]["close"])

        t = self.r["signal"]
        if not closes["quotes"]:
            return
        days = list(closes["quotes"])
        prices = list(closes["quotes"].values())
        tail = prices[-252:]
        self.eq("行情", "最大回撤", t["drawdown"], min(_change(v, max(tail[:i+1])) for i, v in enumerate(tail)))
        if "change20" in t:
            self.eq("行情", "当日涨跌", t["day_move"], _change(prices[-1], prices[-2]))
            self.eq("行情", "二十日涨跌", t["change20"], _change(prices[-1], prices[-21]))
            for n in (20, 60):
                self.eq("行情", str(n) + " 日均线", t["ma" + str(n)], math.fsum(prices[-n:])/n)
        if t["relative"] is not None:
            market = closes["market"]
            perf = _change(market[days[-1]], market[days[-21]])
            self.eq("行情", "相对变化", t["relative"], _change(prices[-1], prices[-21]) - perf)
        for e in t["events"]:
            i = days.index(e["day"])
            end = i + 20
            self.eq("行情", "事件终点", e["end"], days[end] if end < len(days) else None)
            result = _change(prices[end], prices[i]) if end < len(prices) else None
            self.eq("行情", "事件收益", e["change"], result)


def check(report, folder=None):
    audit = Audit(report)
    try:
        audit.timeline()
        audit.finance()
        audit.model()
        audit.markdown()
        if folder is not None:
            audit.files(Path(folder))
        else:
            audit.limits.append("未指定完整导出目录，未比对独立 Markdown 文件及行情明细。")
    except (ArithmeticError, TypeError, ValueError, LookupError, OSError, AttributeError, csv.Error, StopIteration) as exc:
        audit.errors.append("字段或文件异常 " + str(exc))
    return dict(ok=not audit.errors, counts=audit.counts, errors=audit.errors, limits=audit.limits)


def study(project):
    """仅复制指定目录中的已存全球批次。在临时目录调用工作台并重开快照，不登记交易。"""
    from tempfile import TemporaryDirectory
    from shutil import copyfile
    code = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(code), str(code / "zettaranc-research" / "scripts")]
    import company_research as app
    import company_store as store
    import research_records
    from tools.desk import lab

    project = Path(project).resolve()
    catalog = app.catalog(project)
    errors = []
    counts = {"证券": len(catalog), "批次": 0, "重开": 0, "分日原件": 0, "只读": 0, "估值": 0, "停算": 0, "基金": 0}
    results = []
    if not catalog:
        errors.append("未找到全球批次，请指定含 local/global215 的项目根目录。")
    with TemporaryDirectory(prefix="study-check-") as folder:
        root = Path(folder).resolve()
        data = Path("zettaranc-research/data")
        (root/data).mkdir(parents=True)
        for name in ("public-facts.json", "memory-industry.json", "memory-cycles.json", "sectors.json"):
            copyfile(code/data/name, root/data/name)
        for item in catalog:
            symbol = item.get("symbol")
            if not symbol:
                errors.append(item.get("error", "批次身份未核"))
                continue
            try:
                batches = list(store.history(project, app.identify(symbol)))
                for b in batches:
                    store.save(root, b)
            except (ValueError, OSError, TypeError, LookupError) as exc:
                errors.append(symbol+" · "+str(exc))
                continue
            for number, b in enumerate(batches):
                key = store.digest(b)
                counts["批次"] += 1
                try:
                    # 以非默认净利率做参数传递检查。其数值只为联测，不能用作盈利预测。
                    params = {"margin": 4.25}
                    a = dict(q=symbol, demo=False, batch=key, strict=True, parameters=params)
                    origin = app.research(root, a)
                    audit = check(origin)
                    store.need(audit["ok"], "原件复算异常 "+" ".join(audit["errors"][:3]))
                    origin_day = origin["day"]
                    close_day = origin["signal"].get("last")
                    store.need(close_day, "批次缺收盘日，无法联测")
                    ref = app.handoff(origin, params)
                    values = dict(q=symbol, demo=False, mode="global215", batch=key, day=close_day,
                                  origin_review=ref, confirm_review=True)
                    r = lab.handle("lab.study", values, root)
                    saved = research_records.dispatch(root, "records216.save",
                                                dict(demo=False, confirmed=True, fingerprint=r["fingerprint"]))
                    opened = research_records.dispatch(root, "records216.open", dict(demo=False, id=saved["id"]))
                    store.need(opened["report"] == r == json.loads(opened["document"]), "快照重开不符")
                    g = opened["report"]["global_review"]
                    report, decision = g["report"], r["decision"]
                    audit = check(report)
                    store.need(audit["ok"], "收盘日复算异常 "+" ".join(audit["errors"][:3]))
                    store.need(report["batch"] == key == g["batch"], "批次不符")
                    store.need(r["symbol"] == report["symbol"] == symbol and
                               r["day"] == report["day"] == close_day and
                               r["price"] == report["signal"].get("close") == origin["signal"]["close"],
                               "证券、资料日或价格不符")
                    store.need(g.get("original", report) == origin and decision["origin"] == ref["fingerprint"]
                               and decision["financial"] == report["fingerprint"], "原件或指纹不符")
                    model = report["model"]
                    store.need(decision["parameters"] == model["assumptions"] and
                               model["assumptions"]["margin"] == params["margin"], "参数丢失")
                    value = next((v["quote_value"] for v in model["scenarios"] if v["name"] == "基准"), None)
                    store.need(r["valuation"]["value"] == value, "一键研究和公司估值不一致")
                    status = "基金" if r["asset"] == "etf" else "估值" if value is not None else "停算"
                    counts[status] += 1
                    counts["重开"] += 1
                    counts["只读"] += int(r["read_only"])
                    counts["分日原件"] += int(origin_day != close_day)
                    results.append(dict(symbol=symbol, latest=number == 0, batch=key, origin_day=origin_day,
                                        day=close_day, close=r["price"], value=value, status=status,
                                        read_only=r["read_only"], reasons=r["valuation"].get("blocked", [])))
                except (ArithmeticError, ValueError, OSError, TypeError, LookupError, AttributeError) as exc:
                    errors.append(symbol+" "+key[:12]+" · "+str(exc))
    return dict(ok=not errors, counts=counts, errors=errors, studies=results,
                limits=["仅联测本机全球批次和内置专题。4.25% 为验证传参的假设，结果不可用于投资判断。"
                        "同一证券的不同批次分别计数。未联网、未导入个人持仓、未登记模拟交易。"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="导出目录、JSON 文件或 -（标准输入）")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--study", action="store_true", help="将 path 视为本机项目根目录，联测所有全球批次和快照重开")
    args = parser.parse_args()
    path = Path(args.path)
    folder = path if path.is_dir() else None
    try:
        if args.study:
            result = study(path)
        else:
            data = sys.stdin.buffer.read() if args.path == "-" else ((folder / "report.json") if folder else path).read_bytes()
            result = check(json.loads(data), folder)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("一致" if result["ok"] else "不一致", "，".join(k + " " + str(v) for k, v in result["counts"].items()))
        for text in result["errors"]:
            print("错误 ·", text)
        for text in result["limits"]:
            print("边界 ·", text)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
