# 按报告类型生成结果

[安装与首次使用](getting-started.md) · [中文对话示例](daily-use.md) · [公开报告目录](../examples/reports/README.md)

**多策略比较报告**　打开[多策略比较](compare.md)，先点 **披露前**，再点 **最新截面**，分别从 **证据与导出** 另存 Markdown 和原始 JSON。对照[披露后的结论](../examples/reports/compare/latest.md)与[严格采集结果](../examples/reports/compare/strict.md)，用原始 JSON 回到比较页复核。个人报告也可作为日志依据。

**决策日志与复盘报告**　打开[日志](journal.md)，选择 FAIL-01 和需要的登记时刻，在 **证据与导出** 另存 Markdown 与原始 JSON。对照[事前判断](../examples/reports/journal/decision.md)、[失败复盘](../examples/reports/journal/review.md)与[实验提案](../examples/reports/journal/experiment.md)。个人材料请保存在本机。

**策略持续监测报告**　打开[策略持续监测](monitor.md)，选择计划、资料日和截止时刻。先查登记覆盖和未触发组，再看净超额变化与失败记录。在 **证据与导出** 保存 Markdown 和 JSON。对照[分段之前](../examples/reports/monitor/before.md)、[近期跟踪](../examples/reports/monitor/recent.md)和[计划末日](../examples/reports/monitor/complete.md)。

**组合风险与归因报告**　打开[组合风险与归因](allocation.md)，选择组合、估值日和批次。先对账，再比较归因和预算。在 **证据与导出** 下载 Markdown 和 JSON。对照[完整账单](../examples/reports/allocation/complete.md)、[历史缺价](../examples/reports/allocation/missing.md)和[对账差异](../examples/reports/allocation/mismatch.md)。

**宏观报告**　打开[宏观与市场状态](macro.md)，核对五项指标、版本和原行业假设。在 **证据与导出** 保存 Markdown 与复核 JSON。对照[发布时差](../examples/reports/macro/partial.md)、[采集滞后](../examples/reports/macro/collected.md)及[修订](../examples/reports/macro/revision.md)。

**市场结构报告**　打开[市场结构与资金行为](structure.md)，输入股票和基准 ETF，核对当时观察池与市场广度。重算后到 **证据与导出** 保存 Markdown 与 JSON。对照[假突破](../examples/reports/structure/breakout.md)、[洗盘转弱](../examples/reports/structure/pullback.md)和[证据冲突](../examples/reports/structure/conflict.md)。

**事件与预期差报告**　打开[事件与预期差](events.md)，输入证券和可选基准，按资料日与可用截止重算。在 **证据与导出** 下载报告，比较[盘后业绩反转](../examples/reports/events/reversal.md)和[盘前再融资](../examples/reports/events/financing.md)。报告保留所有可见事件。

**产业链与供需报告**　从[产业链与供需](supply.md)选择基金或供应商、产品、资料日和可用时间。重算后在 **证据与导出** 保存 Markdown 与 JSON。可对照[基金模拟报告](../examples/reports/supply/fund.md)和[供应商模拟报告](../examples/reports/supply/supplier.md)。

**财务估值报告**　从[财务与估值](valuation.md)选择证券、日期和利润口径。调整假设后，到 **证据与导出** 同时保存 Markdown 和 JSON。展开 **复核已导出的报告**，选择原始 JSON，按原版本核对结果。

**不想输入命令时**，在 Codex 中打开项目，把下表任一行的中文要求发给它，最后加上“请按 docs/report-recipes.md 实际运行，检查结果，给我本地报告链接。若数据不齐，请说明缺了什么”。涉及真实行情时明确是否允许联网。

