# 公开复盘报告选读

[项目首页](../../README.md) · [如何生成这些报告](../../docs/report-recipes.md) · [中文提问](../../docs/daily-use.md)

这些报告可直接阅读。前两组使用虚构行情或账目来演示信号、预算与复盘流程。最后一组使用历史证券样本，结论只适用于标明的日期、规则和数据范围。

## 先用一个例子学会看报告

想看一次判断如何被推翻，可以从 [6 月 10 日的 B3](demo/2026-06-10.md) 开始，记下 SIM.US 的防线，再打开[次日复盘](demo/2026-06-11.md)。如果只关心同一证券不同仓位的损益，直接看[分账样例](portfolio.md)。

## 模拟练习 · 五个交易日

|报告|观察重点|
|---|---|
|[2026-06-08 · B1 起点](demo/2026-06-08.md)|先看 SIM.US 的缩量回撤和 10.60 防线。B1 是待验证的起点。|
|[2026-06-09 · 量能分歧](demo/2026-06-09.md)|成交量较前日增加 10%，基线确认 B2，要求至少增量 20% 的分支暂未确认。|
|[2026-06-10 · 三条确认路径](demo/2026-06-10.md)|比较 SIM.US 的 B3、INDEX.US 的 SB1 与 600000.SH 的超级 B1。三条路径的前态不同。|
|[2026-06-11 · 失效复核](demo/2026-06-11.md)|对照昨日 SIM.US 的 B3 防线 11.10 和今天收盘 11.00，检查首次失效日期。|
|[2026-06-12 · 持仓对账](demo/2026-06-12.md)|信号终止后继续保留原记录。今天加入独立模拟对账单，核对底仓和动态仓。|

[周报](demo/week.md) · [截至 6 月 12 日的月报](demo/month.md) · [模拟持仓分账](portfolio.md)

## 专题练习 · 按问题找报告

每行前几项为同一主题的不同模拟情景，最后一项解释如何复算。先对照同一主题的输入和截止时刻，再看结果。

|研究问题|模拟报告与操作指南|
|---|---|
|七种方法的判断为何不同|[披露前](compare/before.md) · [最新截面](compare/latest.md) · [严格采集](compare/strict.md) · [B1 样例](compare/pullback.md) · [七视角比较指南](../../docs/compare.md)|
|决策当时能看到什么|[事前原判断](journal/decision.md) · [失败复盘](journal/review.md) · [实验提案](journal/experiment.md) · [日志操作指南](../../docs/journal.md)|
|买点表现是否发生变化|[分段之前](monitor/before.md) · [近期跟踪](monitor/recent.md) · [计划末日](monitor/complete.md) · [监测复算步骤](../../docs/monitor.md)|
|净值变化来自哪些敞口|[完整账单](allocation/complete.md) · [历史缺价](allocation/missing.md) · [对账差异](allocation/mismatch.md) · [组合复算步骤](../../docs/allocation.md)|
|宏观数据修订是否改变结论|[发布时差](macro/partial.md) · [采集滞后](macro/collected.md) · [修订复核](macro/revision.md) · [宏观复算步骤](../../docs/macro.md)|
|同一形态有哪些相反解释|[假突破](structure/breakout.md) · [洗盘转弱](structure/pullback.md) · [证据冲突](structure/conflict.md) · [结构复算步骤](../../docs/structure.md)|
|公告前后预期如何变化|[盘后业绩反转](events/reversal.md) · [盘前再融资](events/financing.md) · [事件复算步骤](../../docs/events.md)|
|存储基金和供应商承受哪些风险|[存储基金穿透](supply/fund.md) · [供应商与融资](supply/supplier.md) · [供需复算步骤](../../docs/supply.md)|
|盈利周期如何影响估值|[成长股预测下修](valuation/growth.md) · [周期股低谷](valuation/cycle.md) · [复算步骤](../../docs/valuation.md)|

## 历史资料 · 2026 年 12 月 11 日截面

先看[13 只证券横向回放](replay.md)，再看[五类买点的样本外检验](study.md)。案例按形态检索，检验按完整日线重放。后者共 20 组，均为证据不足。

|市场|证券与基金研读页|
|---|---|
|沪深|[000001.SZ](securities/000001-sz.md) · [300750.SZ](securities/300750-sz.md) · [601138.SH](securities/601138-sh.md)|
|香港|[0700.HK](securities/0700-hk.md) · [1810.HK](securities/1810-hk.md) · [9988.HK](securities/9988-hk.md)|
|美国|[AAPL.US](securities/aapl-us.md) · [DRAM.US](securities/dram-us.md) · [MSFT.US](securities/msft-us.md) · [NVDA.US](securities/nvda-us.md) · [SMH.US](securities/smh-us.md) · [SOXX.US](securities/soxx-us.md) · [XSD.US](securities/xsd-us.md)|

## 使用这些样例

- **查看当前规则。** 想跟着当日的判断走到后续结果，请看[综合研究与复判](../../docs/decision.md)。用自己的行情再做一次，先读[行情范围](../../docs/market-sources.md)和[生成步骤](../../docs/report-recipes.md)。
- **核对历史结果。** 带版本号的报告保留生成时的规则、日期和口径。比较前先核对复权、费用、基准与可用资料，勿把不同条件下的结果拼成一条收益曲线。
- **保护私人资料。** 本目录提供可直接阅读的 Markdown 样例。私人账户、原始行情缓存和个人运行目录留在本机。需要核验自己的报告时，按[复核指南](../../docs/reliability.md)保留原目录和 JSON。
