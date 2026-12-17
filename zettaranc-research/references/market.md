# 多市场收盘复盘

用 --out 为导出 CSV 登记 SHA-256 指纹，可直接用作[跨证券案例库](casebook.md)的输入。查询时加 --casebook 路径可复核不同证券的独立历史窗口。--fetch-only 只采集数据，不触发近邻检索。

可加 --compare、--profile 或 --replay N。与 --out 合用时，逐日结果另存 replay.json。--features 和 --turnover 为同一参数，支持双线、换手及筹码列。历史行按其交易所当天日末和请求截点双重过滤，示例见[逐日规则](comparison.md)。

先核市场、交易所日期和代码。以下命令在技能目录运行，需要 Python 3.14+ 标准库。在线仅将证券代码和日期区间发给行情提供方。持仓、成本、换手文件都留在本机。公开接口可能延迟、限流或改版。

## 用法

~~~powershell
python -B -X utf8 scripts/market.py DRAM.US --sector SOXX.US --as-of 2026-12-14 --out ../local/dram-example
python -B -X utf8 scripts/market.py DRAM.US --sector SOXX.US --as-of 2026-12-14 --offline --format json
python -B -X utf8 scripts/market.py 300750.SZ --basis qfq --as-of 2026-12-14
python -B -X utf8 scripts/market.py 0700.HK --as-of 2026-12-14 --fetch-only
~~~

--out 要求新目录，内有 stock.csv、market.csv、可选 sector.csv、标的 weekly.csv、audit.json 和 report.md。省略 --out 时输出到终端，仍会保存行情快照。--format json 返回 audit 和 research，后者为 null 时先查 blocked 和 --fetch-only。用 --benchmark 指定同市场宽基，--sector 给行业参照。DRAM.US 要按基金全称核对，SOXX.US 只供半导体行业比较。基金价格不能说明成分股权重或单一厂商业绩。

|市场|代码示例|币种和当地时区|默认宽基 ETF|默认宽基本身被查询时|
|---|---|---|---|---|
|沪深|601138.SH、300750.SZ|CNY · Asia/Shanghai|510300.SH|510500.SH|
|香港|00700.HK 归为 0700.HK|HKD · Asia/Hong_Kong|2800.HK|2828.HK|
|美国|DRAM.US、AAPL.US|USD · America/New_York|SPY.US|VTI.US|

仅支持上述常规币种的上市股票和 ETF。宽基为价格代理，替代品持仓范围有差异。跨市场、重复代码及不符的返回币种均拒绝。不同币种的组合敞口须另行转换。持仓参数沿用 analyze.py 的 --book、--cost、--shares、--entry、--days、--stop、--fee、--budget，提供成本或止损须核对同币种、同价格尺度后加 --matched-basis。费用按每单位，预算与价格同币种。脚本不读取账户。

## 日期及可见性

--as-of 是交易所日期。--at 可传 2026-12-14T21:00:00+08:00，必须带时区。选请求日末、实际时钟和指定时刻中较早者。正常收盘后另等 30 分钟作为研究缓冲。港股取竞价结束上界。美股按现代夏令时规则计算，冬夏随日期切换。visible_after 是估计的最早采用时刻，fetched_at 为本机实际采集时间，均以 UTC 记载。