|想生成什么|可以直接说|先看样例|
|---|---|---|
|五天日报、周报和月报|用内置样例离线生成五天复盘，解释 6 月 10 日和 11 日的变化。|[模拟周报](../examples/reports/demo/week.md)|
|单股或 ETF 报告|允许联网，复盘 DRAM.US 最新已收盘交易日，用 SOXX.US 参照行业，附最近五根日线的买点分歧。|[个股与 ETF 索引](../examples/reports/README.md)|
|历史相似与反面案例|先用离线模拟案例库展示两个同为 B3、随后走势相反的案例，再告诉我真实研究还缺哪些数据。|[案例库说明](../zettaranc-research/references/casebook.md)|
|股票池日报|按美股模板联网复盘最近的已结束交易日，保存配置并给我股票池覆盖清单。|[历史回算](../examples/reports/replay.md)|
|战法检验|先离线生成模拟研究报告，解释等待 B2 的对照组、成交笔数和证据门槛。|[量化报告](../examples/reports/study.md)|
|持仓核对|用模拟流水分账，解释同一证券的底仓和动态仓为何盈亏不同。|[分账报告](../examples/reports/portfolio.md)|
|历史判断跟踪|读取我指定目录中本月已有的日报，回看触线、失效、反例和未能验证的判断。|[模拟月报](../examples/reports/demo/month.md)|

公开样例是整理过的阅读版。原始行情、个人配置和私有报告不会随公开仓库分发。想生成自己的同类报告，需要本地输入，或由行情工具重新获取资料。数据商修订、样本范围和规则版本都可能使结果不同。

## 可选操作 · 自己在 Windows 上运行

打开含 `Open.cmd` 的项目目录。在文件资源管理器的地址栏输入 `powershell` 并回车。按[命令行指南](command-line.md)确认 Python 3.14 或更高版本。示例可独立运行，无需启动工作台或安装 Codex 技能。以下输出使用 `local/recipes/`，与入门演示目录分开。

先运行一次准备命令。换新 PowerShell 窗口时重新运行这一小段。

~~~powershell
$S = "zettaranc-research/scripts"
$D = "zettaranc-research/data"
$R = "local/recipes"
New-Item -ItemType Directory -Force -Path $R | Out-Null
python -B -X utf8 "$S/workflow.py" --version
~~~

最后一行应打印 `zettaranc-research` 和当前版本。下文的 `$S`、`$D`、`$R` 分别代表脚本、示例数据和本地工作目录。若 Python 不可用，先看[安装指南](getting-started.md)。重跑整个示例时可把 `$R` 改成 `"local/recipes-02"`，保留此前结果。

### 1. 五个交易日的完整演示 · 离线

~~~powershell
python -B -X utf8 "$S/workflow.py" demo --out "$R/five-days"
~~~

生成七份报告。把下列路径输入文件资源管理器时，`$R` 对应根目录下的 `local/recipes`。

|路径|如何核对|
|---|---|
|`five-days/2026-06-08/report.md`|看 SIM.US 的第一条 B1 及其防线|
|`five-days/2026-06-10/report.md`|看哪些标的推进到 B3，哪些在破位后出现 SB1 或超级B1|
|`five-days/2026-06-11/report.md`|对照上一日的防线，核对首次失效|
|`five-days/2026-06-12/report.md`|看模拟现金、股数与账单是否一致|
|`five-days/week-2026-06-12/report.md`|检查本周推进、失效与人工核查项目|
|`five-days/month-2026-06-12/report.md`|查看截至 12 日的记录。这里只包含实际生成的五天|

若只需要一份当日日报，用下面这条命令。它读取固定的教学股票池，未接入五天演示里的全部额外路径、案例与分账。

~~~powershell
python -B -X utf8 "$S/workflow.py" run --config "$D/workflow.json" --as-of 2026-06-10 --offline --out "$R/one-day"
~~~

### 2. 单股、同一证券的历史近邻与规则比较

**有本地日线时**，可先用模拟文件练习。结果直接打印在窗口。`--compare` 只比较当前截面的六套口径，`--replay 5` 展示最近五根的变化。

~~~powershell
python -B -X utf8 "$S/analyze.py" "$D/synthetic.csv" --as-of 2026-06-12 --source 模拟 --replay 5
~~~

[这份模拟日线](../zettaranc-research/data/synthetic.csv)较短，同一证券的历史近邻可能为空。使用自己的文件时，至少应有 `date,open,high,low,close,volume` 六列，日期升序。完整复盘需至少 91 根标的日线，若要检索有完整 20 根后续路径的同标的案例，建议保留更长历史。缺基准时市场判断会保留未知。

**允许联网时**，以下命令采集公开行情，并把单份报告写到 `single/report.md`。行情、快照和研究结果都只留在本地。固定日期用来演示历史回算，换成其他已结束的美股交易日即可用于日常复盘。

