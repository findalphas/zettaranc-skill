"""用本机固定样本复核多市场历史实验。仅读取，不自动联网或分发行情。"""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1] / "zettaranc-research"
sys.path.insert(0, str(ROOT / "scripts"))
import cohort


# 第一列证券为对照。这里是固定抽样假设，不能作为历年实际成员或持仓证据。
SAMPLES = {
    "CN": ("sh000300", "sh600362", "sh601138", "sz000001", "sz000858", "sz300750"),
    "HK": ("hk02800", "hk00700", "hk01810", "hk09988"),
    "KR": ("005930", "000660", "000270", "005380", "012330", "005490", "051910", "105560", "033780", "032830"),
}
PRESETS = {
    # 起始、首个可研究日下限、留出起点、截止日、完整日数、口径
    "demo": ("2023-01-03", "2023-07-01", "2025-01-01", "2026-10-30", 925, "仓库日线样例，按文件给定价格"),
    "CN": ("2025-01-02", "2025-07-01", "2026-01-01", "2026-10-30", 441, "股票 qfqday，沪深 300 指数 day"),
    "HK": ("2025-01-02", "2025-07-01", "2026-01-01", "2026-12-10", 479, "港股 day，未确认复权及分红"),
    "KR": ("2013-01-02", "2014-01-02", "2016-01-01", "2017-07-07", 1113, "原文件 OHLC，不混用 Adj Close"),
}
FIELDS = ("date", "open", "high", "low", "close", "volume")
KOREA_ZIP = "f2ea07cbeee842bf2d3e399dc2e492d74fb6eaafd59613a00c8e572f02827e40"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def equity(key):
    if key.isdigit():
        return key + ".KS"
    if key.startswith("hk"):
        return f"{int(key[2:]):04d}.HK"
    return key[2:] + "." + key[:2].upper()


def quotes(path, key):
    # 保存的是腾讯行情原始 JSON。必须检查返回代码、字段类型及日期覆盖。
    require(path.stat().st_size <= 4_000_000, "行情文件异常大")
    payload = json.loads(path.read_text("utf-8-sig"))
    field = "day" if key.startswith("hk") or key == "sh000300" else "qfqday"
    require(isinstance(payload, dict) and payload.get("code") == 0, "腾讯行情返回错误")
    for row in payload["data"][key][field]:
        require(isinstance(row, list) and len(row) >= 6, "日线列不足")
        d, o, c, h, low, v = row[:6]
        yield dict(date=d, open=o, close=c, high=h, low=low, volume=v)


def korea(path, keys):
    # 只读白名单成员，不将压缩包展开到磁盘。拒绝不同版本以保护复核口径。
    require(path.stat().st_size == 43695574, "韩国样本包大小不符")
    require(sha256(path.read_bytes()).hexdigest() == KOREA_ZIP, "韩国样本包版本不符")
    with zipfile.ZipFile(path) as archive:
        for key in keys:
            with archive.open("kospi/" + key + ".csv") as source:
                for row in csv.DictReader(io.TextIOWrapper(source, encoding="utf-8-sig")):
                    if row["Date"] < PRESETS["KR"][0]:
                        continue
                    if row["Date"] == "2015-08-14":
                        require(float(row["Volume"]) == 0, "韩国排除日应为全组零成交")
                        continue
                    yield key, {k: row[k.title()] for k in FIELDS}


def sample(region, folder):
    demo = region == "demo"
    keys = SAMPLES["CN"][:3] if demo else SAMPLES[region]
    rows = {key: [] for key in keys}
    first, start, split, end, count, basis = PRESETS[region]
    if demo:
        for key in keys:
            with (ROOT / "data" / "examples" / (key + ".csv")).open(encoding="utf-8-sig") as f:
                rows[key].extend(csv.DictReader(f))
    elif region == "KR":
        for key, bar in korea(folder / "gomjellie.zip", keys):
            rows[key].append(bar)
    else:
        for key in keys:
            rows[key].extend(quotes(folder / (key + ".json"), key))
    calendar = sorted(r["date"] for r in rows[keys[0]])
    require(len(set(calendar)) == count == len(calendar)
            and (calendar[0], calendar[-1]) == (first, end), "对照序列日期或数量不符")
    for key, series in rows.items():
        require(sorted(r["date"] for r in series) == calendar, key + " 与对照不对齐")
    prices = [dict(bar, symbol=equity(key)) for key in keys for bar in rows[key]]
    pool = [dict(id=key, symbol=equity(key), benchmark=equity(keys[0]), since=first,
                 known_on=first, source="固定检验样本，事后选定") for key in keys[1:]]
    return dict(prices=prices, pool=pool, start=start, test_start=split, end=end, basis=basis,
                source={"demo": "仓库样例", "CN": "腾讯行情", "HK": "腾讯行情",
                        "KR": "Kaggle gomjellie v1，三星电子仅为个股对照"}[region])


def evaluate(region, folder=None, expected=None):
    require(region in PRESETS, "未知样本")
    require(region == "demo" or folder is not None, "请提供本机样本目录")
    params = sample(region, folder)
    result = cohort.run(**params)
    digest = result["plan"]["prices_sha256"]
    require(not expected or digest == expected, "价格指纹变化，不能沿用原结果")
    label = "CN" if region == "demo" else region
    m = result["markets"][label]
    require(not m["absent"] and not m["outside_calendar"], "基准或标的缺失")
    for part in ("train", "test"):
        require(m[part]["windows"] and set(m[part]["groups"]) == set("ABCDEFGHI"), "九组对照不全")
    strict = cohort.run(**params, require_flags=True)
    alternate = strict["markets"][label]["test"]["groups"]
    require(not alternate["D"]["trades"], "交易状态缺失，严格组不应有 B1 成交")
    if region == "demo":
        t = m["test"]
        require((t["b1"], t["mature_b1"], t["b1_losses"]) == (13, 13, 4), "请复核内置样本的 B1 变化")
        require(not t["groups"]["I"]["trades"], "内置样本没有估值证据")
    return dict(rows=len(params["prices"]), sample=region, prices_sha256=digest,
                strict_D_trades=alternate["D"]["trades"], result=result)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--demo", action="store_true", help="使用内置沪市样本，默认")
    group.add_argument("--region", choices=list(SAMPLES), help="读取对应固定批次")
    p.add_argument("--folder", type=Path, help="本机存放原始批次的目录")
    p.add_argument("--expect-sha256", help="核对输入行情指纹，变化时停止")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()
    if bool(args.region) != bool(args.folder):
        p.error("--region 与 --folder 须同时提供")
    try:
        report = evaluate(args.region or "demo", args.folder, args.expect_sha256)
    except (ValueError, TypeError, KeyError, OSError, zipfile.BadZipFile) as exc:
        p.error("请检查固定样本批次与字段。 " + str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("本机固定样本，含事后选样及价格修订风险。名单日期均为回放假设。")
        print("行业与财务资料未提供。要求交易状态时，留出段 D 组无可确认成交。")
        print("行情行数", report["rows"], "SHA-256", report["prices_sha256"])
        print(cohort.render(report["result"]))


if __name__ == "__main__":
    main()
