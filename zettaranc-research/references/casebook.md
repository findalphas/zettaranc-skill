# 跨证券案例库

研究胜率时，将本页的行情清单交给[量化研究入口](study.md)。其中每个标的均需提供市场基准。案例库的检索结果只用于解释形态。

从同标的近邻扩展到同市场、同类型、同价格口径的其他标的。先比较观察日的形态，再看当时以后实际发生了什么。所有命令在项目根目录执行，使用 Python 3.14 或更高版本。

V2.16.5 使用案例库格式 `1.4.1`。旧的 `1.4.0` 库包含按旧量价边界生成的逐日特征，不能直接查询或增量合并。请保留原件，用原始清单和日线执行下文的建库命令，指定未使用过的输出文件，再更新查询路径。缺少原输入时，使用原版查看旧结论。

开启 `--independent-dates` 时，每个候选的区间只延伸到观察日内可见的最后一根日线，最多取结果窗口规定的根数。中间缺日时不向后借用未来行情。严格查询仍会核对资料在当时是否已经取得。

## 三步复现

~~~powershell
python -B -X utf8 zettaranc-research/scripts/casebook.py demo --out local/cases/demo.cases.json
python -B -X utf8 zettaranc-research/scripts/analyze.py zettaranc-research/data/synthetic.csv --as-of 2026-06-10 --symbol DEMO.US --kind EQUITY --basis raw --source 模拟 --casebook local/cases/demo.cases.json --case-limit 2
python -B -X utf8 zettaranc-research/scripts/casebook.py inspect local/cases/demo.cases.json --id fall --day 2024-06-12 --as-of 2024-06-14
~~~

第一步从[模拟日线](../data/synthetic.csv)生成 7 个模拟身份和 325 个可检索截面。名称、代码、交易日、量价和退市事件均属教学构造。第二步得到两个主近邻和可用对照。第三步只展开观察日之后的两根日线。把最后一个日期换成 2024-07-10，可看完整 20 根路径。

|模拟身份|观察日能看到什么|以后发生什么|要防止的误读|
|---|---|---|---|
|rise 和 fall|2024-06-12 同为 B3，特征距离为零|随后 20 根分别上涨和下跌|相似度不能当成胜率|
|old|2022-06-13 处于 B3，随后只有两根记录|2022-06-15 模拟退市，5、10、20 根变化均缺失|不能把退市日后的变化填成零或直接抹掉失败|
|new|2025 年复用 old 的代码|使用独立生命周期与日线|不能把旧主体的最后价格当成新主体的前收|
|quiet|没有在途序列|保留无信号的观察日|不能只留触发成功的图形|

## 用自己的数据建库

先用[行情工具](market.md)导出两个以上标的。每个 --out 都要使用新目录。以下代码为使用示例，按实际可用交易日调整截止日。命令中的联网操作只有 market.py。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/market.py SMH.US --as-of 2026-12-11 --fetch-only --out local/cases/smh
python -B -X utf8 zettaranc-research/scripts/market.py SOXX.US --as-of 2026-12-11 --fetch-only --out local/cases/soxx
~~~

在 local/cases/manifest.json 写入清单。路径相对清单所在目录解析。材料只从本地文件读取。稳定 ID 由维护者分配，须代表同一证券的一次上市生命周期。请用发行人、证券类别、市场和生效日复核，勿复用旧 ID。

~~~json
[
  {"id":"us-fund-01","export":"smh"},
  {"id":"us-fund-02","export":"soxx"}
]
~~~

~~~powershell
python -B -X utf8 zettaranc-research/scripts/casebook.py build local/cases/manifest.json --out local/cases/research.cases.json
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-11 --casebook local/cases/research.cases.json --independent-dates --out local/reports/dram
~~~

market.py 自动传递身份与价格口径，--out 额外写出 cross-cases.json。--offline 只用本机行情。--strict 同时要求查询对象与候选数据快照在截止时刻已采集。若主行情检查被阻断，先复核数据。切勿为了增加样本而跳过阻断。ETF 之间也存在不同持仓、币种敞口及杠杆，真实类比须再查同类属性。

### CSV 与增量

也可以直接提供日线清单。以下日期和退市事件为字段示例。