~~~powershell
python -B -X utf8 "$S/market.py" DRAM.US --as-of 2026-12-11 --basis split --sector SOXX.US --cache "$R/cache" --replay 5 --out "$R/single"
~~~

先查看 `single/audit.json` 的 `blocked` 和 `warnings`。若有阻断项，应先核查日期、缺行或样本长度。只有取得有效研究结果时才会有相应的近邻和 `replay.json`。同标的历史近邻自动列在报告中，不需要先建案例库。

**断网重放**时保持证券、基准、板块和价格口径一致，另选输出目录。

~~~powershell
python -B -X utf8 "$S/market.py" DRAM.US --as-of 2026-12-11 --basis split --sector SOXX.US --cache "$R/cache" --offline --replay 5 --out "$R/single-replay"
~~~

今天下载的旧行情可以用于回算。如果要检查当时已经能看到的资料，改用 `--strict --at 2026-12-11T23:00:00Z`，并另换输出目录。只有在该截点前采集且合格的本地快照才可使用。新下载的快照通常无法满足这一条件。

### 3. 跨证券历史案例 · 先看形态，再看后续

下面三条均离线。第一条建模拟库，第二条展示相似形态和独立对照，第三条返回其中一个案例的逐日路径。

~~~powershell
python -B -X utf8 "$S/casebook.py" demo --out "$R/demo.cases.json"
python -B -X utf8 "$S/analyze.py" "$D/synthetic.csv" --as-of 2026-06-10 --symbol DEMO.US --kind EQUITY --basis raw --source 模拟 --casebook "$R/demo.cases.json" --case-limit 2
python -B -X utf8 "$S/casebook.py" inspect "$R/demo.cases.json" --id fall --day 2024-06-12 --as-of 2024-07-10
~~~

试着把第三条的最后一个日期改为 2024-06-14。只应看到当时已经发生的两根后续日线。观察不足时，5、10、20 根回报留空。[跨证券案例手册](../zettaranc-research/references/casebook.md)还介绍了同代码复用、退市样本和独立窗口。

### 4. 用真实历史行情生成一组报告

本节以三只美股 ETF 为例。想做类似公开的多市场回算，可以按相同方法增加标的，或直接让 Codex 按[公开样例目录](../examples/reports/README.md)中的证券范围准备清单。具体代码、交易状态和价格口径须核实。不同市场、证券类型和价格口径分别比较。

**第一步，获取行情。** 以下三条会联网。`--fetch-only` 只做采集与检查，不输出买点判断。有可用导出文件时可跳过本步。

~~~powershell
python -B -X utf8 "$S/market.py" DRAM.US --as-of 2026-12-11 --basis split --sector SOXX.US --cache "$R/cache" --fetch-only --out "$R/dram"
python -B -X utf8 "$S/market.py" SMH.US --as-of 2026-12-11 --basis split --cache "$R/cache" --fetch-only --out "$R/smh"
python -B -X utf8 "$S/market.py" SOXX.US --as-of 2026-12-11 --basis split --cache "$R/cache" --fetch-only --out "$R/soxx"
~~~

**第二步，核对并建立清单。** 三个导出目录的 `audit.json` 中都应为 `"blocked": []`。若有阻断，先按提示核查。下面这段命令会在本地创建两个文件。若同名文件已存在，先换工作目录或直接复用已有文件。

~~~powershell
if ((Test-Path "$R/manifest.json") -or (Test-Path "$R/daily.json")) {
    throw "配置已存在，请使用新目录"
} else {
@'
[
  {"id":"fund-dram","export":"dram"},
  {"id":"fund-smh","export":"smh"},
  {"id":"fund-soxx","export":"soxx"}
]
'@ | Set-Content -LiteralPath "$R/manifest.json" -Encoding utf8
@'
{
  "manifest":"manifest.json",
  "pools":{"半导体基金":["fund-dram","fund-smh","fund-soxx"]},
  "casebook":"funds.cases.json"
}
'@ | Set-Content -LiteralPath "$R/daily.json" -Encoding utf8
}
~~~

`manifest.json` 说明每个稳定编号对应哪个行情目录。`daily.json` 说明本次看哪些编号及用哪个案例库。上述相对路径从各自配置文件所在目录开始计算。

