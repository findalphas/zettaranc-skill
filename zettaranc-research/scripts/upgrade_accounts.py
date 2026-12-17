"""只读排查旧模拟记录。精度对照仅在内存中进行，输出不带账户名、备注和交易金额。"""
from collections import defaultdict
from datetime import date
from decimal import localcontext
from pathlib import Path

import paper
import paper_engine as engine
import paper_plans
import paper_store as store
import simulation_account as accounts
from journal_store import check_id, _inspect
from quotes import digest


VOLUME_FIX = (2, 16, 3)
FIX = (2, 16, 5)
ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError,
          ArithmeticError, RecursionError)


def _version(text):
    value = tuple(map(int, text.split(".")))
    store.check(len(value) == 3, "版本格式异常")
    return value


def _finding(area, ref, reason, row=None):
    # 只允许规范化后的证券代码、日期和内部摘要。任何自由文本都不能出现在返回值。
    symbol = day = ""
    if row:
        symbol = accounts.clock.symbol(row["market"], row["symbol"])
        day = date.fromisoformat(row["date"]).isoformat()
    return dict(area=area, ref=ref[:12], symbol=symbol, day=day, reason=reason)


def _standard(plans, prices, cfg, until):
    # 固定市场、登记入口、时点、同组候选和成本，重放至双方都有可用数据的最后一天。
    before, old = engine.simulate(plans, prices, cfg, until)
    after, new = engine.simulate([dict(p, rule_version="2.16.5") for p in plans], prices, cfg, until)
    aliases = {p["sector"] for p in plans if engine.sector_key(p["sector"])=="未分类"}
    through = min(before["as_of"], after["as_of"])
    ordered = sorted(plans, key=lambda p: (p["date"], p["symbol"]))
    for p, left, right in zip(ordered, old, new, strict=True):
        if p["date"] > through:
            break
        if p["passed"] and engine.has_signal(p["signal"], legacy=True) and not engine.has_signal(p["signal"],record=p):
            yield _finding("模拟账本", digest(p), "旧判断的买点名称无法确认为有效信号，请对照原件及后续模拟结果。", p)
            continue
        if right.get("close_halted") and left["planned"]:
            reason = "判断日收盘停牌，原计划曾允许新增。新版仅保留观察，请核对关联订单及后续预算。"
        elif left["planned"] != right["planned"]:
            reason = "收盘计划的整手数与新信号及精度重放不同，含同组较早成交变化的影响。请复核风险与现金余量。"
        elif p["days"] and p["days"][0] <= through and left.get("filled", 0) != right.get("filled", 0):
            reason = "次开模拟成交与新精度重放不同。请核对开盘价格、费用和同组预算。"
        else:
            continue
        if len(aliases)>1:
            reason += "请同时复核未分类行业合并后的上限。"
        if _version(p["rule_version"]) < (2, 16, 1):
            reason = "新旧模拟手数不同。旧版受阻持仓的风险规则也有变化，请同时复核整手取整和持仓占用。"
        yield _finding("模拟账本", digest(p), reason, p)


def _individual(plan, prices, cfg, until):
    saved = plan["allowance"]
    # 个人额度的原始输入已存于判断中，不读取今天的账户设置。
    from research_lens import holding_cap
    pos = saved.copy()
    values = (pos.get("nav"), pos.get("cap_pct"), pos.get("overlap"), plan["close"],
              pos.get("used_risk"), pos.get("risk_pct"), plan["stop"])
    if pos.get("cap") is not None and None not in values:
        pos["cap"] = holding_cap(*values)
    inputs = dict(position=pos, assumptions=saved)
    reviewed = dict(plan, rule_version="2.16.5", close_halted=engine.halted_on_decision(plan,prices))
    fresh = paper_plans.allowance(reviewed, inputs, cfg)
    if saved["planned"] != fresh["planned"]:
        return "个人计划的可新增整手数与新规则重算不同。请核对信号、持仓占用、交易费用及剩余额度。"
    if saved["planned"]:
        old = paper_plans.track(plan, prices, cfg, until)
        new = paper_plans.track(dict(reviewed, allowance=fresh), prices, cfg, until)
        if old["filled"] != new["filled"]:
            return "个人计划的次开模拟成交与新版重放不同。请复核原限额、受阻风险和开盘费用。"
    return ""


def _paper(chain, affected):
    findings = []
    cfg = chain[0]["payload"]["config"]
    plans, prices = paper._state(chain)
    # 旧账通常只存交易状态和价格，既不能证明零成交，也不能从状态反推原始成交量。
    for entry in chain:
        data = entry["payload"]
        if _version(data["version"]) < VOLUME_FIX and any(
                b.get("flag") != "halt" and "v" not in b and "volume" not in b
                for seq in data["bars"].values() for b in seq):
            findings.append(_finding("模拟账本", entry["sha256"],
                "旧行情未封存原始成交量，无法判定有无零量或字段冲突。请外查当时的行情文件。此提示不代表发生了错误成交。"))
            break

    groups = defaultdict(list)
    for p in plans.values():
        version = _version(p["rule_version"])
        if version < FIX:
            groups[(version, p["market"], p["mode"], p["channel"])].append(p)
            if not p["basis"] and any(not b.get("basis") for s in (p["symbol"],p["benchmark"])
                                      for b in prices.get(s,{}).values()):
                findings.append(_finding("模拟账本", digest(p),
                    "原判断未注明复权口径，旧日线未封存完整口径，无法追溯是否一致。请外查原始行情。", p))
    for group in groups.values():
        symbols = {s for p in group for s in (p["symbol"], p["benchmark"]) if s}
        until = max([p["date"] for p in group] + [max(prices[s]) for s in symbols if prices.get(s)])
        findings.extend(_standard(group, prices, cfg, until))
        for p in group:
            if p.get("allowance"):
                reason = _individual(p, prices, cfg, until)
                if reason:
                    ref = digest(p)
                    findings.append(_finding("个人模拟计划", ref, reason, p))
                    affected.add(ref)
    return findings