~~~json
[
  {
    "id":"demo-old-01","symbol":"DEMO.US","kind":"EQUITY","currency":"USD",
    "basis":"raw","source":"模拟存档","stock":"demo.csv","market":"index.csv",
    "benchmark":"SPY.US","observed_at":"2025-02-28T23:00:00Z","delisted":"2025-02-28"
  }
]
~~~

- 标的至少 91 根。market、benchmark 可同时省略，sector 可选。有基准时要求同市场，日线按实际交易行对齐。基准缺失时环境未知、超额为空。辅助列与 observed_on 见[结构手册](comparison.md)。无法验证用户自报的来源、代码和日期。
- kind 取 EQUITY 或 ETF。basis 取 raw、split、total 或 qfq。手动分析需给 --symbol、--kind、--basis，沪深另加 --mode cn。--case-at 接受带时区时间，只限制案例库采集时间，用户另须确认查询 CSV 的可见性。默认模式允许回算，晚采集或后复权数据可能包含后来修订。资料的实际采集时刻须如实填写。
- 同代码的两次上市需要不同 ID，前一个必须标记 delisted 且早于下一个首日。已退市身份保留。名称相同的不同证券各自建档。查询时排除同代码的所有身份，可再加 --exclude-id 排除别名。代码更换、合并、拆分、不同上市地之间的映射需要人工预处理。
- 增量使用 `casebook.py build local/cases/delta.json --prior local/cases/research.cases.json --out local/cases/next.cases.json`。新 ID 追加，已存在的 ID 只接受更晚、覆盖原日期范围的完整快照。已知退市日不能删除。相同输入重复执行不增加记录。保留旧库核查修订和历史可见性。更换 --profile 必须独立建库。旧行情导出没有 CSV 指纹时只能核对日期和根数，当前导出还会校验文件字节。
- 每个库保存一份规则版本、证券来源、采集时刻、输入指纹和逐日状态。查询输出 book_sha256 便于固定版本。文件校验用于检测意外更改，不能鉴别数据商是否可靠。只读取可信清单。个人路径、外部行情、持仓报告和生成库应放在 local 下，禁止公开提交。

## 选样方法和限制

1. 只用同一地区、证券类别、价格口径与规则分支。排除本人查询代码及观察日当天和之后的候选。已有基准却近 21 个交易日不齐、J 缺失的候选不入选。缺行业或可比基准应降级。未按产业、规模、持仓重合度或经济周期自动筛选。
2. 用 5 根变化、20 根变化、20 日均线乖离、距前高回撤、J 值、量比的绝对差分别除以 5、12、6、8、30、0.7。各项最多取 3 后求均值。阶段、环境、在途步骤不同分别加 0.25、0.25、0.35。距离越小代表这些特征越相似。权重为研究假设。距离相同以 ID、日期排序。额外展示最大的标准化差项。后续变化不参与距离计算。
3. --case-limit 默认 5，范围 1 至 30。第一轮优先不同证券，第二轮补足独立区间。窗口从锚点到后 20 根或可见末日，含两端。同一 ID 的入选窗口不得相交。--independent-dates 进一步排除不同证券之间的日期重叠。日期不重叠也不能保证统计独立。
4. 主近邻选定后，按可用性另找退市截尾、信号失效、在途信号后上涨、未触发和后续下跌对照。每个窗口最多占一个位置。观察日已有信号才跟踪原序列，其第一次失效或到期封存，随后再入另记。没有在途信号且无终止事件才标未触发。后续上涨不等同于信号有效。对照按结果挑选，不能并入胜率样本。
5. JSON 的 state 记录原始行情特征、阶段、环境、事件和通过条件，difference 列差异，outcome.path 给出逐日相对起始收盘变化、阶段与步骤。returns 为 5、10、20 根收盘相对变化，max_change 与 min_change 以起始收盘为分母，均为百分数。excess20 仅在基准可比时计算。缺期数填 null。退市截尾仅在截止日已到登记退市日后显示。没有终值时无法估算清算损失。
6. 所有案例只作形态复核。窗口按实际有价量的交易行计数，停牌可能延长自然时间。未计成交限制、手续费、滑点或资金曲线。缺失退市数据、存续样本偏差和回填风险仍需审查。分期与样本外检验见[量化研究](study.md)。
