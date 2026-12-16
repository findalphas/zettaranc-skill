"""七个独立研究问题。比较证据方向与分歧，不合成交易评分。"""
from collections import Counter
from itertools import combinations

from casebook import check


STANCE = {"support": "支持", "oppose": "反对", "neutral": "中性", "insufficient": "证据不足"}
RELATION = {"conflict": "方向相反", "agree": "方向一致", "unresolved": "暂不定向", "missing": "资料不足"}

# 顺序固定，既不按方向排序，也不让输入记录顺序改变比较对象。
METHODS = {
    "z": ("Z 哥体系", "日线结构与买点序列",
          "沿用项目基线，核对市场、行业、阶段、买点状态及防线。形态只作量化代理。",
          "有连续量价和同日市场对照，能区分试探、确认和失效。"),
    "growth": ("成长", "已披露年报至下一财年",
               "对照营收与利润的实际及前瞻增速，核实经营现金流与预期修订。",
               "连续可比的盈利年份，预测与财报的会计范围一致。"),
    "cycle": ("周期", "连续三至五个财年",
              "比较当前净利率与自身历史中位数，识别低位修复和高位回落风险。",
              "盈利能力随景气波动，业务与成本结构长期可比。"),
    "supply": ("产业供需", "相邻两份供需月报",
               "同产品同规格核对实际售价、出货、库存及毛利额。现货与合约只作旁证。",
               "可取得标的具体产品的连续月度资料，单位和规格可比。"),
    "momentum": ("动量", "五日与二十个交易日",
                 "对照同市场基准，观察两个期限扣费后超额方向及标的自身表现。",
                 "连续交易且相对强弱具有延续性，需要排查单日跳空。"),
    "reversion": ("均值回归", "前二十个交易日至当日",
                  "将今日复权收盘与此前二十日分布比较，偏低时检查企稳和基准压力。",
                  "价格中枢相对稳定，重大消息和趋势切换可能让旧均值失效。"),
    "event": ("事件驱动", "最近三十个自然日",
              "匹配首发前同口径预期和正式披露，跟踪更正与撤回，转载不增加独立证据。",
              "有明确披露时间、可验证的事前预期与指标方向。"),
}

# 每一对都给出能检验其分歧的下一项材料，避免单纯列出同向或反向。
CHECKS = {
    ("z", "growth"): "将财报披露日与买点成立日并列，核实盈利改善是否已在价格中提前反映。",
    ("z", "cycle"): "用上一轮利润率高点附近的失效案例，核对当前防线与高位换手。",
    ("z", "supply"): "核对同规格月报发布前后的量价和行业相对强度，区分提前反映与背离。",
    ("z", "momentum"): "核查涨幅是否集中于突破一日，以及回踩后买点防线是否仍有效。",
    ("z", "reversion"): "把均值偏离与关键 K 线位置并列，先查破位或趋势加速，再谈回归。",
    ("z", "event"): "按首发时刻划分前后交易日，确认形态形成时是否已能看到消息。",
    ("growth", "cycle"): "拆分收入增长与净利率扩张，按历史中位利润率重看盈利弹性。",
    ("growth", "supply"): "对照预测出具日和最新月报，核对产品收入占比与出货能否支撑增长。",
    ("growth", "momentum"): "把盈利预测修订日与五日、二十日相对走势对齐，排查预期抢跑。",
    ("growth", "reversion"): "核实盈利预期是否发生持续重估，旧价格中枢可能不再适用。",
    ("growth", "event"): "检查最新预测是否已吸收本次披露，订单还须跟踪收入确认与回款。",
    ("cycle", "supply"): "将年度利润率与月度单位毛利、库存方向对齐，核实周期拐点的时滞。",
    ("cycle", "momentum"): "用景气见顶后仍上涨的历史阶段作反例，核查价格领先期。",
    ("cycle", "reversion"): "区分价格均值和利润率中位数，核实两者的正常区间是否同时改变。",
    ("cycle", "event"): "分离一次性公告影响与可持续的利润率变化，复核下一份财报。",
    ("supply", "momentum"): "比较出货及库存变化与板块相对走势，查涨幅是否来自其他产品。",
    ("supply", "reversion"): "检查库存累积是否会持续压低成本或售价中枢，避免机械外推旧均值。",
    ("supply", "event"): "把新订单与实际出货、合同履行和库存核对，排除同一批需求被重复计算。",
    ("momentum", "reversion"): "核对偏离来自连续趋势还是单日异常，并观察回落后相对强度是否保留。",
    ("momentum", "event"): "将五日涨幅拆成首发前后两段，检查是否已提前计价。",
    ("reversion", "event"): "确认事件是否改变长期预期，再判断跳空后沿用旧均值是否合理。",
}


def _pair(a, b):
    left, right = a["key"], b["key"]
    values = {a["stance"], b["stance"]}
    shared = len(set(a["refs"]) & set(b["refs"]))
    if "insufficient" in values:
        relation, why = "missing", "至少一侧缺可用证据，不将缺项当成反对或中性。"
    elif "neutral" in values:
        relation, why = "unresolved", "至少一侧尚无方向，不能据此认定相互确认。"
    elif len(values) == 1:
        relation, why = "agree", "当前证据指向相同，仍需分别检验各自的失效条件。"
    else:
        relation, why = "conflict", "两种方法对偏强假设的判断相反，先核对期限和传导条件。"
    reason = (f"{a['name']}关注{a['horizon']}，{b['name']}关注{b['horizon']}。{why}"
              + (f"共用 {shared} 条输入记录，不能当作独立验证。" if shared else "未共用记录也不证明相互独立。"))
    return dict(left=left, right=right, relation=relation, shared=shared, reason=reason, check=CHECKS[left, right])


def compare(raw, envelope_hash, evidence):
    known = {r["sha256"] for r in evidence}
    indexed = {r["key"]: r for r in raw}
    check(set(indexed) == set(METHODS) and len(indexed) == len(raw), "研究方法重复或缺少，比较已停止")
    cards = []
    for key, (name, horizon, method, suitable) in METHODS.items():
        card = indexed[key]
        refs = sorted(set(card["refs"]))
        check(card["stance"] in STANCE and set(refs) <= known, "判断状态或证据指纹无法核对")
        check(refs or card["stance"] == "insufficient", "方向判断缺可核对的证据")
        check(card["counter"] and card["invalidation"] and card["summary"], "缺少反方依据或失效条件")
        cards.append(dict(card, name=name, horizon=horizon, method=method, suitable=suitable,
                          family="proxy" if key == "z" else "external", refs=refs, envelope_hash=envelope_hash))
    pairs = [_pair(a, b) for a, b in combinations(cards, 2)]
    tally = Counter(c["stance"] for c in cards)
    return cards, pairs, {k: tally[k] for k in STANCE}