- 沪深按 15 时。[上交所交易时段](https://english.sse.com.cn/start/trading/schedule/) 和 [2026 年休市通知](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml)。
- 香港按 16 时 10 分，半日按 12 时 10 分。[港交所交易机制](https://www.hkex.com.hk/Services/Trading/Securities/Overview/Trading-Mechanism?sc_lang=en) 和 [2026 年证券市场假期与半日市](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/cc_SEHK_CT_075_2025.pdf)。
- 美国按纽约 16 时，提前收市按 13 时。[NYSE 交易时间与假期](https://www.nyse.com/markets/hours-calendars)。

[多年度日历](../../docs/trading-calendar.md)覆盖沪深 2025 至 2026、香港 2025 至 2027、美国 2025 至 2028。超出范围的普通查询使用工作日和实际宽基序列并提示核实。交易所临时调整需另行核对。数据商未齐、宽基缺行或交易所临时安排都可能造成空档。成交为零、缺价、价格越界的日线不补齐。--suspended YYYY-MM-DD 可重复，标注用户核实的停牌，仅接受宽基成交且标的缺行的日期。无公告时只能写疑似停牌或缺数。近 21 日错位、最后一日未到或样本不足时，仍导出可用行，暂停研究判断。

## 价格、量和辅助字段

- [Yahoo Finance](https://finance.yahoo.com/) 每次请求约六年。split 使用接口 OHLC 拆股调整口径。默认 total 把每天的 Adj Close / Close 除以截面最后一天的同项比率，再同步缩放开高低收，成交量保留接口值。无复权因子时 total 会拒绝。不能据此重建历史原始成交价。
- [腾讯行情](https://gu.qq.com/) 的 qfq 仅用于沪深。取近 840 个自然日内最多 600 根前复权日线，量保留接口原单位。若仅有 day 序列则拒绝。前复权基点随提供方变化，早期截面需核实尺度。两套来源单独缓存，不自动拼接。
- 周线使用周首开、最高、最低、周末收和累计成交量。跳过尚未结束、起始不全或有已知缺行的周。非覆盖年份无法确认双方同时缺失的工作日。导出周线供复核，既有信号继续用原引擎按日推进，周过滤取前序周末价，缺周时须降级。
- 换手率默认空。--turnover 文件须为 UTF-8，列名 date,turnover,observed_at，数值 2.5 表示 2.5%，时间须带偏移，晚于截点的记录排除。仅使用已核实与标的对应的记录。原始白黄线、0AMV、宽度等走同口径 CSV，缺项不合成。行情中不包含基金持仓与财务披露。

## 保存、修订与断网

快照默认位于项目 local/market，各代码组合分开，也可指定 --cache。文件名为规范 JSON 内容的 SHA-256，保存可用价量、剔除原因、原始响应指纹、请求网址、时间和相对上版的差异。不会把持仓写进行情快照。重取时保留旧文件，prior 和 revisions 可核对重叠区间变化，changes 标出日期。复权变化也会被记录，需核对公司行动。指纹只检查内容一致性。

--offline 挑选日期覆盖最充分的本地版本。传 --snapshot 文件路径可精确指定，重放时沿用原标的、基准、板块、口径和相同的辅助文件。--strict 强制离线且拒绝截点后采集的行情。历史回算时日期过滤无法消除供应商事后修订。严格行情模式也不能证明当时已掌握现有规则，观点须另按资料日审查。需要稳定重现时保留程序版本、参数、输入和快照。缓存损坏、无匹配快照或网络不可用时会报错，未自动切源。也可直接运行 scripts/analyze.py 读取离线 CSV。报告中有成本时只保存在本地。

## 行情异常与跨来源复核样本

2026-12-14 北京时间晚间，以 12 月 14 日为请求日，核验 8 个标的、10 组输入。美股当日常规交易尚未收盘。下表为本次采集时的记录，今后在线结果可能改变。该次采集快照不随项目分发。

|标的|来源|有效日线|可导出周线|最后有效日|处理结果|
|---|---|---:|---:|---|---|
|601138.SH|Yahoo|1454|306|12-14|生成报告|
|510300.SH|Yahoo|1453|305|12-14|识别为 ETF|
|300750.SZ|Yahoo|1454|307|12-11|当日开盘低于最低价，暂停|
|000001.SZ|Yahoo|1454|307|12-11|当日价量越界，暂停|
|300750.SZ|腾讯前复权|557|119|12-14|独立复核并生成报告|
|000001.SZ|腾讯前复权|557|119|12-14|独立复核并生成报告|
|0700.HK|Yahoo|1466|303|12-14|零成交行隔离，缺行周不导出|
|2800.HK|Yahoo|1463|300|12-14|单独记录比较基金历史缺项|
|AAPL.US|Yahoo|1508|313|12-11|使用已结束的交易日|
|DRAM.US|Yahoo|176|36|12-11|Roundhill Memory ETF，宽基 SPY，行业 SOXX|

每组均用固定快照禁网重放两遍，核对日线、周线、宽基和可选板块 CSV 字节一致性。初次核对发现港股部分半日记录无成交量，最终周线排除了这些已知缺行周。测试也覆盖报告状态、时间截断、换手率资料日、修订追溯、快照被改写、同市场校验和无缓存失败。测试通过仅说明流程按设计工作，无法验证供应商全部历史或策略收益。
