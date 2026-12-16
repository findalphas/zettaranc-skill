# zettaranc-skill

**V2.12.0 · 多策略比较**　双击 **Start.cmd**，在浏览器里管理股票池、查阅 K 线、复核买点和反证、核算持仓、生成日周月报。首次打开使用模拟数据。切换到个人研究后，可导入本机 CSV。行情联网、公开知识检查和定时执行均由使用者选择。

**业绩增长、股价走强，为什么仍有反对意见？**　打开[多策略比较](docs/compare.md)，点「最新截面」，再点成长与周期交叉处的「分歧」。对照七种方法的期限和反证，查明哪些结论共用同一份数据。Z 哥体系使用项目量化代理，六种外部方法单独列示。[工作台预览](docs/assets/workbench/compare.png) ｜ [模拟报告](examples/reports/compare/latest.md) ｜ [严格采集对照](examples/reports/compare/strict.md)

**当时为什么判断错了？**　打开[决策日志与复盘](docs/journal.md)，先点「仅看事前」还原当时的环境、假设、反证与失效条件，再看判断、执行和环境各自的影响。个人日志在本机保存，原判断只读，修订仅供实验。[工作台预览](docs/assets/workbench/journal.png) ｜ [事前判断](examples/reports/journal/decision.md) ｜ [失败复盘](examples/reports/journal/review.md) ｜ [实验提案](examples/reports/journal/experiment.md)

**同一种买点，最近还有效吗？**　打开[策略持续监测](docs/monitor.md)，按规则版本、市场和环境查看 5、10、20、60 个交易日的净超额、最大有利与不利波动。对照未触发组，逐笔追溯失败。预警附样本数、覆盖率与区间，补录仅供回放。[工作台预览](docs/assets/workbench/monitor.png) ｜ [分段之前](examples/reports/monitor/before.md) ｜ [近期跟踪](examples/reports/monitor/recent.md) ｜ [计划末日](examples/reports/monitor/complete.md)

**组合赚了多少钱，风险集中在哪里？**　打开[组合风险与归因](docs/allocation.md)，核对多币种现金、持仓和外部资金流，检查七项损益、回撤、相关性与压力预算。把 ETF 拆到底层后再看直持和间接持有的合计敞口。内置三币种模拟账单，真实资料由用户在本地导入。[完整账单](examples/reports/allocation/complete.md) ｜ [历史缺价](examples/reports/allocation/missing.md) ｜ [对账差异](examples/reports/allocation/mismatch.md)

**复核宏观判断**　打开[宏观与市场状态](docs/macro.md)，对照利率、汇率、信用、流动性和风险偏好。在模拟的信用利差修订前后，查看美股半导体与港股互联网的假设为何出现不同结果。真实数据需自行导入。[发布时差](examples/reports/macro/partial.md) ｜ [采集滞后](examples/reports/macro/collected.md) ｜ [修订复核](examples/reports/macro/revision.md)

**检验突破和回踩**　打开[市场结构与资金行为](docs/structure.md)，逐日核对广度、板块领涨、个股资金和筹码区间。比较建仓、洗盘、拉升、出货四种假设及反证。内置模拟样例，个人研究需导入资料。[假突破](examples/reports/structure/breakout.md) ｜ [洗盘转弱](examples/reports/structure/pullback.md) ｜ [证据冲突](examples/reports/structure/conflict.md)

**核对公告前后的预期**　打开[事件与预期差](docs/events.md)，按首发归并转载，核对公告前最后一版预期、后续修订及同窗基准。先试盘后业绩反转和盘前再融资。模拟案例只用于练习，真实研究需导入资料。[业绩反转报告](examples/reports/events/reversal.md) ｜ [再融资报告](examples/reports/events/financing.md)

**研究存储板块**　打开[产业链与供需](docs/supply.md)，比较 DRAM.US 调仓前后的成分，切换 DRAM、NAND、HBM，检验降价、出货和成本变化。查看客户预付、扩产、长约、权证和融资对普通股的潜在影响。内置资料为模拟数据，实际研究需导入获准使用的资料。[基金穿透报告](examples/reports/supply/fund.md) ｜ [供应商报告](examples/reports/supply/supplier.md)

