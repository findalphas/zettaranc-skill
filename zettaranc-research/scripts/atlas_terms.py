"""名词索引。T 编号按 aliases.json 初始顺序保留，新增词组只在末尾追加。

每个条目可有多种含义。代码、同音字和人工关联只供反查，不能据此识别持仓。
"""
from collections import defaultdict
from copy import deepcopy
from functools import lru_cache
import re

from lookup import data, entries, load, norm


# 只保留资料能够定位到的层级。裸 S、K、W 无法精确到一篇文章。
EXTERNAL = {
    "S": "https://github.com/lululu811/zettaranc-skill/tree/9d2b36a0acb063150c89ad14b1ed891cc8f6ce80",
    "K": "https://github.com/lululu811/zettaranc-knowledge/tree/4512a341cdfff41d475172618c60b5d5a0181fc4",
    "W": "https://zknowledge.site/materials/",
}

# 当前词表释义中明确列出的美股代码。KDJ、AI 等缩写不能自动入列。
_CODES = re.compile(r"(?<![A-Za-z0-9])(?:[0-9]{5,6}|AAPL|BABA|BILI|JD|LI|NVDA|ORCL|PDD)(?![A-Za-z0-9])")
_LEVELS = "明强歧疑外"

# 同组编号之间建立可逆的辨析入口。关联不产生新的同义词或代码映射。
_COMPARE = (
    (1, 2, 3), (4, 5, 6), (5, 234), (8, 253), (9, 10), (9, 11), (9, 55),
    (12, 13, 14, 22), (12, 186), (22, 148, 166), (24, 25, 167),
    (27, 235), (28, 233), (32, 33, 34, 35), (40, 242), (45, 68),
    (46, 47, 48), (50, 266), (51, 236), (59, 60, 61), (67, 165),
    (88, 89), (93, 256), (98, 100, 280), (99, 100), (103, 104, 105),
    (109, 110, 111, 191), (138, 142, 143), (138, 139, 140), (139, 179),
    (141, 148), (144, 145, 147), (150, 151, 152, 153, 154),
    (171, 172, 173), (187, 188, 4), (200, 228), (258, 259),
    (280, 281),
)

_WARNINGS = {
    9: "先分市场。港股段可核对企鹅，A 股段同时保留茅台与招商银行。只见“队长”无法唯一指认。",
    12: "看清“老”“新”和出场日期。“新前锋”在附表另有指向。",
    22: "“造车”与“前锋”可以核对比亚迪。“叫车”“止盈”和“图形”分别另查。",
    35: "提到果链只说明供应链主题，无法确定买入苹果或其中哪家供应商。",
    40: "电商或人物语境查京东与刘强东，非银金融语境另查冬子和东财。",
    45: "“发的”“去看”偏向微博。“填坑”需回查医药图例，小薇仅是外部候选。",
    67: "“娜娜图”描述量价形态，不能凭图名确定发生在华纳药厂。",
    68: "小薇来自外部词表，不能据此把“小微发的”替换成证券名称。",
    98: "“百岁山在卖”描述一类资金行为。不能据此推定某只饮料股或具体机构的成交。",
    99: "先分指数表现和政策动作，再核实发言对象，避免把比喻直接套到机构。",
    144: "有 J 值急降与红白指标两种说法。缺少图窗时保留分歧，不能换算成下影线跌幅。",
    148: "和白线、S1 并列时查退出信号，出行场景核对叫车平台。车企昵称另查迪迪。",
    166: "先看放量与黄线的相对位置。图名不能说明标的就是比亚迪。",
    198: "结合行业和缩写辨别水电与券商。两组代码不能互换。",
    227: "江铜常指江西铜业。“某铜”缺少身份依据，不能直接指认 600362，也可能涉及铜价或基金。",
    228: "中油和中石化分别指向两家公司。需逐项核实主体和代码。",
    242: "非银金融语境再查东财，遇到电商、物流或创始人话题时回看另一组东子。",
}
_DEFAULTS = {
    "歧": "存在不同解读，请结合原段的日期、行业和动词核实。",
    "疑": "指向待核，保留原称呼，不能据此确认证券身份。",
    "外": "依赖外部整理，须回查出处和原话。",
}


