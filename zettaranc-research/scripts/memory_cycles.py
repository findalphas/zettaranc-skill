"""按原披露频率核对下行周期。企业均价、行业报价和持仓敞口分开处理。"""
from datetime import date
import re
import unicodedata

from casebook import check
import memory_feeds as feed


MAX_AGE = 62
FUND_MAX_AGE = 7


def bind(sku, declared, selected):
    """新版模板声明产品。旧模板仍可使用，只有显式标明或能辨认的品类才可自动核对。"""
    token = unicodedata.normalize("NFKC", sku).upper().replace(" ", "")
    kinds = {code for code, pattern in (("DRAM", r"DRAM|DDR[2-9]"),
                                        ("HBM", r"HBM|高带宽"),
                                        ("NAND", r"NAND|[SMQT]LC|闪存"))
             if re.search(pattern, token)}
    if "HBM" in kinds and "DRAM" in kinds and "DDR" not in token:
        kinds.remove("DRAM")
    if declared is not None:
        check(isinstance(declared, str) and declared.strip().upper() in ("DRAM", "NAND", "HBM"),
              "请为每行自备资料填写 product（DRAM、NAND 或 HBM）")
        kinds.add(declared.strip().upper())
    if selected:
        kinds.add(selected)
    check(len(kinds) <= 1, "自备资料的产品、SKU 与所选品类冲突，请重新选择文件")
    return next(iter(kinds), None), ("文件声明" if declared is not None else
                                     "旧模板规格识别" if re.search(r"DRAM|DDR[2-9]|NAND|HBM|[SMQT]LC|闪存|高带宽", token)
                                     else "旧模板手选")


def lag_windows(spot, contract):
    """传导观察按月对齐，保留分子、分母的每个窗口。"""
    for lag in range(4):
        for month, left in sorted(spot.items()):
            end = feed.month(month, lag)[:7]
            right = contract.get(end)
            if left is not None and right is not None:
                yield dict(lag=lag, start=month, end=end, spot=left, contract=right)


def holding(row, shock, day, citation):
    parts = row["components"]
    use = sorted(set(shock or {}) & set(parts))
    weights = {k: v["combined"] for k, v in parts.items()}
    net = round(sum(weights.values()), 5)
    check(abs(net - row["mapped"]) <= .0001, "基金归并权重不符")
    gross = sum(abs(v) for v in weights.values())
    impacted = sum(abs(weights[k]) for k in use)
    contributions = {k: weights[k] * shock[k] / 100 for k in use}
    age = (date.fromisoformat(day) - date.fromisoformat(row["period"])).days
    return dict(period=row["period"], components=parts, selected=row["selected"], mapped=net,
                count=row["count"], cite=citation, stale=age > FUND_MAX_AGE, age=age,
                affected=round(sum(weights[k] for k in use), 5) if use else None,
                coverage=100 * impacted / gross if gross and use else None,
                contribution=sum(contributions.values()) if use else None, contributions=contributions,
                unmatched=sorted(set(shock or {}) - set(parts)),
                omitted=sorted(set(parts) - set(use)), gross=gross)


def fiscal(item):
    return f'{item["period"][:4]}Q{int(item["period"][5:7]) // 3}'


def streaks(rows):
    """连续季度均价复合变化。跳过无位元口径或缺失环比的季度，禁止跨断点累计。"""
    spans = []
    last = None
    for r in sorted(rows, key=lambda item: item["period"]):
        d = r["period"]
        if r["bits"] is None or r["price"] is None or r["price"] >= 0:
            last = None
            continue
        if last is None or feed.month(last, 3) != d:
            spans.append(dict(first=fiscal(r), quarters=0, price=0., bits=0., citations=[]))
        out = spans[-1]
        for key in ("price", "bits"):
            out[key] = (100 + out[key]) * (1 + r[key] / 100) - 100
        out.update(last=fiscal(r), quarters=out["quarters"] + 1,
                   effect=(1 + out["price"] / 100) * (100 + out["bits"]) - 100)
        out["citations"].append(r["cite"])
        last = d
    return spans


