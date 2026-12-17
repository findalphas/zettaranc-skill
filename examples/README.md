# 教学数据与样例报告

[项目首页](../README.md) · [上手练习](../docs/practice.md) · [48 份样例报告](reports/README.md)

下面的文件都可以离线使用。工作台中的「个人研究」支持导入本机文件。用教学材料练习时，不需要填写真实的持仓和成本。

## 研究一只股票

在「研究一只股票」选择本地 CSV，按表中顺序放入三个文件。选择原始价，研究日填 2026-11-13。文件中留有后续日线，供保存判断以后再核对。

|用途|证券代码|文件|
|---|---|---|
|教学股票|AAA.US|[AAA.US.csv](research/AAA.US.csv)|
|市场基准|MKT.US|[MKT.US.csv](research/MKT.US.csv)|
|行业参照|IND.US|[IND.US.csv](research/IND.US.csv)|

先做[导入、保存与重开](../docs/research-records.md)，再按[综合研究](../docs/decision.md)改变盈利或现金转化假设。报告里的选股、技术信号和新增股数应分别解释。

## 比较选股和入场时机

在[选股与择时实验](../docs/selection-timing.md)的个人模式中，导入[教学日线](backtest/prices.csv)和[历史名单](backtest/pool.csv)。研究期选 2024-05-06 至 2025-07-11，口径选原始价，单边 10 基点，卖出税 0。D 组有 5 笔可计价，另有 1 笔未到期。

## 演练盲测

准备亲自判读时，请先看[流程与揭晓条件](../docs/blind-study.md)，答完再看示例。两份答卷来自隔离的模型会话，仅供检验导入和比较流程。

- [机器答卷 A](blind/machine-A.json)
- [机器答卷 B](blind/machine-B.json)

## 查找完整报告

[报告目录](reports/README.md)按问题分类，包括信号、估值、供需、账户与复盘。报告保留各自的资料日期与签发条件。可按[报告生成指南](../docs/report-recipes.md)另行生成本机报告。
