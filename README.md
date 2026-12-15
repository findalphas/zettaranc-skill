# zettaranc-skill

**V1.6.0 · 公开研究版**　用日线复盘市场、阶段与买点，检索历史案例，检验样本外表现。用本地成交流水分别核算底仓和动态仓的成本、盈亏与风险。

[技能入口](zettaranc-research/SKILL.md) ｜ [行情口径](zettaranc-research/references/market.md) ｜ [规则与反证](zettaranc-research/references/rules.md)

## 快速开始

使用 Python 3.9+ 标准库。在仓库根目录先运行离线模拟测试。

~~~powershell
python -B -X utf8 verify.py
~~~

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

自主提供 UTF-8 CSV 时，表头为 date,open,high,low,close,volume，日期使用 YYYY-MM-DD，按日升序。标的至少 91 行，宽基至少 61 行。给定复权方式和来源。持仓参数仅在本地使用。完整的 2026 年常规假期表以外需要人工确认。

公开包只分发程序、方法摘要、模拟测试和使用说明，不附带私人档案、逐字纪要、图像、持仓、行情库或过往版本历史。不要上传本地快照和含持仓的报告。程序不下单，未验证收益。代码许可见 [LICENSE](LICENSE.md)，外部行情遵循各提供方的使用条件。