**第三步，建库并回算。** 以下操作完全离线。第一条生成第二条需要的案例库。若第一条失败，请不要继续下一条。

~~~powershell
python -B -X utf8 "$S/casebook.py" build "$R/manifest.json" --out "$R/funds.cases.json"
python -B -X utf8 "$S/workflow.py" run --config "$R/daily.json" --as-of 2026-12-11 --offline --out "$R/history"
~~~

读 `history/2026-12-11/report.md`。如需单独保存带跨证券对照的 DRAM 报告，再运行下面这条。它使用第一步缓存的行情。

~~~powershell
python -B -X utf8 "$S/market.py" DRAM.US --as-of 2026-12-11 --basis split --sector SOXX.US --cache "$R/cache" --offline --casebook "$R/funds.cases.json" --independent-dates --out "$R/compare-dram"
~~~

查看 `compare-dram/report.md` 和 `compare-dram/cross-cases.json`。同一代码自动排除。三个 ETF 构成的演示范围很小，独立案例可能不足。

### 5. 多股票池跟踪与周月汇总

第 4 节适合固定样本。要持续更新同一股票池，可使用自动采集目标的模板。下例中的第一条复制公开配置，第二条允许联网。只需复制一次，之后复用自己的配置，避免覆盖调整过的股票池。

~~~powershell
if (-not (Test-Path "$R/us.json")) {
    Copy-Item -LiteralPath "$D/watchlists/us.json" -Destination "$R/us.json"
}
python -B -X utf8 "$S/workflow.py" run --config "$R/us.json" --as-of 2026-12-11 --live --out "$R/us-daily"
~~~

也可以复制[沪深模板](../zettaranc-research/data/watchlists/cn.json)或[香港模板](../zettaranc-research/data/watchlists/hk.json)，相应更换文件名和归档目录。模板中的 `targets` 定义证券，`pools` 按编号分组，`sectors` 提供名称。只有提供了独立的行业日线才能比较行业强弱。

后续按交易日顺序改变 `--as-of`，保持 `--out` 根目录不变。程序会读取该目录中较早的日报。要重做同一天，请另用一个归档目录。若同一天的报告已经存在且只想查看，直接打开即可。

~~~powershell
python -B -X utf8 "$S/workflow.py" summary --period week --as-of 2026-12-11 --out "$R/us-daily"
python -B -X utf8 "$S/workflow.py" summary --period month --as-of 2026-12-11 --out "$R/us-daily"
~~~

打开 `us-daily/week-2026-12-11/report.md` 和 `us-daily/month-2026-12-11/report.md`。只有一份日报就只会汇总一天。汇总依据本地每日归档，无法从公开版的单个 Markdown 文件恢复旧判断。若已有日报来自另一工作目录，将两条命令的 `--out` 都改为那份日报的归档根目录。

### 6. 战法量化研究

先运行完全离线的教学版，打开 `study-demo/report.md`。

~~~powershell
python -B -X utf8 "$S/study.py" demo --out "$R/study-demo"
~~~

若已完成第 4 节，可尝试用同一份真实行情清单做研究。先阅读[默认计划](../zettaranc-research/data/study-plan.json)，核对日期、持有期、费用和交易限制。若需改变计划，先把副本放在 `local/` 下，再将两条命令的 `--plan` 指向同一副本。

~~~powershell
python -B -X utf8 "$S/study.py" freeze "$R/manifest.json" --plan "$D/study-plan.json" --out "$R/plan.lock.json"
python -B -X utf8 "$S/study.py" run "$R/manifest.json" --plan "$D/study-plan.json" --lock "$R/plan.lock.json" --out "$R/study"
~~~

`freeze` 固定输入、规则、程序和计划，`run` 检查它们是否变化再计算。冻结以后的行情、程序升级或参数变化都可能使原来的记录无法复用。需要保留旧版本，在新文件名和新输出目录下另做研究。

打开 `study/report.md`，先看有效交易、涉及多少证券和年份，再看胜率、净期望与最差单笔回撤。`events.jsonl` 用于核查每次触发和排除理由。`statistics.json` 记录分组明细。若缺停牌等交易状态，结果会标明成交假设。不能用近邻或演示结果替代足量的样本外检验。具体门槛见[研究手册](../zettaranc-research/references/study.md)。

