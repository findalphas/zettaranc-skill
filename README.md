# Z 哥研究台 · zettaranc-skill

**把直播纪要里的投资方法，放回当时的行情里检验。**

这是一个面向个人投资者的中文研究工具。你可以在 GitHub 查阅 Z 哥的直播纪要，在本机工作台对照 K 线、记录判断，也可以用 Codex 技能追问每条结论的出处和反例。

[看一份模拟周报](examples/reports/demo/week.md) · [查直播纪要](zettaranc-research/references/calendar.md) · [安装与上手](docs/getting-started.md) · [浏览工作台截图](docs/previews.md)

## 昨天的买点，今天还成立吗？

[6 月 10 日](examples/reports/demo/2026-06-10.md)，模拟股票 SIM.US 收在 11.26，研究台记录了一次趋势延续信号（B3），并将 11.10 记为失效线。[第二天](examples/reports/demo/2026-06-11.md)，收盘价跌到 11.00。图上保留了昨天的判断，也标出了今天的失效。

![模拟个股研究。图右侧依次标出 B1、B2、B3 和 6 月 11 日的失效标记 ×](docs/assets/workbench/replay.png)

图里为什么还写着「洗盘候选」？这次信号已有明确的失效线，而整段回调的原因仍有多种解释。你可以打开[量价规则与反证](zettaranc-research/references/rules.md)，核对两种判断各自依赖什么条件。

## 从哪里开始

|你想做什么|第一步|
|---|---|
|直接阅读，无需安装|从[投资逻辑导读](zettaranc-research/references/core.md)开始。遇到陌生称呼查[名词大全](zettaranc-research/references/glossary.md)，想看实际输出可翻阅[示例报告](examples/reports/README.md)。|
|用鼠标复盘|Windows 安装 Python 3.9 或更高版本，下载并解压完整项目，双击根目录的 `Start.cmd`。在「模拟研究 → 个股研究」选择 SIM.US，切换 2026 年 6 月 10 日和 11 日。详见[工作台指南](docs/workbench.md)。|
|用中文向 Codex 提问|启动脚本会尝试为当前用户创建[技能](zettaranc-research/SKILL.md)链接。安装后打开 Codex 新对话，试试下面的问题。[更多提问示例](docs/daily-use.md)|

> 请用 $zettaranc-research 离线复盘 SIM.US。先只看 2026 年 6 月 10 日的材料，说明什么情况会推翻判断。再打开次日报告，核对实际发生了什么。

## 可以研究哪些问题

|问题|可用工具|
|---|---|
|同一个术语，在不同直播里含义一样吗？|从[交互知识图谱](docs/atlas.md)追到纪要原段，查[观点演变](zettaranc-research/references/evolution.md)和[资料来源](zettaranc-research/references/sources.md)。|
|涨势来自整个市场、行业还是个股？|结合[宏观环境](docs/macro.md)、[市场结构](docs/structure.md)和[股票池复盘](docs/report-recipes.md)，检查支持与反对的证据。|
|公司利润增长，为什么仍有人看空？|对照[财务估值](docs/valuation.md)、[产业供需](docs/supply.md)和[事件预期](docs/events.md)，在[七种方法比较](docs/compare.md)里逐项核对分歧。|
|相似买点后来怎样了？|比较[历史案例与反例](zettaranc-research/references/casebook.md)，再看[历史检验](examples/reports/study.md)及[持续监测](docs/monitor.md)的样本是否足够。|
|这次亏损源于判断、执行还是市场变化？|用[决策日志](docs/journal.md)还原当时的依据，对照[底仓与动态仓](zettaranc-research/references/portfolio.md)，检查[组合风险与收益来源](docs/allocation.md)。|

## 怎样看待这些结论

项目收录 146 个日期页，包括 60 份微博整理稿和 86 份公开资料摘要。研究台区分纪要转述、编辑归纳和程序规则。模拟报告用于演练，历史样本有覆盖限制。项目不连接券商、不自动下单。

- [如何评价 Z 哥的投资体系](docs/investment-method.md)　从选股、择时到退出，哪些经验值得学习，哪些还需要验证？
- [V2.x 最值得反思的八个问题](docs/v2-review.md)　程序还原了什么，在哪些情形下容易误读结果？

## 使用与维护

首次启动使用离线模拟数据，无需账户或持仓。个人资料保存在本机。真实研究需要自行提供或按需获取有权使用的数据，联网查询和定时任务由你选择启用。

- **日常使用**　[数据准备](docs/market-sources.md) · [数据质量](docs/quality.md) · [生成报告](docs/report-recipes.md) · [命令行示例](docs/command-line.md)
- **查阅资料**　[高清知识图谱](docs/assets/Z哥核心投资逻辑知识图谱.png) · [原文与缺口](zettaranc-research/references/originals.md) · [知识更新](docs/knowledge-updates.md)
- **维护与升级**　[自动化](docs/automation.md) · [报告复核](docs/reliability.md) · [本机备份](docs/local-backup.md) · [原始资料库](docs/source-archive.md) · [版本记录与规划](ROADMAP.md)

[MIT 许可](LICENSE.md)仅适用于项目有权授权的部分。第三方纪要、图片与行情保留各自的署名、权利声明和使用条件。
