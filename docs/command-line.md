# 命令行示例

[项目首页](../README.md) · [首次安装](getting-started.md) · [报告生成方法](report-recipes.md) · [技能入口](../zettaranc-research/SKILL.md)

如果你习惯用鼠标操作，直接读[工作台指南](workbench.md)。下面的命令用于复现实验、批量处理和检查计算细节。

在项目根目录打开终端，准备 Python 3.14 或更高版本。示例使用 Windows 下的 `python`，其他系统可按需替换为 `python3.14`。先运行 `python -V` 确认版本。Windows 多版本共存且已安装 3.14 时，可改用 `py -3.14`。示例中的 `local/` 是本机输出目录。重复演练时请换一个新的输出位置，保留已有报告。只有末节的第一条行情命令需要联网。

专题命令见[九组复算](cohort-checks.md)、[六地日线与交易所对照](public-markets.md)、[预登记和后续复核](forward-study.md)、[存储与 ETF 披露核对](memory-evidence.md)及[模拟账本](paper.md)。

公司与组合的专项命令分别见[六地公司研究](company-research.md)、[存储产业研究](memory.md)、[全球历史验证](historical-universe.md)和[连续模拟账户](simulation-account.md)。Windows 用户也可按[便携启动指南](portable.md)运行工作台。专项命令是否联网以各指南为准。

升级或换机时先按[升级指南](upgrading.md)恢复数据、核实解释器和技能链接。若旧快捷方式或手写命令仍带有文件名中的版本号，请按[入口对照](history/README.md)更换路径。已保存的计划和工作台接口沿用原标识。

仅有便携版且已完成资料恢复时，可用 `Open.cmd --check` 校验文件并初始化阅读页。便携解释器的模块搜索路径与当前项目绑定，请勿用它运行另一份项目的脚本。在项目根目录用 PowerShell 调用已验证的解释器。下面以 x64 为例，其他架构请按[便携指南](portable.md)替换目录名。

~~~powershell
& ".\private\python-3.14.11-embed-amd64\python.exe" -B -X utf8 start.py --no-install --check
~~~


## 先读一份模拟报告

从项目根目录运行以下命令。它使用内置样本，不联网、不写入个人账本。将 `--json` 去掉可在终端直接阅读 Markdown。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/dossier.py --demo --json
~~~

默认使用动态观察。要同时核对公司、行业、估值与时机，请先做[综合研究练习](decision.md)。保存后，用 `python -B -X utf8 zettaranc-research/scripts/research_records.py` 查看本机快照摘要，追加 `--open 快照编号` 重开原件，或用 `--history 快照编号` 复核同条件记录。请将“快照编号”换成实际编号。如何判断是否有足够样本，请读[选股与择时实验](selection-timing.md)。

## 运行离线演示与验收

以下两条命令分别运行项目测试和五日模拟复盘。只想生成报告时运行第二条即可。

~~~powershell
python -B -X utf8 verify.py
python -B -X utf8 zettaranc-research/scripts/workflow.py demo --out local/review/demo20
~~~

打开 `local/review/demo20/2026-06-10/report.md` 查看五类买点中的三类后继形态。再打开 `week-2026-06-12/report.md`，核对哪些判断推进、哪些触线失效。演示包含五个交易日、周报、月报和模拟持仓。

## 一次复盘多个股票池

[复盘工作流](../zettaranc-research/references/workflow.md) ｜ [八项评分](../zettaranc-research/references/scoring.md) ｜ [定时任务](../zettaranc-research/references/schedule.md)

~~~powershell
python -B -X utf8 zettaranc-research/scripts/workflow.py run --config zettaranc-research/data/workflow.json --as-of 2026-06-10 --out local/review/quick
~~~

这条命令使用[模拟股票池](../zettaranc-research/data/workflow.json)。实际复盘可复用本地行情清单，或复制[美股](../zettaranc-research/data/watchlists/us.json)、[沪深](../zettaranc-research/data/watchlists/cn.json)、[港股](../zettaranc-research/data/watchlists/hk.json)配置，按需修改证券和基准。可选接入已建案例库、冻结研究和个人分账。定时入口默认只预览，不安装后台服务。

日报分为市场、行业、扫描、个股、持仓、历史证据和次日计划等十节。缺项保留未知，阶段和评分仅供复核。个股行情阻断时单列原因，其他证券继续分析。复盘输出保存在本地，程序不执行交易。

## 核对底仓和动态仓

