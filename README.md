# Z 哥研究台 · zettaranc-skill

**Z 哥研究台** 是一款基于 Z 哥（zettaranc）投资方法的开源股票与 ETF 研究工具。它把直播纪要、行情分析和历史检验放在一起，帮你研究个股、跟踪持仓、复盘自己的判断。

「一键研究」把**长期配置、买点信号、市场环境和仓位风险**分开评估。你可以在同一份报告里核对正反两面的证据，看看还缺哪些资料、什么情况会推翻原来的判断。

[模拟报告](docs/assets/workbench/research216.png) · [一键研究](docs/one-click.md) · [直播纪要](zettaranc-research/references/calendar.md) · [历史检验](docs/factor-216.md)

## 三种使用方式

- **在电脑上做研究**　[下载 V2.16.0](https://github.com/findalphas/zettaranc-skill/archive/refs/tags/v2.16.0.zip)，解压整个文件夹。Windows 用户双击 `Open.cmd`，选择「模拟研究 → 研究一只股票」。不需要 Codex 或真实持仓。若电脑缺少 Python，可按提示下载便携版。已装 Python 3.9 以上版本可直接离线体验。[首次打开](docs/portable.md)
- **直接在 GitHub 阅读**　无需安装。读[投资决策体系](zettaranc-research/references/thesis.md)，了解 Z 哥怎样选行业、找龙头、定买卖时机。遇到陌生术语可查[名词大全](zettaranc-research/references/glossary.md)。
- **用中文向 Codex 提问**　按[安装指南](docs/getting-started.md)启用[技能](zettaranc-research/SKILL.md)后，在新对话输入 `$zettaranc-research` 和问题。[提问示例](docs/daily-use.md)

## 可以研究哪些问题

**股价在涨，长期持有的理由也更充分了吗？** 以工作台里的虚构公司「模拟存储甲」为例。市场初步偏强，个股被标为「拉升候选」，但买点条件尚未满足，原有仓位也已超过模拟风险预算。

报告里的模拟数据显示，DRAM 均价下跌了 10.68%。要维持原来的销售额，出货量得增加约 11.96%。同期出货量却下降了 8.57%，库存还在上升。股价走强的同时，行业供需正在转弱。

|想弄清楚的问题|从哪里开始|
|---|---|
|同一个买点，Z 哥在不同时期怎么讲？|从[观点演变](zettaranc-research/references/evolution.md)回到纪要原段，对照成立条件和例外。|
|这轮上涨来自市场、行业还是个股？|检查[市场环境](docs/macro.md)与行业相对强弱，再看[量价结构](docs/structure.md)有哪些相反解释。|
|行业景气，股价是否已经透支了增长？|用[公司研究](docs/global-215.md)核对财报和预期变化，倒推当前价格要求公司赚多少钱。|
|存储降价后，出货增长能补回来吗？|对照[现货、合约价与厂商出货](docs/memory-215.md)，调整终端搭载量和有效供给，分别看 DRAM、HBM 与基金。|
|大客户提前出钱，供应商的股东就能受益吗？|在[六大产业专题](docs/sectors-216.md)里区分预付、股权投资、认股权证和采购承诺，再查交付、毛利与稀释。|
|持有行业 ETF，又买了成分股，风险有多集中？|用[组合分析](docs/allocation.md)把直接持股和通过基金持有的部分加起来。|
|相似的买点后来怎样了？|查[历史案例与反例](zettaranc-research/references/casebook.md)，再用[九组实验](docs/cohorts.md)比较买点、环境、退出和仓位变化。|

**换成自己的股票**　展开「公司与产业」，进入「全球数据与公司研究 → 个人研究」，填写 `MU.US`、`000660.KS` 或 `2330.TW` 等代码，点击「获取公开资料」。沪深、美、港、台、日、韩股票均可从这里开始。点「带入一键研究」沿用原估值假设。选择「保存研究快照」后可以断网重开，也能[比较两次判断](docs/records-216.md)。已有日线文件也可[直接导入](docs/one-click.md)。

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

**查清方法出处。** 这是独立整理的研究项目。146 个日期页包含 60 份微博整理稿和 86 份公开资料摘要。纪要转述、编辑归纳和程序规则各有出处，程序参数不能直接当作 Z 哥本人的交易规则。[投资体系评议](docs/investment-method.md) · [原文与缺口](zettaranc-research/references/originals.md)

**用基准检验买点。** 在[美国历史成分实验](docs/us-cohort.md)留出的 2016 年 1 月至 2017 年 11 月样本中，按项目 B1 规则模拟的累计净收益为 17.08%，按相同进出时间和资金比例持有 SPY 为 17.39%。这一段 B1 落后 0.31 个百分点。这是历史模拟，名单和交易状态都有缺口。[含退市证券的七组样本](docs/universe-215.md) · [退市反例与补充复算](docs/recheck-215.md) · [V2.x 的八个问题](docs/v2-review.md)

**把选股与买点分开。** [四组对照](docs/factor-216.md)单独检验基本面筛选、等待 B1 及两者合用的结果。美国修正样本中，两者合用的组合相对同仓参照，前段落后 2.02 个百分点，后段领先 1.16 个百分点。不同区间的方向并不稳定。可以先[遮住后文独立判读](docs/blind-216.md)，再用[连续前瞻观察](docs/prospect-216.md)跟踪入选、拒绝和漏登。

**看多笔计划能否同时执行。** 用[连续模拟账户](docs/sim-215.md)观察两笔交易如何共用现金和风险额度，核对未成交、费用和退出后的账面变化。模拟结果不能代表你的账户表现。项目不连接券商，不自动下单。

## 使用与维护

- **日常复盘**　[工作台预览](docs/previews.md) · [行情来源](docs/market-sources.md) · [存储行业实证](docs/memory-evidence.md) · [生成日报、周报和月报](docs/report-recipes.md) · [模拟周报](examples/reports/demo/week.md) · [收盘自动化](docs/automation.md)
- **查阅资料**　[交互知识图谱](docs/atlas.md) · [高清大图](docs/assets/Z哥核心投资逻辑知识图谱.png) · [知识更新](docs/knowledge-updates.md) · [原始资料库](docs/source-archive.md)
- **维护项目**　[本机备份](docs/local-backup.md) · [命令行示例](docs/command-line.md) · [本版验收与局限](docs/acceptance-216.md) · [版本记录与规划](ROADMAP.md)

联网查询和定时任务默认关闭。个人数据与报告保存在本机，分享前请检查持仓、成本和其他私人信息。

[MIT 许可](LICENSE.md)仅适用于项目有权授权的部分。第三方纪要、图片与行情保留各自的署名、权利声明和使用条件。
