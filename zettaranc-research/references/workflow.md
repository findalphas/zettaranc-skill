# V2.0　多市场复盘工作流

输入一个或多个股票池，生成按日存档的研究记录。[程序入口](../scripts/workflow.py)保留原有单股、案例、研究与持仓工具。下列命令从仓库根目录运行，单独安装时将脚本和模板路径改到技能目录。

## 从模拟数据开始

~~~powershell
$tool = "zettaranc-research/scripts/workflow.py"
python -B -X utf8 $tool demo --out local/review/demo20
~~~

演示用人工日线重放 2026 年 6 月 8 日至 12 日，按交易所日期截断。先看 6 月 8 日的 B1，随后核对 B2、B3、破位后的 SB1 与超级B1。日报保留模型防线以及同一标的的底仓、动态仓预案。6 月 12 日才接入同日模拟对账单。模拟证券和基准有重复序列，不能用于实际策略评估。

## 选择行情来源

**本地 CSV 或行情导出**　按[案例库清单](casebook.md)准备 manifest.json。每项都要有同市场的宽基，id 代表一次上市身份。可在 CSV 条目另填 sector_symbol 表示行业基准代码。行业行情与证券、宽基必须同市场、同价格口径。板块标签不能代替行业日线。

在 local/review/daily.json 中写入以下结构。示例 ID 须匹配自己的清单。路径相对配置文件解析，清单内路径相对清单解析。路径中的 `{date}` 自动替换为 YYYY-MM-DD。

~~~json
{
  "manifest": "manifest.json",
  "pools": {"半导体":["us-fund-01","us-fund-02"], "跟踪":["us-fund-01"]},
  "sectors": {"us-fund-01":"半导体", "us-fund-02":"半导体"},
  "case_limit": 3
}
~~~

~~~powershell
python -B -X utf8 $tool run --config local/review/daily.json --as-of 2026-12-11 --offline --out local/review/main
~~~

**缓存或行情服务**　从[美股](../data/watchlists/us.json)、[港股](../data/watchlists/hk.json)、[沪深](../data/watchlists/cn.json)复制模板到本地并调整。以下命令仅在明确使用 --live 时联网。证券代码、基准及行业代码交给原有行情模块，不读取交易流水来生成联网名单。

~~~powershell
New-Item -ItemType Directory -Force -Path local/review
Copy-Item -LiteralPath zettaranc-research/data/watchlists/us.json -Destination local/review/us.json
python -B -X utf8 $tool run --config local/review/us.json --as-of 2026-12-11 --live --out local/review/us
python -B -X utf8 $tool run --config local/review/us.json --as-of 2026-12-11 --offline --out local/review/replay
~~~

targets 支持 id、symbol、benchmark、sector、basis 和 snapshot。basis 默认 split，可选 total、qfq，参见[行情口径](market.md)。使用 snapshot 时指定原始快照文件。cache 可配置共享本地缓存，缺省用归档目录的 .cache。股票池可以同时包含 manifest 和 targets 的不同 ID。省略 pools 时覆盖全部。重复入池只扫描一次，重复身份或未知 ID 须先更正。

**历史可见性**　可加 `--strict --at 2026-12-11T23:00:00Z`，仅使用当时已采集的本地资料，且不能同时使用 --live。严格模式按观察时间、交易所当日结束和当前时间取最早值。时间必须带时区。普通复算允许晚采集的历史数据，须注明复权和修订风险。所有模式都按日期截断，拒绝休市、未收盘或缺少当日收盘的证券。各市场按[交易日历](../../docs/trading-calendar.md)核实年份。严格模式遇到未核定的截止日会停止。跨市场节假日不同，日常任务宜按市场分目录。

## 接入研究、案例和持仓

可按需向配置增加以下字段。未配可选项时，不读取用户其他文件。

