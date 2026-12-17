# V2.16.5 维护验收与边界

2026 年 12 月 17 日 · [使用入口](../README.md) · [综合研究分步练习](decision.md) · [复核练习](practice.md) · [发布原件](history/README.md) · [维护范围](../ROADMAP.md)

本版沿用 Python 3.14 环境，在 V2.16.4 的 1,784 项自动测试上增加 59 项。下表使用教学或合成输入，旧版校准、历史样本和预登记规则按原条件保留。通过这些检查不能说明策略未来能盈利。

## 本次修复的十项问题

相同的经济事实应得到一致判断，观察日之后才知道的状态不得影响当天结果。每项都以 V2.16.4 反例为起点，同时检查正常输入、相邻边界和旧记录。

|序号|核验目标与预期结果|测试入口|
|---|---|---|
|1|只有 SEC 补录显示单季亏损 2 亿，缺同期收入和可用累计时，暂停估值，显示缺项，新增为零。单季与累计一致时不重复相加。冲突、修订、币种和普通股归属分别核对。|[公司研究](../zettaranc-research/scripts/test_company_research.py) · [独立核对](../tools/check_company.py)|
|2|行业全空和部分填“未分类”时，四只教学股票均为每只 900 股。同行业上限 40%，不能因占位词不同增至每只 1,900 股。|[账户一致性](../zettaranc-research/scripts/test_account_consistency.py)|
|3|省略判断的价格口径时，同一证券仍不能混用 raw 和 split。同批、跨批、补录、基准和关联均需核对。无声明只能提示人工确认。|[模拟账本](../zettaranc-research/scripts/test_paper.py) · [日线](../zettaranc-research/scripts/test_quote_identity.py)|
|4|固定止损的替代方案按 12 买入，收盘 11.40 恰好下跌 5%，次开 11.40 退出，零费用时结果为 −5%。另验两侧和小数止损。|[战法检验](../zettaranc-research/scripts/test_study.py)|
|5|其余条件相同时，开盘 11，收盘 11.329、11.33 均通过 B3 的 3% 实体上限，11.331 超限。另验 B2、成交量、影线和失效条件。|[量价规则](../zettaranc-research/scripts/test_review.py)|
|6|1.126 × 10 和 1 × 11.26 均与收盘 11.26 相等。其余条件满足时同为入选、177 股。月均收入和每股收益为循环小数时也从原金额复算。|[综合判断](../zettaranc-research/scripts/test_decision_policy.py) · [季度外推](../zettaranc-research/scripts/test_company_research.py)|
|7|截至 6 月 10 日，给最后有效日为 5 月 20 日的候选追加 6 月 11 日行情，独立日期筛选应仍返回两例。另测日报、组合和研究清单中未来的交易状态。|[案例库](../zettaranc-research/scripts/test_casebook.py) · [日报](../zettaranc-research/scripts/test_workflow.py)|
|8|已知判断日收盘停牌时，两种账户均不据此安排新增。对照组正常收盘可成交 400 股。此前已执行的开盘交易和旧成交仍保留。|[连续账户](../zettaranc-research/scripts/test_simulation_account.py)|
|9|标的、基准或行业任一明确为非沪深证券时，拒绝命令行 `--mode cn`。通用模式仍可用，沪深对照组仍启用相应指标。|[行情身份](../zettaranc-research/scripts/test_quote_identity.py)|
|10|仅收盘停牌的持仓受阻市值仍为 3,760。相应区间计入停牌窗口，空仓对照不增加。|[账户一致性](../zettaranc-research/scripts/test_account_consistency.py) · [旧账排查](../zettaranc-research/scripts/test_upgrade_accounts.py)|

