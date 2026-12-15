# 同一笔动态仓，两个收盘截面

> V1 案例存档。持仓为教学假设。新版可在相同截点重新分析，程序版本和判读口径可能不同。

**先看结论。** 这次样本中，局部反弹达到序列版 B3 的计算条件。更长一段价格仍在回撤，行业与宽度缺失，无法确认市场允许扩大风险。两个交易日后，原来的 B3 防线已经失效。把这两次判断分开，才能看清技术信号和账户风险各自回答什么问题。

[第一份报告 · 8 月 31 日](replay-0831.md)　｜　[第二份报告 · 9 月 2 日](replay-0902.md)　｜　[规则与计算](research-rules.md)　｜　[来源对照](integration.md)

## 研究约定

个股为工业富联 601138.SH，宽基为沪深 300。假设 2026-08-31 收盘有 100 股动态仓，单位成本 64.84，收盘触发价 62.50。持仓是假设，行情是真实历史样本。没有模拟按收盘信号在同一收盘成交。用户可以只读第一份，写下什么情况会改变判断，再看第二份。

|截点|可见证据|当时能下的判断|
|---|---|---|
|8 月 20 日至 24 日|第一次 B1 观察线 61.50，24 日收 60.40|原候选失败。26 日的观察另记，不能补救首笔。|
|8 月 26 日|收 60.57，日低 59.38，J 约 5.3|新一轮缩量 B1 候选，缺换手和周线长样本。|
|8 月 27 日|收 63.86，较昨涨约 5.43%，量约为昨日 2.03 倍，J 约 35.7|B2 两版量能都满足，但尚未越过前 20 日高。|
|8 月 31 日|收 64.84，低 62.50。沪深 300 收于 20 日和 60 日均线下。|B3 中继候选和更长周期的洗盘假设可以并存。相似窗口中没有同级序列。按线风险 234 元，尚未计摩擦。|
|9 月 1 日至 2 日|先收 62.94，继而收 61.80。|9 月 2 日首次收破 62.50。若仍持有，价差浮亏 304 元。触发价与可成交价不同，不能记为恰好亏损 234 元。|

**最有用的反证**　8 月 31 日第一近邻是 2025 年 2 月 14 日，其后 5 日上涨 5.37%，20 日转为下跌 4.10%。当天与本次同属回撤形态，缺少相同 B3。它可以提醒研究者短线修复可能失败，无法估计 B3 的胜率。9 月 2 日近邻重新排序，不能用第二份结果重写第一份预期。

**纪要归属**　两份报告都查了“工业富联”。没有该原词的同期正文命中。报告中的 [B3 分级](../data/notes/20260415.md#W2)、[另一种 B3](../data/notes/20260412.md#W2)、[交易纪律](../data/notes/20260322.md#L33) 为通用方法语境。个股判断属于项目演算，未找到 Z 哥据此交易该股的证据。

## 如何重跑

在技能目录执行以下命令，第二次只改截止日。报告中所有形态条件和失效记录按各自截点计算。命令输出中的链接以技能根目录为基准。

~~~text
python -X utf8 scripts/analyze.py data/examples/sh601138.csv --market data/examples/sh000300.csv --mode cn --term 工业富联 --name 工业富联 --entry 2026-08-31 --cost 64.84 --shares 100 --stop 62.5 --source 腾讯前复权样本 --as-of 2026-08-31
python -X utf8 scripts/analyze.py data/examples/sh601138.csv --market data/examples/sh000300.csv --mode cn --term 工业富联 --name 工业富联 --entry 2026-08-31 --cost 64.84 --shares 100 --stop 62.5 --source 腾讯前复权样本 --as-of 2026-09-02
~~~

另一个练习是运行 `python -X utf8 scripts/note_history.py 江铜 --end 20260322`，然后将检索词换成“铜”，观察从具体标的到行业的归属变化。再用 [江西铜业日线](../data/examples/sh600362.csv) 逐日对照。不能把周末纪要当作上一个周五已知的资讯。

## 行情来源与限制

2026-12-14 取自腾讯公开日线接口，按 2023–2024 与 2025 至 2026-10-30 两个时间段读取。每个文件 925 根。价格请求 qfq，指数按接口返回日线，数量保持接口原单位，仅同标的内比较。原顺序 date/open/close/high/low/volume 转为 date/open/high/low/close/volume。没有重构历史时点可得的复权因子，重查供应商后历史值可能改变。

|文件|2023–2024|2025–2026|
|---|---|---|
|[工业富联](../data/examples/sh601138.csv)|[腾讯前段](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh601138,day,2023-01-01,2024-12-31,640,qfq)|[腾讯后段](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh601138,day,2025-01-01,2026-10-30,640,qfq)|
|[沪深 300](../data/examples/sh000300.csv)|[腾讯前段](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000300,day,2023-01-01,2024-12-31,640,qfq)|[腾讯后段](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000300,day,2025-01-01,2026-10-30,640,qfq)|
|[江西铜业](../data/examples/sh600362.csv)|[腾讯前段](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600362,day,2023-01-01,2024-12-31,640,qfq)|[腾讯后段](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh600362,day,2025-01-01,2026-10-30,640,qfq)|

另用 [新浪日线](https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh601138&scale=240&ma=no&datalen=180) 核过 2026-08-26 至 09-02 六个交易日的收盘价，未核全量数据。该接口窗口会滚动。演示标的是为覆盖信号变化而选，不构成随机抽样或样本外收益检验。