**核对估值**　打开[财务与估值](docs/valuation.md)，用成长股回看预测下修，用周期股检查正常化利润。可调三组假设，逐年核对现金流折现、敏感性与停算原因。真实财报和预测需自行导入。[成长股模拟报告](examples/reports/valuation/growth.md) ｜ [周期股模拟报告](examples/reports/valuation/cycle.md)

**保管原始资料**　[迁移、备份与恢复](docs/source-archive.md) ｜ 个人研究 → 本机设置 → 独立原始资料库。旧版图册和快照可双击 **MigrateArchive.cmd** 迁移。迁移后，清理运行目录不会影响已分离的原件。公开正文可以直接查阅，原图与快照由持有人在本机保管。

**安排任务**　[自动化中心](docs/automation.md)统一预览收盘复盘、知识检查、资料更新、运行数据备份与原始资料备份。默认全部关闭。确认启用后，工作台服务运行期间会按计划检查，重启后继续。切到模拟研究不会暂停已授权的个人计划。

**看历史数据**　打开[数据质量](docs/quality.md)，比较 CHIP.US 在 6 月 10 日和 12 日可见的基金成分，再看模拟个股 MEMORY 在拆股和财报修订前后的记录。示例完全离线。

**先试一遍**　顶部选 2026-06-10，打开 SIM.US，查看 B3 防线。切到次日，检查失效与反证，再到报告中心打开周报。旧用户升级前可双击 **BackupLocal.cmd** 备份，恢复用 **RestoreLocal.cmd**。

[工作台中文操作指南](docs/workbench.md) ｜ [第一次安装](docs/getting-started.md) ｜ [日常中文指令](docs/daily-use.md)

[复核与重放](docs/reliability.md) ｜ [跨年交易日历](docs/trading-calendar.md) ｜ [备份与恢复](docs/local-backup.md) ｜ [版本记录与后续规划](ROADMAP.md)