若后续想把研究结果接入日报，可在第 4 节的 `daily.json` 中增加 `"study":"study"`。研究结束日必须早于日报日期。因此以 12 月 11 日为终点的检验，需要等到下一次有更新行情的日报再接入。严格模式还要提供实际可见时刻。详情见[复盘工作流](../zettaranc-research/references/workflow.md)。

### 7. 底仓、动态仓与对账

~~~powershell
python -B -X utf8 "$S/portfolio.py" demo --out "$R/holdings-demo"
~~~

核对 `holdings-demo/portfolio.md` 的模拟数据。SIM.US 底仓 C1 合计盈利 87 美元，动态仓 T1 亏损 30.80 美元。全美元动态仓还包括其他证券，所以合计为亏损 17.60 美元。需要查看部分卖出后的现金变化时，读同目录 `portfolio.json` 中的 `journal`。

**换成自己的流水前**，先把姓名、账号、令牌等信息去掉。可以请 Codex 参照[模拟流水](../zettaranc-research/data/portfolio/ledger.json)和[模拟对账单](../zettaranc-research/data/portfolio/statement.json)核对字段，再放入 `local/holdings/`。示例数字不能混入自己的文件。每笔买入单独记录仓别，卖出按批次分配。

准备好实际文件后，从以下最少输入开始。第一条只核算流水，第二条额外核对同日账单和行情。请把日期改成自己的截止日。

~~~powershell
$H = "local/holdings"
python -B -X utf8 "$S/portfolio.py" review "$H/ledger.json" --as-of 2026-12-11 --out "$H/check-01"
python -B -X utf8 "$S/portfolio.py" review "$H/ledger.json" --as-of 2026-12-11 --manifest "$H/manifest.json" --statement "$H/statement.json" --out "$H/check-02"
~~~

行情清单须覆盖持仓，币种、数量与价格口径须对应。分账接受 `raw` 或 `split`。若未提供价格，市值与相关风险留空。未提供独立账单时只能核对账内关系。若现金或股数不符，先看差异，再检查漏单、费用、分红与结算日期。[分账手册](../zettaranc-research/references/portfolio.md)说明了哪些交易类型仍需另行处理。

### 8. 预览定时计划

下面命令模拟北京时间 2026 年 6 月 13 日 07:40，不会注册任务、联网或触发真实复盘。

~~~powershell
python -B -X utf8 "$S/schedule_review.py" "$D/schedule.json" --at 2026-06-13T07:40:00+08:00
~~~

找到 `preview` 为 `true` 的结果，`us-close` 应显示 `due`，目标为美国市场 6 月 12 日。若决定启用，先按[定时手册](../zettaranc-research/references/schedule.md)复制配置并核对缓存、时区、任务运行方式和联网开关。该计划负责复盘，不会升级项目、发布报告或下单。

## 常见问题

|现象|下一步|
|---|---|
|找不到脚本，或提示 `$S` 对应路径无效|确认当前目录有 `Open.cmd` 和 `zettaranc-research`，在同一个窗口重做准备命令|
|同一天报告已存在|查看原件，想重算就另用输出目录。不要直接修改归档 JSON|
|没有合格的本地快照|核对证券、行业基准、口径、日期和缓存目录。严格研究缺当时快照时保留缺口|
|报告只有数据检查，没有买点|先查 `audit.json` 的 `blocked`，或日报 `report.json` 的 `failures`。确认是否仅运行了 `--fetch-only`|
|没有行业数据或双线|分别补同市场行业日线、已核实的指标和可见时间。不能把未知填成零|
|周报或月报找不到日报|`--out` 应指向每日日期目录的上一级，检查截止日和日报版本|
|旧报告无法通过校验|保留原件和原程序。用当前程序在另一个目录按日期顺序重放|
|得分很低，或没有研究结论|先看可用权重与缺项，再看样本是否达到验证门槛。覆盖不足时不强行排名|

`workflow.py` 返回 0 代表已生成，1 代表已保存但有受阻项目，2 代表配置或运行错误，3 代表已有归档。`portfolio.py` 的返回值 1 专指对账差异。遇到错误时，可以把已脱敏的错误文字交给 Codex，要求它先定位原因并保留旧报告。
