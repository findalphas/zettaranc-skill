# Z 哥研究台 · zettaranc-skill

**Z 哥研究台** 是一款基于 Z 哥（zettaranc）投资方法的开源股票研究与复盘工具。

你可以用它分析 A 股、港股、美股和 ETF，跟踪自选股和持仓风险，生成复盘日报、周报和月报。你还可以查阅直播纪要，追溯一条判断的依据，看看相似的信号过去何时奏效、何时失效。

[预览工作台](docs/previews.md) · [看一份模拟周报](examples/reports/demo/week.md) · [查阅直播纪要](zettaranc-research/references/calendar.md) · [安装指南](docs/getting-started.md)

## 三种使用方式

- **直接在 GitHub 阅读**　无需安装。从[投资逻辑导读](zettaranc-research/references/core.md)了解选股和择时方法，遇到陌生术语可查[名词大全](zettaranc-research/references/glossary.md)。
- **在电脑上复盘**　在 Windows 上安装 Python 3.9 或更高版本，解压项目后双击 `Start.cmd`。打开[本机工作台](docs/workbench.md)，用模拟数据看 K 线、生成[复盘报告](examples/reports/README.md)。
- **用中文向 Codex 提问**　按[安装指南](docs/getting-started.md)启用 [Codex 技能](zettaranc-research/SKILL.md)，在新对话中输入 `$zettaranc-research` 和你的问题，或复制[提问示例](docs/daily-use.md)。

## 可以研究哪些问题

|问题|可用工具|
|---|---|
|只有一份股票日线，能先看什么？|打开[一键研究](docs/one-click.md)，分别核对长期配置、量价形态、市场环境与持仓预算。缺少的资料会单独列出。|
|同一个术语，在不同直播里含义一样吗？|从[交互知识图谱](docs/atlas.md)追到纪要原段，查[投资体系与战法](zettaranc-research/references/thesis.md)、[观点演变](zettaranc-research/references/evolution.md)和[资料来源](zettaranc-research/references/sources.md)。|
|涨势来自整个市场、行业还是个股？|结合[宏观环境](docs/macro.md)、[市场结构](docs/structure.md)和[股票池复盘](docs/report-recipes.md)，检查支持与反对的证据。|
|公司利润增长，为什么仍有人看空？|对照[财务估值](docs/valuation.md)、[产业供需](docs/supply.md)和[事件预期](docs/events.md)，在[七种方法比较](docs/compare.md)里逐项核对分歧。|
|相似买点后来怎样了？|比较[历史案例与反例](zettaranc-research/references/casebook.md)，再看[历史检验](examples/reports/study.md)及[持续监测](docs/monitor.md)的样本是否足够。|
|收益变化来自买点、退出还是持有现金？|看[九组对照实验](docs/cohorts.md)、[美国历史成分回放](docs/us-cohort.md)与[沪深、香港、韩国复核](docs/market-checks.md)，再用[模拟账本](docs/paper.md)跟踪事前判断。|
|这次亏损源于判断、执行还是市场变化？|用[决策日志](docs/journal.md)还原当时的依据，对照[底仓与动态仓](zettaranc-research/references/portfolio.md)，检查[组合风险与收益来源](docs/allocation.md)。|

## 复盘示例 · 跟踪一条买点信号

在工作台打开「模拟研究 → 个股研究」，选择模拟股票 SIM.US。先看 2026 年 6 月 10 日的判断，再切换到第二天，检查原来的条件是否仍然成立。

|日期|收盘价|研究台记录|
|---|---|---|
|[6 月 10 日](examples/reports/demo/2026-06-10.md)|11.26|出现趋势延续信号（B3）。如果收盘价跌破 11.10，这条信号就失效。|
|[6 月 11 日](examples/reports/demo/2026-06-11.md)|11.00|收盘价跌破 11.10。图中保留了前一天的信号，并用 × 标出失效日期。|

![模拟个股研究。图右侧依次标出 B1、B2、B3 和 6 月 11 日的失效标记 ×](docs/assets/workbench/replay.png)

图中的「洗盘候选」是对这段回调原因的一种推测。收盘价足以判定这条信号失效，却无法单独说明股价为什么下跌。详见[量价规则与反证](zettaranc-research/references/rules.md)。

也可以把下面这段话发给 Codex。

> 请用 $zettaranc-research 离线复盘 SIM.US。先只看 2026 年 6 月 10 日的材料，说明什么情况会推翻判断。再打开次日报告，核对实际发生了什么。

## 怎样看待这些结论

项目收录 146 个日期页，包括 60 份微博整理稿和 86 份公开资料摘要。研究台区分纪要转述、编辑归纳和程序规则。模拟报告用于演练，历史样本有覆盖限制。项目不连接券商、不自动下单。

- [如何评价 Z 哥的投资体系](docs/investment-method.md)　从选股、择时到退出，哪些经验值得学习，哪些还需要验证？
- [V2.x 最值得反思的八个问题](docs/v2-review.md)　程序还原了什么，在哪些情形下容易误读结果？可对照[独立验收与口径说明](docs/v2-audit.md)。

## 使用与维护

首次启动使用离线模拟数据，无需账户或持仓。个人资料保存在本机。真实研究需要自行提供或按需获取有权使用的数据，联网查询和定时任务由你选择启用。

- **日常使用**　[数据准备](docs/market-sources.md) · [数据质量](docs/quality.md) · [生成报告](docs/report-recipes.md) · [命令行示例](docs/command-line.md)
- **查阅资料**　[高清知识图谱](docs/assets/Z哥核心投资逻辑知识图谱.png) · [原文与缺口](zettaranc-research/references/originals.md) · [知识更新](docs/knowledge-updates.md)
- **维护与升级**　[自动化](docs/automation.md) · [报告复核](docs/reliability.md) · [本机备份](docs/local-backup.md) · [原始资料库](docs/source-archive.md) · [版本记录与规划](ROADMAP.md)

[MIT 许可](LICENSE.md)仅适用于项目有权授权的部分。第三方纪要、图片与行情保留各自的署名、权利声明和使用条件。
