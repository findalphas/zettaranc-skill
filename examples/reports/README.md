# 公开复盘报告选读

[项目首页](../../README.md) · [如何生成这些报告](../../docs/report-recipes.md) · [中文提问](../../docs/daily-use.md)

这里保留 23 份历史整理稿，另附 V2.4.0 的两份模拟估值报告、V2.5.0 的两份模拟供需报告、V2.6.0 的两份模拟事件报告、V2.7.0 的三份结构研究报告、V2.8.0 的三份模拟宏观报告、V2.9.0 的三份组合报告、V2.10.0 的三份模拟监测报告、V2.11.0 的三份模拟决策日志和 V2.12.0 的四份模拟多策略比较报告，共 48 份。

[披露前](compare/before.md) · [最新截面](compare/latest.md) · [严格采集](compare/strict.md) · [B1 样例](compare/pullback.md) · [七视角比较指南](../../docs/compare.md)

[事前原判断](journal/decision.md) · [失败复盘](journal/review.md) · [实验提案](journal/experiment.md) · [日志操作指南](../../docs/journal.md)

[分段之前](monitor/before.md) · [近期跟踪](monitor/recent.md) · [计划末日](monitor/complete.md) · [监测复算步骤](../../docs/monitor.md)

[完整账单](allocation/complete.md) · [历史缺价](allocation/missing.md) · [对账差异](allocation/mismatch.md) · [组合复算步骤](../../docs/allocation.md)

[发布时差](macro/partial.md) · [采集滞后](macro/collected.md) · [修订复核](macro/revision.md) · [宏观复算步骤](../../docs/macro.md)

[假突破](structure/breakout.md) · [洗盘转弱](structure/pullback.md) · [证据冲突](structure/conflict.md) · [结构复算步骤](../../docs/structure.md)

[盘后业绩反转](events/reversal.md) · [盘前再融资](events/financing.md) · [事件复算步骤](../../docs/events.md)

[存储基金穿透](supply/fund.md) · [供应商与融资](supply/supplier.md) · [供需复算步骤](../../docs/supply.md)

[成长股预测下修](valuation/growth.md) · [周期股低谷](valuation/cycle.md) · [复算步骤](../../docs/valuation.md)

历史整理稿优先保留正式版本，合并重复试跑与仅有数据检查的输出。历史样本只说明方法，不代表当前判断。示例账目全部来自仓库自带的虚构流水。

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

## 历史资料 · 2026 年 12 月 11 日截面

先看[13 只证券横向回放](replay.md)，再看[五类买点的样本外检验](study.md)。案例按形态检索，检验按完整日线重放。后者共 20 组，均为证据不足。

|市场|证券与基金研读页|
|---|---|
|沪深|[000001.SZ](securities/000001-sz.md) · [300750.SZ](securities/300750-sz.md) · [601138.SH](securities/601138-sh.md)|
|香港|[0700.HK](securities/0700-hk.md) · [1810.HK](securities/1810-hk.md) · [9988.HK](securities/9988-hk.md)|
|美国|[AAPL.US](securities/aapl-us.md) · [DRAM.US](securities/dram-us.md) · [MSFT.US](securities/msft-us.md) · [NVDA.US](securities/nvda-us.md) · [SMH.US](securities/smh-us.md) · [SOXX.US](securities/soxx-us.md) · [XSD.US](securities/xsd-us.md)|

## 来源与边界

个股及基金取自 V1.4 案例复核，样本外研究取自 V1.5，模拟分账取自 V1.6，综合复盘和模拟周期报告取自 V2.0。原始日线、快照、账户文件、私人路径与未脱敏的运行输出不随项目发布。历史回算可能受数据修订影响。
