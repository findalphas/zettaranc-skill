# Z 哥研究台 · zettaranc-skill

**Z 哥研究台** 是一款基于 Z 哥（zettaranc）投资方法的开源股票与 ETF 研究工具。你可以在本地工作台研究一只股票，也可以让 Codex 查找 Z 哥直播纪要原文、解释买点，再用历史行情复盘判断。

「一键研究」分别评估**公司是否值得长期跟踪、当前环境下是否出现买点、持仓和风险预算是否允许加仓**。报告也会列出反面证据、缺失资料和判断失效的条件。

[模拟报告](docs/assets/workbench/research.png) · [一键研究](docs/one-click.md) · [直播纪要](zettaranc-research/references/calendar.md) · [历史检验](docs/selection-timing.md)

## 三种使用方式

首次使用可下载 [V2.16.5 发布包](https://github.com/findalphas/zettaranc-skill/archive/refs/tags/v2.16.5.zip)，完整解压到固定目录。已有项目或备份时，请先看[升级与迁移](docs/upgrading.md)。

|我想做什么|怎么开始|
|---|---|
|在电脑上研究股票或 ETF|在 Windows 上双击 `Open.cmd`。无需 Codex 或券商账户。[首次打开](docs/portable.md)|
|用中文向 Codex 提问|双击 `Start.cmd`，它会安装或检查 Skill 并打开工作台。在 Codex 新对话中输入 `$zettaranc-research` 和问题。[安装指南](docs/getting-started.md) · [提问示例](docs/daily-use.md)|
|直接阅读纪要和研究方法|无需安装。从[投资决策体系](zettaranc-research/references/thesis.md)、[逐场纪要](zettaranc-research/references/calendar.md)或[名词大全](zettaranc-research/references/glossary.md)开始。|

**第一次打开**　完整解压后，按上表选择一个入口。保留启动窗口，在浏览器里选「模拟研究 → 研究一只股票」，无需填写持仓或联网取数。[五个上手练习](docs/practice.md)

**运行环境**　需要 Python 3.14 或更高版本。只有 `Open.cmd` 提供便携版，下载前会请你确认。使用 `Start.cmd` 请先安装 Python。

## 可以研究哪些问题

**股价在涨，长期持有的理由也更充分了吗？** 打开工作台里「模拟存储甲」的教学报告。市场初步偏强，个股被标为「拉升候选」，但买点条件尚未满足，原有仓位也已超过模拟风险预算。

报告里的模拟数据显示，DRAM 均价下跌了 10.68%。要维持原来的销售额，出货量得增加约 11.96%。同期出货量却下降了 8.57%，库存还在上升。这就解释了为什么报告会同时给出「股价走强」和「行业供需转弱」两种判断。这里的 DRAM 指存储产品，证券代码 `DRAM.US` 指存储主题 ETF。

|想弄清楚的问题|从哪里开始|
|---|---|
|同一个买点，Z 哥在不同时期怎么讲？|从[观点演变](zettaranc-research/references/evolution.md)回到纪要原段，对照成立条件和例外。|
|这轮上涨来自市场、行业还是个股？|检查[市场环境](docs/macro.md)与行业相对强弱，再看[量价结构](docs/structure.md)有哪些相反解释。|
|行业景气，股价是否已经透支了增长？|用[公司研究](docs/company-research.md)核对财报和预期变化，倒推当前价格要求公司赚多少钱。|
|存储降价后，出货增长能补回来吗？|对照[现货、合约价与厂商出货](docs/memory.md)，调整终端搭载量和有效供给，分别看 DRAM、HBM 与基金。|
|大客户提前出钱，供应商的股东就能受益吗？|在[六大产业专题](docs/sectors.md)里区分预付、股权投资、认股权证和采购承诺，再查交付、毛利与稀释。|
|持有行业 ETF，又买了成分股，风险有多集中？|用[组合分析](docs/allocation.md)把直接持股和通过基金持有的部分加起来。|
|当时为什么入选，后来跑赢基准了吗？|用[综合研究与历史复判](docs/decision.md)分别核对选股、时机和个人预算，保留入选、拒绝和缺项。|
|相似的买点后来怎样了？|查[历史案例与反例](zettaranc-research/references/casebook.md)，再用[九组实验](docs/cohorts.md)比较买点、环境、退出和仓位变化。|

### 换成自己的股票

1. 选择「个人研究」，展开「公司与产业 → 全球数据与公司研究」。输入 `MU.US`、`000660.KS` 或 `2330.TW` 等代码。点「获取公开资料」，核对范围后再点「开始获取」。已有日线文件也可以[离线导入](docs/one-click.md)。
2. 有可用日线后，点「带入一键研究」。先看市场环境、行业对照和潜在反证，再核对估值假设与风险预算。沪深、美、港、台、日、韩市场的数据覆盖各不相同。[对照六地功能支持表](docs/market-sources.md)
3. 点「保存研究快照」，保留当时的判断、数据和条件。下次更新资料后，[比较两份快照](docs/research-records.md)，找出改变判断的具体原因。

台湾、日本和韩国 `.KQ` 证券在一键研究页可保存和比较报告，不能在该页登记单笔模拟交易。

## 复盘示例 · 跟踪一条买点信号

在「模拟研究 → 行情与信号 → 个股研究」选择另一只模拟股票 `SIM.US`，把日期设为 2026 年 6 月 10 日。先记下信号的失效条件，再切到次日。

|日期|收盘价|当天能确认的事|
|---|---:|---|
|[6 月 10 日](examples/reports/demo/2026-06-10.md)|11.26|出现 B3 中继信号，提示趋势可能延续。若收盘价触及或跌破 11.10，信号失效。|
|[6 月 11 日](examples/reports/demo/2026-06-11.md)|11.00|收盘已跌破防线。图中保留了前一天的信号，用 × 标出失效日期。|

![模拟股票 SIM.US 的量价图，右侧标出 B1、B2、B3 和 6 月 11 日的失效标记](docs/assets/workbench/replay.png)

**防线决定何时重新判断，不能保证成交价。** 在[模拟账本](docs/paper.md)的配套演练中，6 月 11 日收盘确认失效，直到 6 月 12 日开盘才模拟退出。图上的「洗盘候选」也只是一种解释，日线无法证明交易者的意图。

可把下面这段话发给 Codex。

> 请用 $zettaranc-research 离线复盘 SIM.US。先只读 2026 年 6 月 10 日的模拟日报，列出支持 B3 的证据、反面证据和失效条件。再读次日日报，逐项核对，说明哪些判断要改、哪些仍无法确认。

## 怎样看待这些结论

**查清方法出处。** 这是独立整理的研究项目。146 个日期页中有 60 份微博整理稿和 86 份公开资料摘要。部分摘要下方还保留了来源笔记的可读正文。整理者转述、项目归纳和程序规则应分开看。

例如，[2026 年 8 月 19 日的纪要](zettaranc-research/data/notes/20260819.md)附有[来源笔记 W295 的正文](zettaranc-research/data/notes/20260819.md#src-W295)。这份笔记到 8 月 20 日才可见，复盘 19 日的判断时不能提前引用。[原文目录](zettaranc-research/references/originals.md) · [投资体系评议](docs/investment-method.md)

**用基准检验买点。** 在[美国历史成分实验](docs/us-cohort.md)留出的 2016 年 1 月至 2017 年 11 月样本中，按项目 B1 规则模拟的累计净收益为 17.08%，按相同进出时间和资金比例持有 SPY 为 17.39%。这一段 B1 落后 0.31 个百分点。这是历史模拟，名单和交易状态都有缺口。[含退市证券的七组样本](docs/historical-universe.md) · [退市反例与补充复算](docs/delisting-checks.md) · [研究判断的八个问题](docs/research-review.md)

**把选股与买点分开。** [四组对照](docs/selection-timing.md)单独检验基本面筛选、等待 B1 及两者合用的结果。美国修正样本中，两者合用的组合相对同仓参照，前段落后 2.02 个百分点，后段领先 1.16 个百分点。不同区间的方向并不稳定。可以先[遮住后文独立判读](docs/blind-study.md)，再用[连续前瞻观察](docs/prospective-study.md)跟踪入选、拒绝和漏登。

**看多笔计划能否同时执行。** 用[连续模拟账户](docs/simulation-account.md)观察两笔交易如何共用现金和风险额度，核对未成交、费用和退出后的账面变化。模拟结果不能代表你的账户表现。项目不连接券商，不自动下单。

## 使用与维护

**V2.16.5** 是 V2 的维护补丁，修正了季度披露不全时的估值、买点与止损的临界值、历史案例的可见日期和模拟账户的风险限制。升级后可在「研究快照」里[只读排查旧记录](docs/research-records.md#upgrade-check)。[本次更新](ROADMAP.md) · [验收记录](docs/acceptance.md)

**更新工作台和 Skill**　原目录更新时，先停用计划、退出工作台并[备份个人资料](docs/local-backup.md)。更新后双击 `Open.cmd` 刷新阅读页。已链接到原目录的 Skill 无需重装，打开 Codex 新对话即可。换机时先恢复数据，再启动工作台。[升级、迁移与技能检查](docs/upgrading.md)

**启动自检**　在项目根目录的 PowerShell 中运行 `.\Open.cmd --check`，会初始化并核对配置、阅读页和演示。要检查技能链接，请在初始化后运行 `python -B -X utf8 start.py --check`。

- **日常复盘**　[工作台预览](docs/previews.md) · [教学文件](examples/README.md) · [行情来源](docs/market-sources.md) · [存储行业实证](docs/memory-evidence.md) · [生成日报、周报和月报](docs/report-recipes.md) · [模拟周报](examples/reports/demo/week.md) · [收盘自动化](docs/automation.md)
- **查阅资料**　[交互知识图谱](docs/atlas.md) · [高清大图](docs/assets/Z哥核心投资逻辑知识图谱.png) · [知识更新](docs/knowledge-updates.md) · [原始资料库](docs/source-archive.md)
- **维护项目**　[升级指南](docs/upgrading.md) · [本机备份](docs/local-backup.md) · [命令行示例](docs/command-line.md) · [V2 最终验收与局限](docs/acceptance.md) · [维护范围](ROADMAP.md) · [历史版本与升级](docs/history/README.md)

首次使用时，联网取数和定时任务默认关闭。重新启动会继续检查此前启用的任务。个人数据和报告保存在本机，请妥善保管 `local/` 和 `private/`，分享前检查持仓、成本和其他私人信息。

[MIT 许可](LICENSE.md)仅适用于项目有权授权的部分。第三方纪要、图片与行情保留各自的署名、权利声明和使用条件。
