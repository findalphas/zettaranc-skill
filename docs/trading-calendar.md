# 如何核对交易日和补充年度休市表

在运行复盘前，先看目标市场是否有当年休市表。程序读取[项目内置表](../zettaranc-research/data/trading-calendar.json)，不联网下载或推算下一年的节假日。交易日用交易所当地日期，定时计划用北京时间。

## 当前覆盖

内置表版本 `2026.12.16`。各市场覆盖的年份独立，新增年份以对应交易所通知为准。

| 市场 | 年份 | 核对来源 |
|---|---|---|
| CN 沪深 | 2025、2026 | [上交所 2025](https://www.sse.com.cn/disclosure/announcement/general/c/c_20241223_10767108.shtml)、[深交所 2025](https://www.szse.cn/disclosure/notice/general/t20241223_611283.html)、[上交所 2026](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml)、[深交所 2026](https://www.szse.cn/disclosure/notice/general/t20251222_618087.html) |
| HK 港股 | 2025 至 2027 | 港交所证券市场通告 [2025](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2024/ce_SEHK_CT_063_2024.pdf)、[2026](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/cc_SEHK_CT_075_2025.pdf)、[2027](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2026/cc_SEHK_CT_077_2026.pdf) |
| US 美股 | 2025 至 2028 | [NYSE 年度通告](https://ir.theice.com/press/news-details/2024/NYSE-Group-Announces-2025-2026-and-2027-Holiday-and-Early-Closings-Calendar/default.aspx)、[NYSE 交易日历](https://www.nyse.com/trade/hours-calendars)、[2025 年 1 月 9 日临时休市](https://ir.theice.com/press/news-details/2024/The-New-York-Stock-Exchange-Will-Close-Markets-on-January-9-to-Honor-the-Passing-of-Former-President-Jimmy-Carter-on-National-Day-of-Mourning/default.aspx) |
| KR 韩国 | 2026 | [KRX 常规规则](https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T1.jsp)、[全年及特殊时段依据](market-sources.md) |

截至本版，沪深 2027 年年度安排尚未核实，暂不内置。覆盖表示已录入年度安排及表中列明的临时变动。临时停市需及时补表。表格适用于本地股票和 ETF 的常规日线，未覆盖互联互通的独立安排、个股停复牌、期货、盘前盘后和夜盘。

## 怎么查

在项目根目录打开 PowerShell，第一行看覆盖范围，第二行查某一天。

```powershell
python -B -X utf8 zettaranc-research/scripts/trading_calendar.py
python -B -X utf8 zettaranc-research/scripts/trading_calendar.py --market HK --day 2027-02-05
```

`regular` 为正常市，`short` 为半日市，`closed` 为节假日，`exceptional` 为临时休市，`weekend` 为周末，`unverified` 表示未核定的日期。示例会返回 `short`。韩国另有 `late_open`（开盘延后一小时）和 `late_close`（开盘、收盘均延后一小时）。

| 市场 | 常规日线最早可用 | 半日市最早可用 |
|---|---|---|
| CN | 北京时间 15:30 | 未设置 |
| HK | 北京时间 16:40 | 北京时间 12:40 |
| US | 纽约时间 16:30 | 纽约时间 13:30 |
| KR | 北京时间 15:00，2026 年 11 月 19 日为 16:00 | 未设置 |

以上是程序的保护性门槛，均预留 30 分钟，香港还预留收市竞价时间。美股按纽约夏令时和冬令时换算，常规日线通常对应北京时间次日 04:30 和 05:30。即使时间已到，报价源也可能仍缺行，需检查报告中的数据质量提示。

- 对有表的年份，行情和扫描逐日检查开市日。若标的和基准在最近 21 根中同时漏掉某个交易日，即使跨年也会暂停判断。缺失的交易日不补值，已知缺日的周不合成完整周线。
- 韩国缺表时无法判断该年开休市。涉及缺表年的韩国日线会被拒绝，跨年回溯也在边界停止。沪深、香港、美国缺表时，普通行情和日报按工作日估计并列出缺失年份，无法可靠发现所有共同缺日。严格模式遇到未核定的截止日会拒绝执行。定时任务需要未核定的交易日时返回 `calendar_unknown`，不会自动运行。
- 在行情导出的 `audit.json` 中查看 `calendar`，可见版本、覆盖年份和有效表的 SHA-256。日历改变后请用新目录重做导出，保留原快照、原日历及报告。严格日报会拒绝已记录的日历版本与当前不符的导出。

## 如何补表或录入临时休市

1. 复制[内置 JSON 文件](../zettaranc-research/data/trading-calendar.json)到本地 `local/calendar.json`。在 `markets` 下只留要补充或替换的市场、年份，保留顶层 `schema` 为数字 1，将 `version` 改为独立版本，如 `2027.01.01-r1`。版本号最多 40 字符，以数字开头，仅使用英文字母、数字、点、下划线和连字符。
2. 参照交易所当年完整通告，填写 `closed` 全年休市、`short` 半日市、`exceptional` 临时休市，用 `YYYY-MM-DD` 格式的日期数组。只填周一到周五的日期，不得跨年或重复，不适用的数组保留 `[]`。在 `sources` 填对应的公开 HTTPS 公告链接。程序校验结构和日期，**公告真伪及全年完整性需人工核定**。
3. 每个市场的每一年都会整年替换。例如补临时休市时也要保留该年原有休市和半日市。若半日市改为全天临时休市，先从 `short` 移除该日再加入 `exceptional`。补韩国表另需完整的 `late_open` 和 `late_close` 日期数组，每日仅能对应一个状态。韩国暂不支持半日市或其他时段变动，遇到无法表达的通告请暂停该年度的研究。
4. 在项目根目录的 PowerShell 窗口执行以下命令，先检查有效年份和指纹，再在同一窗口执行复盘。补表仅影响继承该环境变量的进程。文件损坏或路径无效时会报错，请先修复。修改文件后重新启动命令。

```powershell
$env:ZETTARANC_CALENDAR = (Resolve-Path -LiteralPath .\local\calendar.json).Path
python -B -X utf8 zettaranc-research/scripts/trading_calendar.py
```

移除当前窗口的补表设置后，下一次启动命令恢复内置数据。

```powershell
Remove-Item Env:ZETTARANC_CALENDAR
```

有效版本由内置版本和补表版本组成。指纹依据合并后的完整 JSON 计算，按键名排序，使用紧凑 UTF-8 编码，不含本地路径。请同时保留补表和当时的内置文件，指纹本身不能复原年度数据。维护内置表时同步更新版本、来源、覆盖测试和本页。