@lru_cache(None)
def _anchors(day):
    path = data/"terms.md" if day == "词" else data/"notes"/(day+".md")
    return frozenset(anchor for anchor, _ in entries(path)) if path.is_file() else frozenset()


def _split_refs(refs, sources):
    direct, external = [], []
    for raw in refs:
        if raw in EXTERNAL:
            external.append(raw)
            continue
        # references/sources.md 中 W7 表示 7 月 30 日的整理，不能补成 W007。
        ref = "W291" if raw == "W7" else raw
        if ref in sources:
            direct.append(ref)
            continue
        term = re.fullmatch(r"词([1-9][0-9]*)", ref)
        note = re.fullmatch(r"([0-9]{8}):([LW]?)([1-9][0-9]*)", ref)
        if term and "L"+term[1] in _anchors("词"):
            direct.append(ref)
            continue
        if note:
            anchor = (note[2] or "L") + note[3]
            if anchor in _anchors(note[1]):
                direct.append(note[1]+":"+anchor)
                continue
        raise ValueError("词条出处未收录或段号已失效 " + raw)
    return direct, external


@lru_cache(None)
def _catalog():
    sources = {s["key"] for s in load("sources.json")}
    groups = defaultdict(set)
    related = defaultdict(set)
    rows = []
    for i, raw in enumerate(load("aliases.json"), 1):
        refs, external = _split_refs(raw["refs"], sources)
        codes = list(dict.fromkeys(_CODES.findall(raw["meaning"])))
        warning = _WARNINGS.get(i, _DEFAULTS.get(raw["level"], ""))
        if not warning and "候选" in raw["meaning"]:
            warning = "释义仍为候选，先核对原始名称和代码。"
        row = dict(raw, id=f"T{i:03d}", refs=refs, external=external, codes=codes, warning=warning)
        rows.append(row)
        for word in row["names"] + codes:
            groups[norm(word)].add(i)
    for group in (*_COMPARE, *groups.values()):
        for i in group:
            related[i].update(group)
    for i, row in enumerate(rows, 1):
        row["related"] = [f"T{j:03d}" for j in sorted(related[i] - {i})]
    return rows


def cards():
    """返回完整词表副本。不能把全期资料当作某日已公开的证据。"""
    return deepcopy(_catalog())


def security_key(key):
    """只按公开例码反查。显式市场前后缀不允许跨市场猜测。"""
    for market, length, pattern in (
        ("hk", 5, r"[0-9]{1,5}"),
        ("sh", 6, r"6[0-9]{5}"),
        ("sz", 6, r"[03][0-9]{5}"),
        ("us", 0, r"[a-z]+"),
    ):
        code = re.fullmatch(fr"{market}[.:]?({pattern})|({pattern})[.:]{market}", key)
        if code:
            return (code[1] or code[2]).zfill(length)
    if re.fullmatch(r"[0-9]{1,5}", key):
        return key.zfill(5)
    return key


@lru_cache(None)
def _index():
    return tuple((r["id"], tuple(map(norm, r["names"])), tuple(map(norm, r["codes"])),
                  norm(_CODES.sub(" ", r["meaning"])).strip("/"), norm(r["note"]),
                  _LEVELS.index(r["level"]))
                 for r in _catalog())


def search(query):
    """按编号、叫法、示例代码、释义与辨析排序。同名或同代码结果全部保留。"""
    key = norm(query)
    if not key:
        return []
    ticker = security_key(key)
    matches = []
    for ident, names, codes, meaning, note, level in _index():
        if key == ident.lower():
            return [ident]
        if key in names:
            rank = 0
        elif ticker in codes:
            rank = 1
        elif key == meaning:
            rank = 2
        elif any(key in name for name in names):
            rank = 3
        elif key in meaning:
            rank = 4
        elif key in note:
            rank = 5
        else:
            continue
        matches.append((rank, level, ident))
    # “滴滴”也出现在“迪迪”的排除说明中。仅在其他字段无命中时查辨析文字。
    if key.isdecimal() and any(rank <= 1 for rank, _, _ in matches):
        return [ident for rank, _, ident in sorted(matches) if rank <= 1]
    fallback = all(rank == 5 for rank, _, _ in matches)
    return [ident for rank, _, ident in sorted(matches) if fallback or rank < 5]