[分账手册](../zettaranc-research/references/portfolio.md) ｜ [模拟流水](../zettaranc-research/data/portfolio/ledger.json) ｜ [模拟对账单](../zettaranc-research/data/portfolio/statement.json)

~~~powershell
python -B -X utf8 zettaranc-research/scripts/portfolio.py demo --out local/holdings/demo16
~~~

打开生成的 portfolio.md，从同一只证券的两种仓别开始核对。模拟底仓 C1 盈利 87 美元，动态仓 T1 亏损 30.80 美元。用 portfolio.json 追溯每笔现金变化、剩余成本和首次触线日期。

单证券日线如有证券代码列，使用 `analyze.py` 时分别用 `--symbol`、`--market-symbol`、`--sector-symbol` 指明对应的标的、市场基准和行业参照代码。按截止日核对，出现冲突时不出具报告。传统六列 CSV 仍可使用，须自行核实文件来源。

`--mode cn` 仅供沪深行情启用 0AMV。即使不使用案例库或只分析基准，任一已填代码属于其他市场时也会停止。先核对三个文件和代码是否属于同一市场，非沪深行情请改用默认的 `--mode other`。通用模式禁用 0AMV。沪深标的关联案例库时须使用 `--mode cn`。

个人流水使用 `portfolio.py review`，只在本地处理。可选同日对账单、行情清单和上次的复盘记录。按币种分别核对现金与股数。对账不符先排查差异，缺行情不补估值。只提供单笔成本时，可在 `analyze.py` 或 `market.py` 中用 `--book core` 或 `--book trade` 做情景分析。

## 检验买点和防线

[研究手册](../zettaranc-research/references/study.md) ｜ [默认计划](../zettaranc-research/data/study-plan.json) ｜ [模拟研究报告](../zettaranc-research/references/study-example.md)

在仓库根目录运行离线演示。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/study.py demo --out local/reports/demo15
~~~

用自己的数据时，沿用下方案例库的数据清单。先用 `freeze` 固定样本、代码与假设，再用 `run` 重放完整日线。先读 report.md 的成交笔数、缺项和反证，再比较净期望、回撤、等 B2 和止损差异。示例重复构造了五类形态，仅演示程序行为。

## 在其他证券上找相似案例和反例

[跨证券案例库](../zettaranc-research/references/casebook.md) 支持从行情导出或本地 CSV 建库。运行以下离线示例，比较两个观察日形态相同、后续方向相反的模拟样本。另查退市截尾、信号失效和未触发的对照。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/casebook.py demo --out local/cases/demo.cases.json
python -B -X utf8 zettaranc-research/scripts/analyze.py zettaranc-research/data/synthetic.csv --as-of 2026-06-10 --symbol DEMO.US --kind EQUITY --basis raw --source 模拟 --casebook local/cases/demo.cases.json --case-limit 2
~~~

主近邻按当日可见特征排序。每个案例保留状态、差异、来源、失效过程和最多 20 根后续路径。模拟库仅用于演示。实际复盘请使用自己核实的行情库。额外对照按结果挑选，不能用来推算胜率。

## 用五天看懂两套规则的分歧

运行[模拟样本](../zettaranc-research/data/synthetic.csv)，逐日对照六个规则分支。6 月 9 日量增 10%，基线确认 B2，严格量能版仍是 B1。6 月 11 日收盘回到 11.00，基线的 B3 失效，预先选用中点防线的分支次日才失效。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/analyze.py zettaranc-research/data/synthetic.csv --as-of 2026-06-12 --replay 5 --source 模拟
~~~

[关键 K、筹码和双线手册](../zettaranc-research/references/comparison.md) ｜ [稳定版维护范围](../ROADMAP.md)

用 `--compare` 只看最后一个截面，用 `--profile volume` 将严格量能版作为主口径。两种入口均支持 `--replay N`。数据源没有个股双线或筹码分布时会标记缺项。外部数据通过 `--features` 或日线 CSV 补充。

## 行情入口

第一条命令会向行情服务请求数据，第二条只查本机已有快照。示例使用美国市场已结束的历史交易日。联网前先核对[市场来源和使用范围](market-sources.md)。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-14 --sector SOXX.US
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-14 --sector SOXX.US --offline
~~~

自主提供 UTF-8 CSV 时，表头为 date,open,high,low,close,volume，日期使用 YYYY-MM-DD，按日升序。标的至少 91 行，宽基至少 61 行。给定复权方式和来源。持仓参数仅在本地使用。各市场休市表覆盖年份不同，缺表时先核对[交易日历](trading-calendar.md)。
