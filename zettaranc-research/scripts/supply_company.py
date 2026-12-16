"""供货约定、公司经营和普通股影响分开核算。只接收可见记录。"""
from datetime import date
from math import prod

from valuation_engine import amount, _price, _matching, _change, _ratio, _finite


TERMS = {
    "prepayment": ("采购预付", "核对实付时点、退款和后续抵扣。预付与采购额可能重叠，不能直接确认为利润。"),
    "expansion": ("客户出资扩产", "核对设备权属、优先供货、折旧与扩产后的利用率，出资额不等于收入。"),
    "contract": ("长期合同", "核对最低采购量、定价、解约和交付条款。框架上限不能当作已实现订单。"),
    "warrant": ("认股权证", "核对归属、期限、行权条件及结算方式。客户取得的权益可能稀释原股东。"),
    "financing": ("融资", "核对发行价、实际交割、新增股数和资金回报。融资款不属于经营利润。"),
}
STATUS = {"proposed": "拟议", "signed": "已签署", "paid": "已付款", "cancelled": "已取消", "expired": "已到期"}
SHARE_TYPES = {"warrant", "financing"}


def window_return(rows, calendar, identity, start, end):
    """要求共同窗口两个端点均有经交易日历核实的有效复权收盘。"""
    if identity["state"] != "listed":
        return None
    bars = {r["date"]: r for r in rows if r["kind"] == "bar"}

    def price(day):
        if not day:
            return None
        listing = next((r for r in reversed(rows) if r["kind"] == "identity" and r["date"] <= day), None)
        if not listing or listing["state"] != "listed":
            return None
        bar = bars.get(day)
        _, reason = _price(bar, calendar.get((identity["market"], day)), identity)
        return None if reason else bar["adjusted"]

    first, last = price(start), price(end)
    return _change(last, first) if start and start < end else None


def _splits(rows, start, end):
    return prod(r["value"] for r in rows if r["kind"] == "action" and r["action"] == "split"
                and start < r["date"] <= end)


def _shares(statement, rows, day):
    count = amount(statement, "shares")
    if count is None:
        return None
    value = _finite(count * _splits(rows, statement["date"], day))
    if value <= 0:
        raise ValueError("拆并股后股数无效")
    return value


def _dilution(base, additions):
    if base is None or additions is None:
        return None
    return additions / (base + additions)


def _contracts(rows, current, shares, day):
    # snapshot 已按生效日排序，同一生效日只剩该日截止时刻的最后一版。
    latest = {r["deal"]: r for r in rows if r["kind"] == "commitment"}
    deals, counts, warnings = [], [], []
    for r in sorted(latest.values(), key=lambda item: (item["date"], item["deal"])):
        instrument = r["instrument"]
        label, caution = TERMS[instrument]
        active = r["status"] not in ("cancelled", "expired")
        if not active:
            caution = "现已失效，不计未来承诺或潜在新增。请另核已履行部分。"
        elif r["status"] == "proposed":
            caution = "方案未落实，不能当成已付款。 " + caution
        elif r["status"] == "signed":
            caution = "签署不等于资金到账。 " + caution
        if active and r["amount"] is None and instrument != "warrant":
            caution += " 金额未披露，不能按零处理。"
        new = None
        if active and instrument in SHARE_TYPES:
            if not current or r["date"] <= current["date"]:
                caution += " 事件不在可核股本日之后，需确认是否已经计入。"
            elif r["new_shares"] is None:
                caution += " 缺潜在新增股数。"
            else:
                new = _finite(r["new_shares"] * _splits(rows, r["date"], day))
                if new != r["new_shares"]:
                    caution += " 潜在股数按后续拆并调整，行权价仍为协议原价，须核对调整条款。"
            counts.append((r["status"], new))
        deals.append(dict(r, active=active, meaning=f"{label} · {STATUS[r['status']]}",
                          caution=caution, adjusted_new_shares=new, dilution=_dilution(shares, new)))
    if counts and any(n is None for _, n in counts):
        warnings.append("有未核对的新增股数或时点，停止合计稀释。请补齐未计入期末股本的股份。")
    if not counts:
        warnings.append("未见可计入的有效股权工具，无法据此排除其他稀释。")
    if any(status == "proposed" for status, _ in counts):
        warnings.append("潜在新增包含拟议方案，假设所有列示工具均新增发行，不代表实际交割。")
    if not deals:
        warnings.append("当前资料未收录客户或融资约定，不能推断没有合作。")

    def total(items):
        if items and all(value is not None for value in items):
            return _finite(sum(items))
        return None

    potential = total([n for _, n in counts])
    contracted = total([n for status, n in counts if status != "proposed"])
    return deals, potential, contracted, warnings


def company(rows, identity, calendar, start, day):
    statements = [r for r in rows if r["kind"] == "statement" and r["period"] == "FY"]
    current = statements[-1] if statements else None
    prior = statements[-2] if len(statements) > 1 else None
    notes = []
    valid = current and current["scope"] == "consolidated" and current["standard"] != "other"
    if not valid:
        notes.append("缺可核合并年报或会计准则，未用产品收入推算公司利润。")
    if current and current["currency"] != identity["currency"]:
        notes.append("公司年报与证券币种不同，单列原币财报，不与报价直接比较。")
    if prior and not (valid and _matching(prior, current) and
                      358 <= (date.fromisoformat(current["date"]) - date.fromisoformat(prior["date"])).days <= 372):
        notes.append("相邻年报期间、币种、准则或合并范围不可比，停算同比。")
        prior = None
    if not prior:
        notes.append("缺少连续可比年报，无法确认利润与每股变化是否同步。")
    stmt = current if valid else None
    revenue, profit, cfo, capex = (amount(stmt, f) for f in ("revenue", "net_income", "cfo", "capex"))
    shares = _shares(stmt, rows, day)
    old_shares = _shares(prior, rows, day)
    eps = _ratio(profit, shares)
    old_eps = _ratio(amount(prior, "net_income"), old_shares)
    fcf = cfo - capex if cfo is not None and capex is not None else None
    deals, additions, contracted, risks = _contracts(rows, stmt, shares, day)
    notes.extend(risks)
    dilution = _dilution(shares, additions)
    after = _ratio(profit, shares + additions) if dilution is not None else None
    if shares:
        notes.append("每股值为归母利润除以拆并股调整后的期末股数，未经加权平均，不能替代公告 EPS。")
    if after is not None:
        notes.append("按利润不变测算潜在摊薄，未计融资所得、回购、资金收益和行权概率。")
    if fcf is not None and fcf < 0:
        notes.append("经营现金流低于资本开支，扩产回报和资金来源需要另核。")
    if profit is not None and profit <= 0:
        notes.append("处于亏损或盈亏平衡期，股数增加使每股亏损收窄也不能视为盈利改善。")
    change = window_return(rows, calendar, identity, start, day)
    if change is None:
        notes.append("共同窗口端点缺少可核的日历或复权收盘，不用其他日期替代。")
    data = dict(current=current, previous=prior, revenue=revenue, net_income=profit, shares=shares,
                eps=eps, fcf=fcf, cfo=cfo, capex=capex, revenue_growth=_change(revenue, amount(prior, "revenue")),
                profit_growth=_change(profit, amount(prior, "net_income")), share_growth=_change(shares, old_shares),
                eps_growth=_change(eps, old_eps), potential_shares=additions, dilution=dilution, pro_forma_eps=after,
                contracted_shares=contracted, contracted_dilution=_dilution(shares, contracted),
                adjusted_return=change, return_start=start, return_end=day, warnings=notes)
    return data, deals
