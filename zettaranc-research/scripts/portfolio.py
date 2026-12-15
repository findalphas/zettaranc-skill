"""只读复盘底仓和动态仓。无网络、无下单入口。"""
import argparse
from decimal import Decimal, localcontext
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from casebook import VERSION, check, encoded, iso, sha
from ledger import fields, limits, reconcile, replay
from portfolio_risk import context, mark, summarize
from portfolio_report import render

SKILL = Path(__file__).resolve().parents[1]
DEMO = SKILL / "data" / "portfolio"


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "JSON 字段重复")
    return obj


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def serialize(obj):
    return json.dumps(obj, default=lambda x: format(x, "f") if isinstance(x, Decimal) else str(x),
                      sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2).encode() + b"\n"


def guarded(path):
    """仓库内的私人流水和运行输出只放在已忽略的目录。"""
    if path is None:
        return
    root = SKILL.parent
    dest = path.resolve()
    if (root / ".git").exists() and (dest == root or root in dest.parents):
        check(any(root / name in dest.parents for name in ("local", "private", "reports")),
              "请将本地流水和输出放在仓库 local/ 下")
    check(dest != SKILL and SKILL not in dest.parents, "请勿写入技能目录")


def fingerprint(events, end):
    return sha(encoded([e for e in events if iso(e["date"]) <= end]))


def evaluate(data, end, manifest=None, statement=None, prior=None, demo=False, *, contexts=None):
    fields(data, "events", "limits")
    check(iso(end) == end, "截止日格式错误")
    caps = limits(data.get("limits", {}))
    with localcontext() as ctx:
        ctx.prec = 48
        lots, cash, funding, journal = replay(data["events"], end)
        audit = reconcile(statement, end, cash, lots)
        scope = "synthetic" if demo else "private"
        if prior is not None:
            check(prior["scope"] == scope and prior["as_of"] <= end, "前次报告范围或日期不符")
            check(prior["events_sha256"] == fingerprint(data["events"], prior["as_of"]),
                  "历史流水已改变，请核对批次、预案和原始成交")
        check(contexts is None or manifest is None, "持仓行情只允许一个来源")
        quotes = {k: v.copy() for k, v in (contexts or {}).items()}
        if manifest:
            entries = read(manifest)
            check(isinstance(entries, list), "行情清单须为数组")
            for entry in entries:
                info = context(entry, manifest.parent, end)
                check(info["symbol"] not in quotes, "同代码行情重复，须分开上市周期")
                quotes[info["symbol"]] = info
        rows = [mark(r, quotes.get(r["symbol"]), end) for r in lots.values()]
        summary = summarize(rows, cash, funding, caps)
        if prior is not None:
            check(set(prior["quotes"]) <= set(quotes), "缺少前次报告中的行情")
        for info in quotes.values():
            closes = info.pop("closes")
            info.pop("calendar")
            info["close_sha256"] = sha(serialize(closes))
            if prior and info["symbol"] in prior["quotes"]:
                before = {d: v for d, v in closes.items() if d <= prior["as_of"]}
                check(sha(serialize(before)) == prior["quotes"][info["symbol"]]["close_sha256"],
                      "前期收盘价已修订或区间改变，请独立复核")
        return dict(version=VERSION, scope=scope, as_of=end, events_sha256=fingerprint(data["events"], end),
                    prior_as_of=prior["as_of"] if prior else None, lots=rows, journal=journal,
                    currencies=summary, quotes=quotes, reconciliation=audit)


def execute(args):
    demo = args.task == "demo"
    guarded(args.out)
    if demo:
        result = evaluate(read(DEMO / "ledger.json"), "2026-06-12", DEMO / "manifest.json",
                          read(DEMO / "statement.json"), demo=True)
    else:
        sample = args.ledger.resolve() == DEMO / "ledger.json"
        if not sample:
            guarded(args.ledger)
        if args.statement and args.statement.resolve() != DEMO / "statement.json":
            guarded(args.statement)
        guarded(args.prior)
        result = evaluate(read(args.ledger), args.as_of, args.manifest,
                          read(args.statement) if args.statement else None,
                          read(args.prior) if args.prior else None, demo=sample)
    text = render(result)
    raw = serialize(result)
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "portfolio.json").write_bytes(raw)
    (args.out / "portfolio.md").write_bytes(text.encode("utf8"))
    return result["reconciliation"]["status"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
    commands = cli.add_subparsers(dest="task", required=True)
    for name in ("demo", "review"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--out", type=Path, required=True, help="新的本地结果目录")
        if name == "review":
            cmd.add_argument("ledger", type=Path)
            cmd.add_argument("--as-of", required=True)
            cmd.add_argument("--manifest", type=Path, help="案例库行情清单")
            cmd.add_argument("--statement", type=Path, help="同日的现金与持仓对账单")
            cmd.add_argument("--prior", type=Path, help="上次的 portfolio.json")
    try:
        status = execute(cli.parse_args())
    except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError, ArithmeticError) as exc:
        cli.error(str(exc))
    print({"matched": "对账一致", "unchecked": "未提供对账单", "mismatch": "对账有差异，暂停判断"}[status])
    return 1 if status == "mismatch" else 0


if __name__ == "__main__":
    sys.exit(main())