def archive(root, day, product, strict, history, cite, visible, source, elasticity):
    out = dict(quarters=[], annual=[], episodes=[], groups=[], spans=[])
    if product == "HBM":
        return out
    path = root / "zettaranc-research" / "data" / "memory-cycles.json"
    if not path.is_file():
        return dict(out, warning="历史扩展包缺失，仅保留原始观察。")
    data = feed.unpack(path)
    def known(row):
        return row["period"] <= day and visible(row["ref"], day, strict)
    pairs = [dict(row) for row in history if row["measured"]]
    for row in data["hynix"]:
        if not known(row):
            continue
        bits, price = row[product]
        if bits is None and price is None:
            continue
        item = dict(period=row["period"], bits=bits, price=price, note=row["note"],
                    cite=cite(source(row["ref"], row["period"])))
        out["quarters"].append(item)
        if not row.get("unit_unknown"):
            pairs.append(item)
    for start, end in ((2006, 2009), (2010, 2014), (2015, 2020)):
        sample = [(r["period"], r["bits"], r["price"]) for r in pairs
                  if start <= int(r["period"][:4]) <= end and None not in (r["bits"], r["price"])]
        if sample:
            e = elasticity(sample)
            out["groups"].append(dict(start=start, end=end, observed=len(sample),
                                      **{k: e[k] for k in ("count", "up", "both_down", "offset", "median")}))
    out["spans"] = streaks(pairs)
    for row in data["micron"]:
        if not known(row) or not visible(row["sec"], day, strict):
            continue
        period = row["period"]
        prev = out["annual"][-1] if out["annual"] else {}
        prior = prev.get("inventory") if prev.get("year") == row["year"] - 1 else None
        item = {k: row[k] for k in ("period", "year", "inventory", "sales", "capex", "gross")}
        item.update(row[product], scope="Trade NAND" if product == "NAND" and row["year"] <= 2018 else product,
                    inventory_yoy=(row["inventory"] / prior - 1) * 100 if prior else None,
                    cite=cite(source(row["ref"], period)), sec=cite(source(row["sec"], period)))
        out["annual"].append(item)
    for row in data["events"]:
        if row["product"] == product and known(row):
            item = {k: v for k, v in row.items() if k != "ref"}
            out["episodes"].append(dict(item, cite=cite(source(row["ref"], row["period"]))))
    return out


def rate(x):
    if x is None:
        return "未量化"
    return f"{x:+g}%" if isinstance(x, (int, float)) else x


def notes(history):
    if not history["groups"] and not history["episodes"] and not history["annual"]:
        return []
    lines = ["", "## 下行与反转 · 分开检验", "",
             "海力士季度环比。收入为位元与均价乘积近似，未计汇率或结构变化。缺任一数字不进入统计。"]
    for g in history["groups"]:
        lines.append(f'- {g["start"]}–{g["end"]} 年 {g["observed"]} 个完整季度，'
                     f'{g["count"]} 次降价，{g["both_down"]} 次量价同降，{g["offset"]} 次量增抵价。')
    for event in history["episodes"]:
        lines.append(f'- {event["period"]} · {event["window"]} {event["context"]} · '
                     f'{event["observation"]}〔{event["cite"]}〕')
    if history["annual"]:
        lines += ["", "美光产品年度同比，金额为合并口径百万美元。近似区间保留文字，不计入季度传导。",
                  "", "|财年|产品|均价|出货|收入|单位成本|合并库存|采购固定资产|年报与财务来源|",
                  "|---|---|---|---|---|---|---|---|---|"]
        for x in history["annual"]:
            lines.append(f'|{x["year"]}|{x["scope"]}|{rate(x["asp"])}|{rate(x["bits"])}|'
                         f'{rate(x["revenue"])}|{rate(x["cost"])}|{x["inventory"]:g}|{x["capex"]:g}|'
                         f'〔{x["cite"]}〕〔{x["sec"]}〕|')
    return lines
