"""策略监测中文离线报告。与工作台使用同一批已截断的统计和证据。"""
from valuation_report import _pct, _table, _text


STATUS = dict(ok="有效", pending="未到期", missing="缺行情", purged="跨段", overlap="重叠",
              absent="缺观察", calendar="缺日历")
STATES = dict(alert="衰减预警", watch="留意", stable="未达预警线", insufficient="证据不足")


def _name(g):
    return f"{g['rule']} · {g['market']} · {g['environment']} · {g['horizon']} 日"


def _pp(value):
    return "—" if value is None else f"{value * 100:+.3f}"


def render(r):
    s, p, reg = r["summary"], r["plan"], r["registration"]
    mode = {"demo": "模拟研究", "prospective": "本机事前登记", "replay": "个人历史回放"}[reg["mode"]]
    lines = [f"# {_text(p['id'])} · 策略持续监测", "",
             f"**{mode}**　资料日 {r['day']}　可用截止 {r['at']}　" + ("严格采集" if r["strict"] else "按公开时刻"),
             "", f"观察 {s['observed']} / {s['expected']}，覆盖 {_pct(s['coverage'])}。"
             f"共 {len(r['groups'])} 组，衰减预警 {s['alerts']} 组。触发后净超额不为正的有效窗口有 {s['failures']} 个。",
             "", "每个观察点拆成四个期限。同一标的可能多次出现，窗口数不能视为独立样本数。"]
    _table(lines, STATUS.values(), [[s["counts"][k] for k in STATUS]])
    lines.extend(["", "## 冻结方案", "", f"计划可用 {p['known']}，本机首次登记 {reg['registered'] or '教学演练'}。"
                  f"样本外从 {p['start']} 到 {p['end']}，{p['split']} 起为近期段。"
                  f"往返成本 {p['cost_bps']} 个基点。各段至少 {p['min_count']} 笔、3 个时间块，"
                  f"覆盖均须达到 {_pct(p['min_coverage'])}，净超额降幅预警线 {p['decay']*100:g} 个百分点。",
                  "", "观察池 " + "、".join(_text(x) for x in p["universe"]) + "。", "",
                  _text(p["basis"]), "", "环境分类为 " + "、".join(_text(x) for x in p["environments"]) + "。"])
    _table(lines, ["市场", "基准", "抽样日"], [(m, p["benchmarks"][m], "、".join(days))
                                       for m, days in sorted(p["schedule"].items())])
    _table(lines, ["规则", "买点", "版本", "定义"], [(k, v["signal"], v["version"], v["definition"])
                                              for k, v in sorted(p["rules"].items())])
    lines.extend(["", "## 衰减监测", "", "按规则、市场、当时环境与期限单列。变化为近期减前段，"
                  "近似 95% 区间和变化均以百分点计。相交持有期合并为时间块。"])
    groups = sorted(r["groups"], key=lambda g: list(STATES).index(g["state"]))
    if groups:
        _table(lines, ["分组", "前段笔数/块", "近期笔数/块", "前段净超额", "近期净超额", "变化", "下界", "上界", "结论", "依据"],
               [(_name(g), *(f"{g[k]['n']}/{g[k]['clusters']}" for k in ("reference", "recent")),
                 _pct(g["reference"]["excess"]), _pct(g["recent"]["excess"]), _pp(g["change"]),
                 _pp(g["low"]), _pp(g["high"]), STATES[g["state"]], g["reason"]) for g in groups])
    else:
        lines.extend(["", "尚无可见分组。"])
    lines.extend(["", "## 对照与成本", "", "未触发组按相同价格与成本口径模拟。同日差是两组同日净超额均值之差，再按日期等权。"
                  "窗口覆盖只看有效、缺行情和缺日历。信号覆盖按同一规则和市场核对，缺观察会影响所有环境。"])
    labels = {"reference": "前段触发", "recent": "近期触发", "control_reference": "前段未触发", "control_recent": "近期未触发"}
    if groups:
        _table(lines, ["分组", "样本", "有效/总", "信号覆盖", "窗口覆盖", "胜/负或平", "毛收益", "基准", "成本", "净收益",
                       "净超额", "MFE", "MAE", "配对日", "同日差"],
               [(_name(g), label, f"{a['n']}/{a['total']}", _pct(a["signal_coverage"]), _pct(a["coverage"]),
                 f"{a['wins']}/{a['losses']}", *(_pct(a[k]) for k in ("gross", "benchmark", "cost", "net", "excess", "mfe", "mae")),
                 a.get("paired_days", "—"), _pct(a.get("paired_gap"))) for g in groups for key, label in labels.items()
                for a in [g[key]]])
    lines.extend(["", "## 限制与反证", "", *["- " + _text(x) for x in r["warnings"]]])
    if r["reading"]:
        lines.extend(["", "## 纪要对照", "", "仅供核对研究思路，单篇发布时间未核实。统计与阈值由项目设计。", ""])
        lines.extend(f"- {x['note']} · {x['anchor']}　{x['topic']}" for x in r["reading"])
    if r["windows"]:
        lines.extend(["", "## 逐窗复查", "", "从次一交易日开盘至第 N 日收盘。MFE、MAE 为标的相对开盘的最大有利和不利波动。"
                      "失败指触发后净超额小于或等于零。空值不参加平均。"])
        _table(lines, ["观察日", "标的", "分组", "触发", "起日", "末日", "状态", "净超额", "MFE", "MAE", "当时依据", "处理原因"],
               [(w["date"], w["symbol"], _name(w), {True: "是", False: "否", None: "未知"}[w["triggered"]],
                 w["entry_day"] or "—", w["exit_day"] or "—",
                 "失败" if w["status"] == "ok" and w["triggered"] and w["excess"] <= 0 else STATUS[w["status"]],
                 _pct(w["excess"]), _pct(w["mfe"]), _pct(w["mae"]), w["observation_reason"] or "—", w["reason"])
                for w in r["windows"]])
    lines.extend(["", "## 证据与复算", "", f"程序版本 {r['version']}　入库时刻 {r['imported'] or '内置模板'}　"
                  f"入库截止 {r['vintage'] or '未限'}。共 {len(r['evidence'])} 条可见证据，逐日价格、观察依据及修订见原始 JSON。",
                  "", "来源为 " + "、".join(sorted({_text(x["source"]) for x in r["evidence"]})) + "。", "",
                  f"- 日历 {r['calendar']['version']} `{r['calendar']['sha256']}`",
                  f"- 冻结计划 `{r['plan_hash']}`", f"- 数据版本 `{r['revision']}`",
                  f"- 可见证据 SHA-256 `{r['evidence_hash']}`", f"- 计算结果 SHA-256 `{r['fingerprint']}`", ""])
    return "\n".join(lines)
