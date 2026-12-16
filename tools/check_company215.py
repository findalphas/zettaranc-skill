"""离线独立复算公司研究的 JSON、内嵌中文报告及随附导出文件。

python -B -X utf8 tools/check_company215.py 导出目录
python -B -X utf8 tools/check_company215.py report.json --json
只使用导出的数字和标准库。通过表示列明的关系一致，不保证原始数据准确。
"""
import argparse
import calendar
import csv
from datetime import date, datetime, timedelta, timezone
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


def _change(x, y):
    return None if x is None or not y or y <= 0 else (x - y) * 100 / y


def _month(value):
    return int(value[:4]) * 12 + int(value[5:7])


def _pretty(x):
    return "待核" if x is None else format(x, ",.2f")


class Audit:
    def __init__(self, report):
        self.r = report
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
            key = "forecast" if row["provider"] == "Yahoo" or r["demo"] else "estimates"
            self.test("时点", "预期穿越", _local(_instant(r["source"][key]["received"]), s["region"]) <= day)
            if "eps" in row:
                self.eq("预期", "30 天", row.get("revision30"), _change(row["eps"], row.get("eps_30")))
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
                ytd.setdefault(k, x)
        stop = max([0] + [m for m in q if q[m].get("sales") is not None] + list(ytd))
        if stop not in (0, 3, 6, 9):
            raise ValueError("季度与年报无法对齐")
        self.eq("桥接", "months", segment["months"], stop)
        actual = [q.get(k, {}) for k in range(3, stop+1, 3)]
        complete = ytd.get(stop, {}) if stop else {}
        if stop:
            self.eq("桥接", "through", segment["through"], (complete or actual[-1])["period"])
        def amount(key):
            values = [x.get(key) for x in actual]
            if None in values:
                self.limits.append("缺季度明细，使用累计数复算 " + key)
                return complete[key]
            total = math.fsum(values)
            if complete.get(key) is not None:
                self.test("桥接", "本年累计与单季数不符 " + key, abs(complete[key]-total) <= abs(total)*.01)
            return total
        sales, earned = amount("sales"), amount("income")
        self.eq("桥接", "reported", segment["reported"], sales)
        self.eq("桥接", "earned", segment["earned"], earned)
        prior = [q.get(k - 12, {}).get("sales") for k in range(stop+3, 13, 3)]
        reference = a["sales"] if not stop else (math.fsum(prior) if all((v or 0) > 0 for v in prior)
                                                else sales * (12 / stop - 1))
        months = sorted(k for k in monthly if k > stop)
        fixed = math.fsum(monthly[k] for k in months)
        reference -= reference * len(months) / (12 - stop)
        self.eq("桥接", "fixed_months", segment.get("fixed_months", []), months)
        self.eq("桥接", "fixed_sales", segment.get("fixed_sales", 0), fixed)
        self.eq("桥接", "reference", segment["reference"], reference)
        return sales, earned, reference, fixed

    def model(self):
        r, m = self.r, self.r["model"]
        blocked = r["historical"] or r["asset"] != "EQUITY" or not r["annual"]
        for x in r["checks"]:
            other, base = x["external"], x["base"]
            gap = (other - base) * 100 / abs(base) if base else (0 if other == base == 0 else None)
            self.eq("交叉核对", x["metric"], x["change"], gap)
            self.eq("交叉核对", "年报", base, r["annual"][-1].get(x["metric"]))
            blocked |= abs(gap or 0) > 1 or (base == 0 and other != 0)
        if r["annual"]:
            a = r["annual"][-1]
            blocked |= any(v["kind"] == "splits" and v["day"] > a["period"] for v in r["actions"])
        if blocked:
            self.test("估值", "应暂停估值", not m["scenarios"] and not m.get("cash_sensitivity"))
        if not m["scenarios"]:
            self.test("估值", "缺失三情景却保留桥接", not m.get("bridge") and not m.get("cash_sensitivity"))
            self.limits.append("本报告未给出三情景和折现表，未对缺失数值进行估算。")
            return
        b, p, t = m["bridge"], m["assumptions"], r["signal"]
        sales, income, reference, fixed = self.bridge(a, b)
        share = a.get("diluted") or a["shares"]
        self.test("估值", "基础假设无效", p["pe"] > 0 and p["growth"] - p["stress"] > -100 and
                  p["discount"] > p["terminal"] and p["dilution"] > -100 and share > 0 and a["sales"] > 0)
        self.eq("估值", "shares", m["shares"], share)
        self.eq("估值", "currency", m["currency"], a["currency"])
        self.eq("估值", "period", m["period"], a["period"])
        count = share * (100 + p["dilution"]) / 100
        base = p["margin"] if p["margin"] is not None else _ratio(a["income"], a["sales"])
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
                self.eq("预期", "模型差异", row.get("model_delta"), _change(m["scenarios"][1]["eps"], row.get("eps")))
        discounts = [p["discount"] + k for k in (-1, 0, 1) if p["discount"] + k > max(p["terminal"], 0)]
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="导出目录、JSON 文件或 -（标准输入）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    path = Path(args.path)
    folder = path if path.is_dir() else None
    try:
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