原判和复算结果分开保留。升级后的操作见[迁移指南](upgrading.md)和[旧记录排查](research-records.md#upgrade-check)。以下各轮的数字仅描述当时的实验。

## V2.16.4 收官前的八类反例

下表按相同原因合并不同入口。先在 V2.16.3 或修复前的隔离副本重现，再用随版测试复核。所有盈亏和股数仅供检验程序。历史收益没有因修复而重写。

|检查|V2.16.4 验收条件|测试|
|---|---|---|
|证券代码冲突|教学快照正常五日净超额约 −4.36 个百分点。只把基准末行改为 OTHER.US 及其他价格时应拒绝，不再显示错误的 +5.58。行业、拓展市场、命令行及账本入口也须核对。|[行情身份](../zettaranc-research/scripts/test_quote_identity.py)|
|量价与盈利背离|均价 −50%、出货 +15%、库存下降，收入推算 −42.5%。缺基期 EPS 时补一句解释仍不能通过。2 与 1.9999999999999996 视为持平，真实下降另测。|[盈利](../zettaranc-research/scripts/test_research_limits.py)|
|首份回执异常|先拒绝后入选，首份回执为空、丢失、错配或时间并列时不得自行改选。能辨认归属时按组隔离。只剩有效编号、无法判断归属时，暂停未封存的首份选择。|[首份判断](../zettaranc-research/scripts/test_first_evidence.py)|
|收盘停牌|开盘 10 买入 400 股，收盘停牌，标记 9.40 低于防线 9.50。次日开 9.60 收 9.00。零费用时两种账本均持 400 股、净值 9,600。首日收盘正常则均清仓、净值 9,840。|[跨账本](../zettaranc-research/scripts/test_account_consistency.py)|
|混合年份|自备 2027 年表后只追加 2028 年可保留首份判断。若同时夹带未覆盖的 2024 年，应拒绝整批，原排期不动。|[日历](../zettaranc-research/scripts/test_first_evidence.py)|
|整手临界值|净值 10,000、价差 0.16、每手 100、零费用。风险百分比依次 0.1599、0.16、0.1601，新增应为 0、100、100 股。费用、旧仓、单股上限及独立命令另测。|[个人额度](../zettaranc-research/scripts/test_research_limits.py)|
|分批补入|收盘被拒后，次日同批与分批补入开 100、收 120 的有效日线，都只计一次旁观，毛变化 +20%，不计入成交损益。|[旁观](../zettaranc-research/scripts/test_account_consistency.py)|
|无效信号|手填通过也不能用「资料不足」「无信号」「待核」模拟成交。核对各引擎全称、显式自定义条件、各名称对应的失效及观察到期理由和跨版本关联。|[信号及旧账](../zettaranc-research/scripts/test_account_consistency.py)|

复核分两轮。第一轮从各入口独立构造正常、错码、缺项、损坏及临界值输入。第二轮从干净副本复走工作台、命令行与升级路径，对照新旧结论、封存证据和异常提示。若修复改变核心判断，重新执行两轮。真实首次使用者和独立研究者的反馈单独记录。

## 上一轮修复的回归用例

|场景|应观察到的结果|回归入口|
|---|---|---|
|季报已有亏损而未给营收|保留利润、核对累计。无法补齐时暂停估值，综合研究不能新增。独立检查拒绝新版规则降级。|[公司](../zettaranc-research/scripts/test_company_research.py) · [复算](../tools/test_company_checks.py)|
|原判断为无、未知或无买点|两本账均不得据此模拟新增，连续账户只留观察。|[关联](../zettaranc-research/scripts/test_simulation_risk.py)|
|成交量为数字 0 或字符串 0|都按停牌。别名、状态冲突和非法数值拒绝整批。|[行情](../zettaranc-research/scripts/test_paper.py)|
|市场基准文件未填代码或文件内身份冲突|先拒绝，再核对只给标的仍能研究。|[输入](../zettaranc-research/scripts/test_dossier.py)|
|保存后仅追加未来年表|原有完整入选和拒绝都优先于后存快照。无法核实年表来源或旧排期时拒绝。|[前瞻](../zettaranc-research/scripts/test_prospect_calendar.py)|
|均价或库存持平、均价归零、出货未抵消降价|不得误判降价去库。有效降价去库仍须解释收入下行而盈利未降的假设。|[综合研究](../zettaranc-research/scripts/test_decision_policy.py)|
|一手风险恰好等于预算|收盘计划与次日成交都按精确金额取整，分别检查刚好够、稍少、稍多。|[账户风险](../zettaranc-research/scripts/test_simulation_risk.py)|
|同一秒中的不同入库和采纳记录|按时刻回看保留原始精度，整秒不得包含晚到的微秒批次。|[质量](../zettaranc-research/scripts/test_quality.py) · 知识更新 `tools/test_desk_library.py`|
|B1 触线|量价继续记录形态，综合入场拒绝。按时触线与补录分开统计。|[触线](../zettaranc-research/scripts/test_decision_policy.py)|
|旧报告、旧计划和旧账排查|只输出待核线索，损坏记录明确提示。原目录与文件内容不变。|[报告](../zettaranc-research/scripts/test_upgrade_review.py) · [账本](../zettaranc-research/scripts/test_upgrade_accounts.py)|

本次只读排查见[操作步骤](research-records.md#upgrade-check)。旧账无法证明当时成交量的，要回查已留存的行情。历史缺项不会自动补成当时可见数据。

## 一、原来的八个问题逐项核对

下表涉及的股数、风险金额、估值和跨年年表均来自构造案例。100% 现金转化门槛、5% 股数差异提示和 20% 受阻压力为项目假设，不能当作讲者原话或通用市场规则。

|复核问题|修正后应得到的结果|回归依据|
|---|---|---|
|手录和公司批次在 90% 时给出不同股数|两条路径均要求经营现金流覆盖利润至少 100%。相同预算与其余条件下，90% 均为 0 股，100% 均为 177 股。另测 79%、80%、99%、101% 和缺失。|[研究条件](../zettaranc-research/scripts/test_decision_policy.py)|
|已跌破防线又卖不出的持仓在标准模拟中释放预算|市值 3,240，压力风险 648。标准模拟与连续账户都保留风险，下一只股票新增均为 0 股。解除受阻后按实际成交更新。|[两本账](../zettaranc-research/scripts/test_simulation_risk.py)|
|已知开盘受阻时先买入再发现风险超限|预算 500，开盘价 9。严格模式拒绝新增，普通模式最多 200 股，占用 360，剩余 140。收盘后才知道的状态不改变上午成交。|[开盘与收盘](../zettaranc-research/scripts/test_simulation_risk.py)|
|补充跨年日历后排期正确，收盘却被截断|沪深、韩国模拟补表覆盖排期、收盘可用时刻、日线衔接与到期日。计划内研究快照沿用本计划年表，其他计划不受影响。|[计划与年表](../zettaranc-research/scripts/test_prospect_calendar.py)|
|基准晚到时提前封成缺项|自动登记等待标的与基准，截止前资料齐全可重试。保留有意确认缺项和逾期补录，原件不可覆盖。|[登记与等待](../zettaranc-research/scripts/test_prospect_calendar.py)|
|迟到的周六记录或整天缺行情改变窗口|用独立交易日历定窗。不可见的异常行不改变观察日和交易，整日缺失会提示缺口，不能偷偷改用次日价格。|[历史窗口](../zettaranc-research/scripts/test_selection_controls.py)|
|增加一个过早批次反而无法补录|先检查有无目标日，再选满足条件的批次。11 月 27 日的旧批次不挡住可还原 11 月 30 日的后续资料。补录仍单列，晚到财报不倒填。|[补录批次](../zettaranc-research/scripts/test_prospect_calendar.py)|
|年末股数与稀释加权股数差一倍却未提醒|差异超过 5% 要求复核。利润 9,200 万、15 倍时，4,000 万与 8,000 万股对应 34.50 与 17.25。并列敏感性，暂停新增，保留两种分母的原意。|[股数检验](../zettaranc-research/scripts/test_decision_policy.py) · [独立核算](../tools/check_company.py)|

### 一并覆盖的 11 个判断边界

以下场景仍参加当前离线验收。涉及相同风险的条目分别验证单个账户中的行为和不同入口之间的一致性。

|原场景|修复后的行为|自动检查|
|---|---|---|
|总额度 200，已有风险 100，开盘 120，防线 95|关联后仍不得超过 4 股，股数、金额、已有占用和费用共同约束|[账户](../zettaranc-research/scripts/test_simulation_account.py)|
|400 股跌至 8.1，触线后连续无法卖出|保留受阻市值 3,240，按演练 20% 压力计 648。严格模式冻结新增，不把风险记为零|[账户](../zettaranc-research/scripts/test_simulation_account.py)|
|原始价参照一拆二|核实拆股后，纯现金对这一平价参照超额为 0。未核资料可能暂停比较|[参照与行动](simulation-account.md)|
|合股后原卖单不足一手|重新检查现股、交易单位、部分卖出和清仓例外，不按旧股数直接成交|[账户](../zettaranc-research/scripts/test_simulation_account.py)|
|4% 净利率被默认值替换|演练基准估值保持 17.01 美元。原件指纹和参数须一致，日期变化另出收盘版|[跨页验证](../zettaranc-research/scripts/test_research_report.py)|
|旧年报推算的目标年已经结束|保留财报和原因，停止当前估值与差距计算|[公司](../zettaranc-research/scripts/test_company_research.py)|
|年报 4,000 万股，季末变 8,000 万股|区分期末和加权股数，无法解释的变化不直接替换分母或继续估值|[公司](../tools/test_company_checks.py)|
|普通股归属利润仅占总净利一半|用可核实的普通股利润与相应分母。冲突时停算，不把 1.15 推成 2.30|[复算](../tools/check_company.py)|
|预期 EPS 从 +0.50 变为 −0.50|保留由盈转亏及绝对变动 −1.00，停报易误读的百分比|[公司](company-research.md)|
|过期 DDR4 数据用于 HBM 或 NAND|检查品类、规格、单位和时效，冲突或过期不判断当期阶段|[存储](../zettaranc-research/scripts/test_memory_cycles.py)|
|基金旧持仓有 13 个映射，表单只显示 11 个|随资料日重建表单，包括 2337.TW 和 8299.TWO。覆盖、未映射、净敞口和杠杆独立|[存储](memory.md)|

## 二、研究理由能否跟到结果

- **先区分用途。** 默认动态观察保留原有量价入口。选择综合研究后，把供需、竞争优势和出处、盈利与现金转化、估值、反面材料、市场与行业、当日信号和防线逐项列出。报告区分入选、拒绝、缺项及个人预算限制。缺少依据时不能借专题或相似案例自动放行。
- **一份判断贯穿三处。** [研究条件](../zettaranc-research/scripts/decision_policy.py)、[历史复判](../zettaranc-research/scripts/decision_history.py)和[前瞻计划](prospective-study.md)核对方法、原件、首份完整回执及行情批次。不能用后来更合意的资料替换已登记判断。改用其他价格或费用只能另作比较。本机回执可以核对一致性，无法独立证明真实签发时刻。
- **保留反例。** 教学 AAA.US 在 2026 年 11 月 13 日通过综合筛选，按 20 基点双边总成本，11 月 16 日开盘至 20 日收盘相对基准约为 −4.36 个百分点。用同一组参数核对历史与计划结果。这个负例说明入选与盈利应分开记录。
- **保留旧实验。** 用[上一版封存的教学计划](../zettaranc-research/scripts/fixtures/legacy-prospect.json)验证旧窗口可按原条件手动追踪。新登记须另建计划。旧账继续按签发时规则读取，不用新算法覆盖旧结果。独立[六地预登记](forward-study.md)仍为 30 只证券和 6 个基准，摘要为 `f105aa9d544eba94f128eaeca453fe83113796a539bfb113bbe26e761ce49546`。

## 三、用已有公开资料核对

|检查范围|核对结果|能说明什么|
|---|---|---|
|公司批次|33 个证券的 43 份批次均能重开。每个证券只取最新一份，11 家可估值，21 家暂停，另有 1 只基金。|保留资料迟到、股数和会计期间问题。估值可算不等于可以新增。基金另看[成分与互换](memory.md)。|
|美国、深市、沪市、台湾各两段|从既有历史缓存重算后，与[原版结果](../zettaranc-research/data/selection-timing.json)逐项比较。原有可比字段无变动，新增证据单放在[补充档案](../zettaranc-research/data/selection-controls.json)。|原结果没有需要改写的交易。此次为同源复算，未重新抓取全部上游数据。|
|可比较的样本|674,236 个候选证券日中 264,685 个能判断筛选结果。八段中 A 至 D 四本净值都完整的有 0 段。D 到期 144 笔，计价 123 笔。B2、B3 分别只计价 4、2 笔。|不可将未知填成零收益，也不能给四组作完整绩效排名。|
|持现和初始风险|美国后段剔除 197 个无可比对象的起点后，交互增量从 −0.406 变为 −0.736 个百分点。H 组到期 34 笔中配到同行的有 31 笔，集中在 25 个市场日。|四个有配对的时段差值均为负。新增[持现与风险对照](selection-timing.md)属于事后分析，仍不足以证明稳定改善。|

## 四、怎样复核本次发布

1. 使用 Python 3.14 或更高版本，在干净的项目根目录运行 `python -B -X utf8 verify.py`。V2.16.5 共 **100 组、1,843 项**，覆盖源码迁移、工作台资源、阅读页、历史报告、冻结实验、时间精度、交易日与前瞻结算。默认验收不要求个人缓存。
2. 在独立副本运行 `python -B -X utf8 start.py --no-install` 和 `python -B -X utf8 start.py --no-install --check`。另在保留 V2.16.4 演示资料的副本里升级，核对两个版本各五份日报、一份周报和一份月报。新旧输出分别存放，旧原件的摘要应保持不变。程序环境和规则目录指纹的变化见[复核说明](reliability.md)。
3. 在本机浏览器演练教学导航、窄屏、CSV 导入、快照保存与重启、导出及历史复判。另用既有公开资料批次检查 DRAM.US、000660.KS、MU.US 等。浏览器演练与真人试用分开计数。
4. 如有同一批历史输入，可按[四地复算说明](selection-timing.md)运行批处理。原始行情、用户账户、个人研究记录及备份不随公开项目分发。使用其他批次应先核对输入差异。

### 本版升级检查

|检查项|验收条件|
|---|---|
|V2.16.4、V2.16.3、V2.16.2、V2.16.1 公开版及维护副本的战法实验|分别使用[原锁与教学输入](../zettaranc-research/scripts/test_source_layout.py)重放。`lock.json`、`events.jsonl`、`statistics.json`、`report.md` 与各自原件逐字节相同。混用新版本号和旧源码、加入未知文件、改动输入都应拒绝。|
|[旧版日、周、月报](../zettaranc-research/scripts/test_report_evidence.py)|核对原签发版本，篡改正文后拒绝。|
|[公司估值复核](../tools/test_company_checks.py)|期末股数与稀释加权股数差异达到提示条件时，缺少敏感性分析必须报错。|
|[前瞻计划授权](../zettaranc-research/scripts/test_prospective_study.py)|方法指纹一致可接续，旧版本自动授权失效。停用并重新确认后才恢复自动登记。|
|离线阅读与升级|检查首页、升级指南、六地功能表及原文锚点，保留整理后的既有阅读页地址。|

### 文件整理后的兼容验证

- 用整理前生成的教学冻结记录续算，研究锁、逐笔事件、统计文件和报告与旧结果逐字节相同。新建实验记录当前源码的实际文件名和摘要。
- 用修正前已封存的综合观察计划手动结算五日结果，核对原判断、原批次、相对收益和记录链。旧授权不能继续新增判断。复查旧日报、周报和月报的签发原件。
- 复核跨市场历史池、选股时机、交易所证据、退市补充、产业专题和两组存储资料。原始数据与方法指纹分别核对。
- [迁移测试](../zettaranc-research/scripts/test_source_layout.py)覆盖错误摘要、未知文件、重名冲突和修改过的冻结记录。[工作台测试](../tools/test_desk_server.py)核对页面实际加载的文件、磁盘资源和服务端清单。

### Python 3.14 运行环境

- 以 `pyproject.toml`、`.python-version` 和[入口检查](../tools/test_python_runtime.py)核对最低版本。项目只依赖标准库完成常规离线验收。旧版系统 Python 无需删除。
- `verify.py` 使用当前解释器在内存中编译清单内的全部 Python 源文件，包括不常调用的维护脚本。命令行与测试子进程将编码、语法和弃用警告视为错误。
- [Windows 启动测试](../tools/test_portable.py)核对解释器选择、调用参数和损坏包拒绝。已冻结代码保留原件。比较前后实验时核对输入、事件、报告及统计结果，只有新建锁引用本次源码摘要。
- 旧外部计划任务升级见[资料更新说明](knowledge-updates.md)。历史版本要求见[升级说明](history/README.md)。

### 维护复查的边界用例

|场景|预期结果|
|---|---|
|[启动检查](../tools/test_start.py)遇到配置损坏、阅读页缺页或内容残缺|只读检查返回失败，保留配置原件。重新初始化可重建阅读页。|
|[离线导航](../tools/test_reader.py)含脚本、资料附件和原文锚点|逐篇比对 Markdown 中的本地链接与生成页。源码按纯文本显示，未列入公开清单的文件不收入阅读页。|
|[知识回放](../zettaranc-research/scripts/test_note_replay.py)接收含时区的小数秒|Python 3.14 起接受一至六位，不截断七位，等值时刻统一为同一 UTC 时间。|
|[交易日与前瞻](../zettaranc-research/scripts/test_prospect_calendar.py)遇休市行或后到批次残缺|休市行不补足预热。按标的和窗口选单个完整批次，不跨批次拼价。|
|[综合研究](../zettaranc-research/scripts/test_decision_policy.py)读取修正前的封存记录|可回看并手动追踪，禁止自动追加新判断。再次追踪不会替换已结算记录。|

### 命令行复核

在项目根目录运行。前三项用于校验文件、检查案例与准备离线报告。第四项核对独立的六地预登记。

```powershell
python -B -X utf8 verify.py
python -B -X utf8 start.py --no-install
python -B -X utf8 start.py --no-install --check
python -B -X utf8 tools/forward_study.py
```

如需单独复算教学公司的估值，可用下面两条命令。重复时换一个空的输出目录，避免覆盖原结果。核对已采集公司资料可改用 `python -B -X utf8 tools/check_company.py --study . --json`。后者需要本机另存的数据批次。

```powershell
python -B -X utf8 zettaranc-research/scripts/company_research.py --output local/demo-check
python -B -X utf8 tools/check_company.py local/demo-check
```

## 五、收官后仍需积累的证据

随版双卷来自模型隔离练习，尚缺两名独立研究者的真实盲测与新手独立试用。港日韩尚没有与四地完全可比的选股对照，部分历史披露时刻、修订和公司行动仍有缺口。存储现货与合约同规格月度配对、预付到产能交付再到每股回报的链条也需要继续跟踪。2027 年观察尚未到期，模拟年表不提供真实收益证据。

这些问题保留在研究记录中。V2 进入维护期后，保留历史报告、方法版本、来源与反面样本。按需修复错误和兼容问题，更新资料及日历时记录生效时间。
