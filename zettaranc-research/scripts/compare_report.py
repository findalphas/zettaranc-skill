"""多策略比较的中文离线报告。所有视角共享一份查询和证据。"""
from collections import Counter

from compare_methods import STANCE, RELATION
from valuation_report import _text, _pct, _table


def _source(card):
    return "体系量化代理" if card["family"] == "proxy" else "外部实验"


def render(r):
    p, risk = r["performance"], r["risk"]
    who = r["identity"]
    sector = r["sector"]["symbol"] if r["sector"] else "未指定"
    mode = "模拟研究" if r["demo"] else "个人研究"
    lines = [f"# {_text(who['symbol'])} · 多策略比较", "",
             f"**{mode}**　资料日 {r['day']}　可用截止 {r['at']}　" + ("严格采集" if r["strict"] else "按可用时刻"),
             "", "## 同一问题，七种判断", "",
             "各项证据是否支持标的当前偏强的假设？每种方法的期限和失效条件不同。", "",
             _text(r["summary"][0]), "", _text(r["summary"][1])]
    cards = {c["key"]: c for c in r["cards"]}
    _table(lines, ["视角", "来源", "期限", "方向", "判断"],
           [(c["name"], _source(c), c["horizon"], STANCE[c["stance"]], c["summary"]) for c in cards.values()])
    lines.extend(["", "## 共同口径", "", f"市场 {who['market']}　币种 {who['currency']}　行业对照 {_text(sector)}　"
                  f"供需产品 {r['product']}。七项使用相同的数据版本和风险假设。"])
    if p["reason"]:
        lines.extend(["", _text(p["reason"]), "", f"已核实 {p['n']} / 20 个区间，不补值。"])
    else:
        lines.extend(["", f"{p['start']} 至 {p['end']}，二十个交易日的复权收盘历史对照。"
                      "标的扣除一次往返成本，基准为同期毛收益。该表未模拟七套交易。"])
        _table(lines, ["标的毛收益", "基准", "扣费后", "净超额", "标的最大回撤"],
               [[_pct(p[k]) for k in ("gross", "benchmark", "net", "excess", "drawdown")]])
    lines.extend(["", f"压力损失率为跌幅 {_pct(risk['stress'])} 加往返成本 {_pct(risk['cost'])}，合计 {_pct(risk['loss'])}。"
                  f"预算占净值 {_pct(risk['budget'])}，不加杠杆的假设敞口上界为 {_pct(risk['ceiling'])}。"
                  "此处只检查预算，未据此改变判断或推导建议仓位。",
                  "", "## 优先复核的分歧"])
    if r["conflicts"]:
        _table(lines, ["视角一", "视角二", "共同输入条数", "下一步核对"],
               [(cards[x["left"]]["name"], cards[x["right"]]["name"], x["shared"], x["check"])
                for x in r["conflicts"]])
    else:
        lines.extend(["", "没有明确相反的方向。请核实缺项和中性意见，不能据此推定一致。"])
    lines.extend(["", "## 逐项依据与反证"])
    evidence = {x["sha256"]: x for x in r["evidence"]}
    for c in cards.values():
        refs = [evidence[h] for h in c["refs"]]
        kinds = Counter(x["kind"] for x in refs)
        lines.extend(["", f"### {c['name']} · {_source(c)} · {STANCE[c['stance']]}", "",
                      _text(c["summary"]), "", "**适用环境**　" + c["suitable"],
                      "", "**计算方法**　" + c["method"], "", "**观察依据**", ""])
        lines.extend("- " + _text(s) for s in c["facts"])
        lines.extend(["", "**反证与限制**", ""])
        lines.extend("- " + _text(s) for s in c["counter"])
        lines.extend(["", "**失效与复核**　" + _text(c["invalidation"])])
        if refs:
            lines.extend(["", "输入记录共 " + str(len(refs)) + " 条，按类别为 " +
                          "、".join(f"{k} × {n}" for k, n in sorted(kinds.items())) + "。"])
        else:
            lines.extend(["", "无可核实的相关记录。"])
    lines.extend(["", "## 全部两两对照", "", "共同输入按两项实际引用记录的指纹交集计数。共用记录不增加独立证据。"])
    _table(lines, ["视角一", "视角二", "关系", "共同输入", "核实问题"],
           [(cards[x["left"]]["name"], cards[x["right"]]["name"], RELATION[x["relation"]], x["shared"], x["check"])
            for x in r["pairs"]])
    lines.extend(["", "## 使用边界", "", *["- " + _text(t) for t in r["warnings"]]])
    if r["reading"]:
        lines.extend(["", "## 体系代理的纪要对照", "", "纪要仅用于核对体系方法。单篇发布时间未核实，量化阈值由项目设定。", ""])
        lines.extend(f"- {x['note']} · {x['anchor']}　{x['topic']}" for x in r["reading"])
    lines.extend(["", "## 数据与复算", "", "可见日线逐行保留在 JSON。下表列出其余证据与修订，记录指纹可与各视角的引用逐项核对。"])
    _table(lines, ["资料日期", "类别", "编号", "版本", "可用时刻", "采集时刻", "来源", "指纹前缀"],
           [(x["date"], x["kind"], x["id"], x["version"], x["known"], x.get("collected", "未知"),
             x["source"], x["sha256"][:12]) for x in evidence.values() if x["kind"] != "bar"])
    lines.extend(["", f"程序版本 {r['version']}　批次入库 {r['imported'] or '内置模板'}　入库截止 {r['vintage'] or '未限'}", "",
                  f"- 基线规则 {r['baseline']['version']}　`{r['baseline']['sha256']}`",
                  f"- 交易日历 {r['calendar']['version']}　`{r['calendar']['sha256']}`",
                  f"- 资料批次 `{r['revision']}`", f"- 可见证据 `{r['evidence_hash']}`",
                  f"- 共同口径 `{r['envelope_hash']}`", f"- 计算结果 SHA-256 `{r['fingerprint']}`", ""])
    return "\n".join(lines)
