"""选股实验的独立时轴。每个窗口只使用计划中的市场交易日。"""
from datetime import date, timedelta

import simulation_calendar as clock
from universe_sources import require, stamp

# 旧面板的观测日只作为固定样本复算依据。未核实为交易所逐日原始公告。
# 2013–17 美股固定 SPY 日期，沪深及台湾 2024 年预热固定原基准日期。
# 新的个人导入不能使用这些代理年表；资料不足时须另附完整日历。
LEGACY = {
    "US": ("2013-06-03", "2017-11-10",
           "f447b9fd79ca988e76efdae54e97ac075c5b7b338f48c28aa1e9534e78c3e158"),
    "CN": ("2024-01-02", "2026-09-30",
           "70f37c6939bbaaa1b029e3b25ef0a469af78340502394aedf364e0c7fc42bfd2"),
    "TW": ("2024-01-02", "2026-09-30",
           "a1bd669f33f839c8b14322bec1323e81ca683dd1759275ec5efc2e6841e31862"),
}
DAY = timedelta(days=1)


def archive(region, benchmark_dates):
    """锁定历史基准首末日与日期序列，不能用缺日的重取批次缩短原区间。"""
    market = "CN" if region=="SH" else region
    start,end,expected = LEGACY[market]
    calendar = sorted(benchmark_dates)
    require(calendar and calendar[0]==start and calendar[-1]==end and stamp(calendar)==expected,
            "原基准日期缺失或改动，不能改写固定实验的时轴。")
    if market in ("CN","TW"):
        official = dates(market, "2025-01-01", end, {})
        require(official == [d for d in calendar if d >= "2025-01-01"],
                "固定面板与当前交易日历不一致，请单独复核。")
    return calendar


def dates(market, start, end, custom):
    d = date.fromisoformat(start)
    last = date.fromisoformat(end)
    days = []
    while d <= last:
        session = clock.session(market, d, custom)
        require(session is not None, f"{market} 缺 {d.year} 交易日历，需提供完整年度表，含预热年份。")
        if session:
            days.append(str(d))
        d += DAY
    return days


def timeline(region, benchmark, prices, first, last, lookup, calendar, year_csv):
    """新实验以年表定交易日。无任何同期可用报价的整日阻断；单证券缺失沿用缺口处理。"""
    market = "CN" if region=="SH" else region
    source = "交易日历"
    supplied = {}
    require(isinstance(year_csv,str),"年表需为 CSV 文本")
    if calendar is not None:
        require(not year_csv,"固定实验不允许另换日历")
        days = [d for d in archive(region,calendar) if d<=last]
        source = ("固定 SPY 观察日，非交易所年表" if region=="US" else "交易日历与固定基准核对，2024 预热用原基准")
    elif getattr(lookup,"teaching",False):
        require(not year_csv,"教学样本使用独立虚构日历")
        # 和 cohort_data.demo 相同的预置日序，不读取 CSV 日期并集。
        start = date(2024,1,1)
        days = [str(start + DAY*n) for n in range(600) if n%7 < 5][:400]
        days = [d for d in days if d<=last]
        source = "虚构教学日历，节假日与实际市场不同"
    else:
        supplied = clock.custom(market,year_csv)
        require(not set(map(int,supplied)) & set(clock.years()[market]),"自备年表只能补缺，不能覆盖内置年份")
        if supplied:
            source += "及用户补表"
        warm = [d for d,v in prices[benchmark].items() if d<first and not v.get("late")]
        require(warm, "需区间前的基准行情")
        days = dates(market,min(warm),last,supplied)
    require(days and days[0]<first and days[-1]==last, "需区间前预热与完整末日。结束日请选择实际观察日")
    expected = set(days)
    present = set()
    off,late = 0,0
    for rows in prices.values():
        for d,row in rows.items():
            if d>last:
                continue
            if row.get("late"):
                late += 1
            elif d not in expected:
                off += 1
            else:
                present.add(d)
    gap = sorted(expected-present)
    if gap:
        raise ValueError(f"交易日 {gap[0]} 全面板无当日可用记录，共 {len(gap)} 日。请补齐或核实年表，不能顺延。")
    return days,dict(source=source, start=days[0], end=last, sessions=len(days), sha256=stamp(days),
                     custom_sha256=stamp(supplied) if supplied else None,late=late,off_calendar=off)