[工作台预览图库](docs/previews.md) ｜ [原文归档说明](docs/originals.md) ｜ [来源正文与缺口目录](zettaranc-research/references/originals.md) ｜ [示例 · 20260819 的 W295 原文](zettaranc-research/data/notes/20260819.md#src-W295)

![模拟研究工作台首页](docs/assets/workbench/home.png)

## 从一个称呼或观点追到出处

双击 **Start.cmd**，进入 **知识中心** 或从侧栏的 **离线阅读页** 打开交互知识图谱。搜索 B2、队长、688981 或段号，沿关系查看依据和反例。从名词表、纪要或来源目录也能点回相应节点。支持按资料日查看历史范围，基础库离线可读。

[图谱操作指南](docs/atlas.md) ｜ [106 个概念的释义与辨析](zettaranc-research/data/concept-cards.json) ｜ [290 组术语](zettaranc-research/references/glossary.md) ｜ [647 条资料来源](zettaranc-research/references/archive.md)

![离线交互图谱示例，查阅 B2 的量能分歧与对应出处](docs/assets/atlas-preview.png)

> 请使用 $zettaranc-research，从 20260322:L16 反查引用过这一段的观点和概念。分别说明“江铜”“某铜”和铜行业可能指什么，区分原段、编辑归纳和无法确认的推断。

## 检查新资料与规则变化

双击 **Start.cmd** 离线准备使用中心。需要联网时，双击 **CheckKnowledge.cmd** 检查一次 GitHub 知识库、网站、订阅和公开检索结果。更新报告会标出来源、重复、修订和规则分歧，只有审核通过的摘要才进入本地研究库。可选定时检查，默认关闭。

[知识更新与回滚指南](docs/knowledge-updates.md) ｜ [离线示例 · B2 成交量门槛复核](docs/knowledge-example.md)

> 请用 $zettaranc-research 离线查最近 90 天 B2 成交量要求有没有修正。分开列出此前观点、新证据和待核线索。比较量增即可和至少增加 20% 的历史结果，说明证据是否够用。不要改动规则。

## 从纪要查到研究依据

[中文查阅指南](docs/knowledge-library.md) ｜ [日期索引](zettaranc-research/references/calendar.md) ｜ [名词大全](zettaranc-research/references/glossary.md) ｜ [核心逻辑](zettaranc-research/references/core.md) ｜ [观点演变](zettaranc-research/references/evolution.md) ｜ [来源核对](zettaranc-research/references/sources.md)

共 146 个日期页，含 60 份微博整理稿和 86 份另编摘要。用段号核对原意，再查反证和失效条件。可直接在 GitHub 阅读，或用 `Start.cmd` 生成可离线跳转的阅读页。

> 请使用 $zettaranc-research 离线查 B3 在 2026 年 4 月 15 日和 16 日分别有哪些可见依据。只用已核实资料日的内容，列出原段、分歧、反例和不能确认的部分。

## 不写代码也能开始

1. Windows 用户下载完整项目并解压，双击根目录的 **Start.cmd**。它会尝试安装用户级技能链接、准备本地配置并在浏览器打开中文工作台。需要 Python 3.9 或更高版本。使用期间请保留启动窗口，结束时点侧栏的 **退出**。
2. 在 Codex 新对话中输入下方请求。首次运行使用模拟行情，不需要账户或真实持仓。
3. 可以先在 GitHub 直接阅读 [48 份公开示例报告](examples/reports/README.md)，从[模拟周报](examples/reports/demo/week.md)或[13 只证券的历史回放](examples/reports/replay.md)开始。

> 请使用 $zettaranc-research，离线对比模拟标的 SIM.US 在 6 月 10 日与 11 日的判断，说明原防线何时失效，并给我日报和周报链接。

[安装、升级与卸载](docs/getting-started.md) ｜ [日常中文对话](docs/daily-use.md) ｜ [各类报告生成方法](docs/report-recipes.md) ｜ [知识图谱导读](docs/knowledge-map.md)

[下载高清知识图谱 · 6480 × 9510](docs/assets/Z哥核心投资逻辑知识图谱.png)

![Z哥核心投资逻辑知识图谱](docs/assets/map-preview.png)

[技能入口](zettaranc-research/SKILL.md) ｜ [行情口径](zettaranc-research/references/market.md) ｜ [规则与反证](zettaranc-research/references/rules.md)

## 命令行使用与验收

使用 Python 3.9+ 标准库。在仓库根目录先运行离线模拟测试。

~~~powershell
python -B -X utf8 verify.py
python -B -X utf8 zettaranc-research/scripts/workflow.py demo --out local/review/demo20
~~~

打开 `local/review/demo20/2026-06-10/report.md` 查看五类买点中的三类后继形态。再打开 `week-2026-06-12/report.md`，核对哪些判断推进、哪些触线失效。演示包含五个交易日、周报、月报和模拟持仓。每次演示使用新的输出根目录。

## 一次复盘多个股票池

[复盘工作流](zettaranc-research/references/workflow.md) ｜ [八项评分](zettaranc-research/references/scoring.md) ｜ [定时任务](zettaranc-research/references/schedule.md)

~~~powershell
python -B -X utf8 zettaranc-research/scripts/workflow.py run --config zettaranc-research/data/workflow.json --as-of 2026-06-10 --out local/review/quick
~~~

这条命令使用[模拟股票池](zettaranc-research/data/workflow.json)。实际复盘可复用本地行情清单，或复制[美股](zettaranc-research/data/watchlists/us.json)、[沪深](zettaranc-research/data/watchlists/cn.json)、[港股](zettaranc-research/data/watchlists/hk.json)配置，按需修改证券和基准。可选接入已建案例库、冻结研究和个人分账。定时入口默认只预览，不安装后台服务。

日报分为市场、行业、扫描、个股、持仓、历史证据和次日计划等十节。缺项保留未知，阶段和评分仅供复核。个股行情阻断时单列原因，其他证券继续分析。复盘输出保存在本地，程序不执行交易。

## 核对底仓和动态仓

[分账手册](zettaranc-research/references/portfolio.md) ｜ [模拟流水](zettaranc-research/data/portfolio/ledger.json) ｜ [模拟对账单](zettaranc-research/data/portfolio/statement.json)

~~~powershell
python -B -X utf8 zettaranc-research/scripts/portfolio.py demo --out local/holdings/demo16
~~~

打开生成的 portfolio.md，从同一只证券的两种仓别开始核对。模拟底仓 C1 盈利 87 美元，动态仓 T1 亏损 30.80 美元。用 portfolio.json 追溯每笔现金变化、剩余成本和首次触线日期。

个人流水使用 `portfolio.py review`，只在本地处理。可选同日对账单、行情清单和上次的复盘记录。按币种分别核对现金与股数。对账不符先排查差异，缺行情不补估值。只提供单笔成本时，仍可用原有的 `--book core` 或 `--book trade` 复盘。

## 检验买点和防线

[研究手册](zettaranc-research/references/study.md) ｜ [默认计划](zettaranc-research/data/study-plan.json) ｜ [模拟研究报告](zettaranc-research/references/study-example.md)

在仓库根目录运行离线演示。每次指定新的输出目录。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/study.py demo --out local/reports/demo15
~~~

用自己的数据时，沿用下方案例库的数据清单。先用 `freeze` 固定样本、代码与假设，再用 `run` 重放完整日线。先读 report.md 的成交笔数、缺项和反证，再比较净期望、回撤、等 B2 和止损差异。示例重复构造了五类形态，仅演示程序行为。

## 在其他证券上找相似案例和反例

[跨证券案例库](zettaranc-research/references/casebook.md) 支持从行情导出或本地 CSV 建库。运行以下离线示例，比较两个观察日形态相同、后续方向相反的模拟样本。另查退市截尾、信号失效和未触发的对照。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/casebook.py demo --out local/cases/demo.cases.json
python -B -X utf8 zettaranc-research/scripts/analyze.py zettaranc-research/data/synthetic.csv --as-of 2026-06-10 --symbol DEMO.US --kind EQUITY --basis raw --source 模拟 --casebook local/cases/demo.cases.json --case-limit 2
~~~

主近邻按当日可见特征排序。每个案例保留状态、差异、来源、失效过程和最多 20 根后续路径。模拟库仅用于演示。实际复盘请使用自己核实的行情库。额外对照按结果挑选，不能用来推算胜率。

## 用五天看懂两套规则的分歧

运行[模拟样本](zettaranc-research/data/synthetic.csv)，逐日对照六个规则分支。6 月 9 日量增 10%，基线确认 B2，严格量能版仍是 B1。6 月 11 日收盘回到 11.00，基线的 B3 失效，预先选用中点防线的分支次日才失效。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/analyze.py zettaranc-research/data/synthetic.csv --as-of 2026-06-12 --replay 5 --source 模拟
~~~

[关键 K、筹码和双线手册](zettaranc-research/references/comparison.md) ｜ [版本记录与路线](ROADMAP.md)

用 `--compare` 只看最后一个截面，用 `--profile volume` 将严格量能版作为主口径。两种入口均支持 `--replay N`。数据源没有个股双线或筹码分布时会标记缺项。外部数据通过 `--features` 或日线 CSV 补充。

## 行情入口

按需联网或用本机已有快照复盘。以下示例按美国市场交易日选择已结束的收盘数据。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-14 --sector SOXX.US
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-14 --sector SOXX.US --offline
~~~

自主提供 UTF-8 CSV 时，表头为 date,open,high,low,close,volume，日期使用 YYYY-MM-DD，按日升序。标的至少 91 行，宽基至少 61 行。给定复权方式和来源。持仓参数仅在本地使用。各市场休市表覆盖年份不同，缺表时先核对[交易日历](docs/trading-calendar.md)。

公开资料包括经整理的纪要、公开摘要与带出处的历史教学案例。请保留整理者归属。第三方纪要、图像与行情仍受各自权利及使用条件约束，[MIT 许可](LICENSE.md)仅适用于本项目有权授权的部分。个人增量稿、账户、行情缓存与真实持仓报告留在 `local/`。程序不下单，研究结果不保证收益。
