"""离线核验交易所年度休市表，输出版本、有效内容指纹及各市场覆盖年份。"""
import argparse
from datetime import date
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

DEFAULT = Path(__file__).resolve().parents[1] / "data" / "trading-calendar.json"
ENV = "ZETTARANC_CALENDAR"
MARKETS = ("CN", "HK", "US", "KR")
KINDS = ("closed", "short", "exceptional")


class MissingCalendar(ValueError):
    """需逐年核定的市场没有可用年表。"""


def _kinds(region):
    # 韩国开年首日只推迟开盘，考试日开盘和收盘均延后一小时。
    return KINDS + ("late_open", "late_close") if region == "KR" else KINDS


def _require(ok, message):
    if not ok:
        raise ValueError("交易日历" + message)


def _unique(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs), "包含重复字段")
    return data


def _read(path):
    try:
        data = json.loads(path.read_text("utf-8-sig"), object_pairs_hook=_unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("交易日历文件无法读取或 JSON 格式错误") from exc
    _require(isinstance(data, dict) and set(data) == {"schema", "version", "markets"}
             and type(data["schema"]) is int and data["schema"] == 1, "文件结构无效")
    version, markets = data["version"], data["markets"]
    _require(isinstance(version, str) and re.fullmatch(r"[0-9][0-9A-Za-z_.-]{0,39}", version), "版本无效")
    _require(isinstance(markets, dict) and markets and set(markets) <= set(MARKETS), "市场无效")
    for region, years in markets.items():
        _require(isinstance(years, dict) and years, "缺少年度表")
        for year, table in years.items():
            _require(re.fullmatch("[0-9]{4}", year) and 2007 <= int(year) <= 2100, "年度无效")
            _require(isinstance(table, dict) and set(table) == set(_kinds(region)) | {"sources"}, "年度字段不齐")
            sources = table["sources"]
            _require(isinstance(sources, list) and sources, "缺少核定来源")
            for url in sources:
                _require(isinstance(url, str) and url.startswith("https://")
                         and urlsplit(url).hostname and "@" not in urlsplit(url).netloc, "来源须为公开 HTTPS 地址")
            seen = set()
            for kind in _kinds(region):
                _require(isinstance(table[kind], list), "日期须为列表")
                for raw in table[kind]:
                    try:
                        day = date.fromisoformat(raw)
                    except (ValueError, TypeError) as exc:
                        raise ValueError("交易日历日期格式错误") from exc
                    _require(raw == str(day) and day.year == int(year) and day.weekday() < 5, "日期跨年或非工作日")
                    _require(day not in seen, "日期重复或状态冲突")
                    seen.add(day)
            _require(table["closed"], "须提供完整年度休市日")
            _require(region not in ("CN", "KR") or not table["short"], "暂不支持沪深或韩国半日市")
    return data


@lru_cache(maxsize=4)
def _load(override):
    # 同一进程内按路径固定一份版本，禁止长任务中途切换年度数据。
    data = _read(DEFAULT)
    markets = data["markets"]
    _require(set(markets) == set(MARKETS), "内置市场不全")
    if override:
        path = Path(override)
        _require(path.is_absolute(), "补表请指定绝对路径")
        extra = _read(path)
        _require(extra["version"] != data["version"], "补表请使用独立版本号")
        for region, years in extra["markets"].items():
            markets[region].update(years)
        data["version"] += "+" + extra["version"]
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    years = {region: tuple(sorted(map(int, tables))) for region, tables in markets.items()}
    dates = {(region, date.fromisoformat(day)): kind for region, tables in markets.items()
             for table in tables.values() for kind in _kinds(region) for day in table[kind]}
    return data["version"], sha256(raw).hexdigest(), years, dates


def _current():
    return _load(os.environ.get(ENV, ""))


def identity():
    version, digest, years, _ = _current()
    return dict(version=version, sha256=digest, years={r: list(y) for r, y in years.items()})


def covered(region, year):
    return year in _current()[2][region]


def session(region, day):
    """韩国缺表日期一律待核，其他市场保留旧版工作日近似处理。"""
    _, _, years, dates = _current()
    if region == "KR" and day.year not in years[region]:
        return "unverified"
    if day.weekday() >= 5:
        return "weekend"
    if day.year not in years[region]:
        return "unverified"
    return dates.get((region, day), "regular")


def warning(region, start, end):
    missing = [str(y) for y in range(start.year, end.year + 1) if not covered(region, y)]
    if not missing:
        return ""
    if region == "KR":
        return f"KR 缺少 {'、'.join(missing)} 年休市表，暂停使用该年度日线，请先核实并补表"
    return f"{region} 缺少 {'、'.join(missing)} 年休市表，仅按工作日估计，须核对休市与半日市或补充交易日历"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--market", choices=MARKETS)
    p.add_argument("--day", type=date.fromisoformat, help="交易所当地日期 YYYY-MM-DD")
    args = p.parse_args()
    if bool(args.market) != bool(args.day):
        p.error("--market 与 --day 须同时提供")
    try:
        result = identity()
        if args.day:
            result.update(market=args.market, day=str(args.day), status=session(args.market, args.day),
                          warning=warning(args.market, args.day, args.day))
    except ValueError as exc:
        p.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