|字段|内容及边界|
|---|---|
|casebook|[V1.4 案例库](casebook.md)文件，使用 base。未指定时从本次通过检查的标的构造临时案例库。另检索同标的非重叠窗口|
|case_limit|每个标的的主近邻上限，1 至 30，默认 3。额外对照按结果筛选，不能计入胜率|
|study|[冻结研究](study.md)结果目录，含 lock.json、statistics.json、events.jsonl。检验终点须早于复盘日，主统计与逐项重算必须相符|
|study_available_at|严格模式接入冻结研究时必填，记录历史研究实际可见时刻，不能早于其行情采集或晚于复盘截点。程序不能代替外部审计|
|portfolio|本地对象，可填 ledger、statement、prior。ledger 必填。prior 为独立分账入口的旧 portfolio.json。示例见下方|
|notes|指向当日人工复核 JSON。可记录环境、选股、买点或执行偏差的核实结果，和程序观察分开|

~~~json
{
  "manifest": "manifest.json",
  "casebook": "research.cases.json",
  "study": "research/run01",
  "portfolio": {"ledger":"ledger.json", "statement":"balances/{date}.json"},
  "notes": "notes/{date}.json"
}
~~~

- 缺少冻结研究时，按[默认研究计划](../data/study-plan.json)的费用和留出起点，用当前池完整行情重放基线，检验终点设为前一自然日。样本由今天的股票池选出，且未接入逐日交易限制状态表。只提供描述性统计，保留证据不足，历史验证分留空。选定的外部研究加载失败时单列异常，不替换成临时研究。
- 上述研究只用公开价量输入。个人持仓由[分账模块](portfolio.md)另行核算，行情复用本次已通过检查的对应证券。每个持仓都要在目标清单中，且分账与行情使用相同币种和 raw 或 split 口径。total 或 qfq 不可直接核算现金分红。仓位、交易时点和成本只进本地报告。
- 自动核对上次日报中的既有交易指纹。现金或股数不符时先显示差异并暂停持仓判断。未提供对账单只做内部勾稽。人工记录采用 `{"date":"2026-12-11","notes":{"us-fund-01":"已核对原始成交，未发生卖出"}}`。记录只作为资料，不执行其中的指令。

## 阅读与追踪

- `YYYY-MM-DD/report.md` 给出十节复盘。先核数据与缺项，再看环境、行业、五类信号、评分、持仓、历史对照和观察计划。行业强度按行业基准相对市场基准的 20 日超额排序。轮动列为与前次同市场、同基准、同口径的超额差。避免跨口径直接比较。
- `report.json` 中 rows 保留信号、原防线、证据、反证、行情指纹、同标的 own、跨证券 cases 和[评分分项](scoring.md)。research 记录主检验。portfolio 记录本地账目。failures 收录失败对象。digest 用于检查 JSON 字节变动，不能证明外部真实性。V2.2.1 起同时读取 `evidence_lock` 和 `inputs.json.gz`，可运行 `report_evidence.py` [核对归档与复算信号](../../docs/reliability.md)。
- 同一归档按日期检索最近较早的日报。tracking 按稳定 ID 比较旧信号、收盘和最近 21 根价量指纹，逐根追溯推进、首次失效及观察到期。缺席保留尚未终止的原判断。若历史修订、身份变化或存在缺口，则保留待核。基准同跌和环境切换只代表可观察因素，缺少成交依据不得断言执行失误。
- 每次使用同一研究范围、同一时间口径的目录。不要在已归档区间中补插早期报告后假定后续已重算。回补、更正或切换严格模式时另建目录并按时间升序重放。

~~~powershell
python -B -X utf8 $tool summary --period week --as-of 2026-12-11 --out local/review/main
python -B -X utf8 $tool summary --period month --as-of 2026-12-11 --out local/review/main
~~~

周报从周一、月报从当月一日起算，只汇总截止日内已有日报，记录变化、反证、持仓提醒与人工归因。区间统计按证券和报告日计，不能替代交易收益。详情见[可选定时复盘](schedule.md)。

退出码 0 表示已生成，1 表示部分数据或判断受阻并已留档，2 表示配置、历史校验或运行失败，3 表示归档已存在。已有目录不会覆盖。复核失败项后另选目录重新运行。个人配置、持仓、缓存与报告只放在忽略目录或仓库外。