def _prior_close(chain, book, head):
    """比对旧协议的停牌退出和未计入旁观的同日补价，兼容分批恢复。"""
    halted, reported = set(), set()
    for event in chain:
        data = event["payload"]
        for batch in (*data.get("parts",()), data):
            if batch.get("schema",data["schema"]) in (accounts.sim.VERIFIED_SCHEMA, accounts.sim.SCHEMA):
                continue
            for r in batch["rows"]:
                if r["kind"] != "bar":
                    continue
                key = (accounts.clock.symbol(book.m,r["symbol"]), r["date"])
                reported.add(key)
                bar = accounts.sim.parse_bar(r)
                if bar.get("close_flag",bar["flag"]) == "halt":
                    halted.add(key)
    for sale in book.orders:
        if (sale["side"]=="sell" and sale.get("ids") and sale["reason"]=="收盘触线"
                and (sale["symbol"],sale["date"]) in halted):
            yield _finding("连续模拟账户",head,"旧版在停牌时按标记价确认触线，请核对退出和后续预算。",
                           dict(sale,market=book.m))
    for obs in book.missed:
        key = obs["symbol"],obs["date"]
        if (obs["flag"]=="未知" and obs["change"] is None and key in reported) or (
                obs["change"] is not None and key in halted):
            yield _finding("连续模拟账户",head,"旧版旁观遇到同日补价或收盘停牌，请核对次日开收盘变化。",
                           dict(obs,market=book.m))


def _continuous(chain, affected):
    # 按原批次重放并核对 effect，包括导入备份的 parts。只检查真正生成的买单。
    with localcontext() as context:
        context.prec = 48
        book = accounts.evaluate(chain, store.now())
    results = []
    head = chain[-1]["sha256"]
    # 自动捕获过旧行情且没有保存成交量的账户，仅提示一次。手工日线本来就允许不填量。
    for entry in chain:
        data = entry["payload"]
        if data.get("source") == "收盘任务" and _version(data["version"]) < VOLUME_FIX and any(
                r["kind"] == "bar" and r.get("flag") != "halt" and "volume" not in r
                for r in data["rows"]):
            results.append(_finding("连续模拟账户", head,
                "旧收盘任务未完整封存成交量。请外查当时的行情文件，无法据此认定零量成交。"))
            break
    results.extend(_prior_close(chain,book,head))
    for symbol, day in sorted(book.prior_close_halts):
        if day not in book.stale:
            results.append(_finding("连续模拟账户",head,"旧分段统计漏记持仓收盘停牌日，请核对相邻窗口覆盖。",
                                    dict(symbol=symbol,date=day,market=book.m)))
    aliases = set()
    for event in chain:
        payload = event["payload"]
        for batch in (*payload.get("parts",()),payload):
            if batch.get("schema",payload["schema"]) == accounts.sim.SCHEMA:
                continue
            for row in batch["rows"]:
                if row["kind"] in ("seed","buy"):
                    sector = row.get("sector","未分类").strip()
                    if engine.sector_key(sector) == "未分类":
                        aliases.add(sector)
    if len(aliases)>1:
        results.append(_finding("连续模拟账户",head,
            "旧批次存在多种未分类行业名称，请复核同行业限额、计划及开盘成交。原成交未改写。"))
    for order in book.orders:
        link = order.get("link")
        if order["side"] != "buy" or not link:
            continue
        if "signal" not in link:
            reason = "旧关联买入未封存信号，需回查原判断确认买点。"
        elif not engine.has_signal(link["signal"],record=link):
            if order["filled"]:
                reason = "无有效买点的关联买单已模拟成交，请复核原判断及后续账本。"
            elif book.pending.get(order["symbol"]) is order:
                reason = "无有效买点的关联买单仍待执行，请在推进账户前核对。新版撮合将阻止该笔新增。"
            else:
                reason = "无有效买点曾生成关联买单，未见成交。请核对原判断。"
        else:
            continue
        results.append(_finding("连续模拟账户", head, reason, dict(order, market=book.m)))
    for row in [*book.orders, *book.actions]:
        link = row.get("link") or {}
        if link.get("limits") and link.get("id") in affected:
            results.append(_finding("连续模拟账户", head,
                "关联的个人模拟计划存在整手差异。账户沿用原凭证，请与原判断一起复核。",
                dict(row, market=book.m)))
    return results


def scan(root, *, paper_chain=None):
    """只读个人账本。损坏或不可访问的账本单独提示，不能把无法核验当成没有问题。"""
    results, affected = [], set()
    local = Path(root) / "local"
    try:
        chain = store.read(store.ledger(local / "paper")) if paper_chain is None else paper_chain
        if chain:
            results.extend(_paper(chain, affected))
    except ERRORS:
        results.append(_finding("待核原件", "", "模拟账本读取、指纹或重放检查未通过，请对照可信备份。"))
    try:
        base = store.ledger(local / "sim215").parent
        folders = sorted(base.iterdir()) if _inspect(base, True) else []
    except ERRORS:
        results.append(_finding("待核原件", "", "账户目录无法安全读取，请核对目录和备份。"))
        return results
    for folder in folders:
        try:
            check_id(folder.name)
        except ValueError:
            continue
        try:
            chain = store.read(accounts.path(root, folder.name))
            if chain:
                results.extend(_continuous(chain, affected))
        except ERRORS:
            results.append(_finding("待核原件", digest(["account", folder.name]),
                "该账户读取、指纹或重放检查未通过，请对照可信备份。"))
    return results
