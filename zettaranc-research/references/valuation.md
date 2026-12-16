# 财务估值研究规程

从技能目录运行 `scripts/valuation.py`。计算读取质量中心的已保存版本，不写股票池、交易、日报或正式信号。模拟数据见[完整模板](../data/valuation-demo.json)。财务模型是独立研究方法，标明来源，不归入讲者的买卖规则。

## 查询和复核

~~~text
python -B -X utf8 scripts/valuation.py --demo --q GROWTH --style growth --format md
python -B -X utf8 scripts/valuation.py --demo --q CYCLE --style cycle --out cycle.json
python -B -X utf8 scripts/valuation.py --verify cycle.json
~~~

个人数据先用 `scripts/quality.py --file 完整快照.json` 预览，确认后再附加 `--commit 预览返回的token`。估值时去掉 `--demo`，指定 `--q 稳定ID --style growth --day 交易日 --at 带时区截止时刻`。需要还原实际可得信息时，同时核对 `--strict`、`--revision 版本指纹` 及 `--vintage 带时区入库截止`。交易日按交易所当地日期，显式 at 可以在次日，以容纳跨时区收盘。实报须期末已过且届时已公开。预测按发布时刻和发布的北京时间日期双重限制，目标期允许在未来。缺收盘时不借用前日价格。

## 输入合同

顶层 `schema` 为 1，`records` 为完整数组。通用字段 `kind,id,date,known,source`。尽量保留 `license,collected`。严格模式剔除未采集或采集晚于截止的行。每个版本是一整行，已知时间改动表示新披露。对照新旧报告时使用本次导入的完整历史，不能把缺项从旧版补回来。

- `identity` 确定稳定 ID、股票或基金、市场和交易币种。`bar` 用当日未复权收盘，`calendar` 核对收市，`action` 中的 split 调整期末之后的股数。单股算法不适用于 ETF，先用质量中心穿透。
- `statement` 使用期末 date 和 period。FY 为全年，TTM 为滚动十二个月，Q 为单季，YTD 为年初至今。必须给出 `revenue,net_income,equity,cfo,capex,ebitda,cash,debt,minority,preferred,shares,fcff`。金额和股数同乘 unit。不得混用万股和百万元。净利润、净资产按归母普通股口径，股数为期末发行在外普通股，非加权平均股数。资本开支按正支出。没有少数股东权益或优先股须有依据才能填 0。
- `estimate` 的 date 是目标财年末，填写 `revenue,net_income,fcff`。单一 ID、目标期在同一已知时刻只能有一个预测口径。不同机构不要当作同一预测的连续修订。不要把事后实际值伪装成预测。用经核实的同一来源或固定构造方法的共识序列。
- 两类记录必填 `currency`、`unit`（1、1000、10000、1000000、100000000）、`standard`（US-GAAP、IFRS、CAS、other）和 `scope`（consolidated、standalone）。未提供的数值键保留为 null 并说明 reason。旧式 financial 自由指标仅作查阅，不能直接拼成合并报表。财报与证券币种不同、会计准则不明或非合并报表不做公司倍数比较。

## 如何复算

1. 交易日原始收盘 × 可核普通股股数得到市值。EV 为市值加有息债务、少数股东权益及优先股，再减现金。缺桥接项时不把它当零。增发、回购、可转债、存托凭证换股比率、受限现金及潜在稀释须另核。金融机构等特殊行业请先判断企业价值口径是否适用。
2. 当期 PE、PB、PS 分别用市值除以归母净利润、普通股权益和收入。EV/EBITDA 使用企业价值。非正分母关闭相应倍数。最新整表若仅有 Q 或 YTD，不把短期流量乘倍数年化。最新期间同日优先取 FY、TTM、YTD、Q。同比要求同类、同准则同范围同币种，且上年同期区间为 358 至 372 天。经营现金流减资本开支用于检查现金余量，不直接当作 FCFF。
3. 预测取最近未来 FY，超过 372 天不替代首年。growth 使用可比预测归母净利。cycle 以最近 3 至 5 个连续可比 FY 净利率的中位数乘最新可比全年或 TTM 收入。对应每股值为选定利润乘假设 PE 再除股数。两种模式只切换利润法的利润基础，DCF 单独检验。三组参数对应悲观、基准、乐观，未调整的默认值仅供练习。
4. 企业自由现金流 FCFF 由资料提供方给出。首年使用可比的预测 FCFF，无该值才从最近全年或 TTM 正 FCFF 增长一次。已给非正预测、口径冲突时不绕过限制。逐年按 WACC 折现，终值为末期 FCFF × (1 + g) ÷ (WACC − g)，折回估值日。净债务及非普通股权益只扣一次。使用整年年末近似，不处理残余月份。基准 WACC 上下移动 1 个百分点，永续增长率上下移动 0.5 个百分点。WACC 必须严格大于永续增长率。
5. `--assumptions` 接受 JSON 报告中单独取出的 assumptions 对象。style 为 growth 或 cycle，years 为 1 至 10 的整数，scenarios 为三项，依次写 growth、wacc、terminal、pe，利率与增速均用小数。与 `--style` 二选一。保存原始 JSON 才能按指定批次复算，Markdown 供阅读。只有原版本程序和对应的完整批次仍在时才能验证。

## 回答要求

先列交易日、可见时刻、稳定身份、币种、报表期间、采集约束、数据版本和来源。再列历史盈利质量、现金流与资本开支、预测修订、倍数停算原因、三种假设及敏感性。每条关键判断指回报告记录中的来源、披露时刻与指纹。列出至少一个能推翻当前解释的观察条件。若找不到讲者相关原段，明确外部估值口径，不要强行附会。不同方法差距大时分别解释利润、现金流及杠杆的影响，不无条件平均。

倍数和口径可参照 [CFA Institute 的市场倍数说明](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/market-based-valuation-price-enterprise-value-multiples)，企业现金流与资本成本参照 [CFA Institute 的现金流估值说明](https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/free-cash-flow-valuation)。[Damodaran 的周期利润正常化讨论](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/valquestions/normearn.htm)强调完整周期与恢复所需时间。本项目 3 至 5 年中位数、期限和敏感性步长均为工程选择，样本未必覆盖完整周期。
