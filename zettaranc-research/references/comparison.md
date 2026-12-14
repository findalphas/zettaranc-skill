# V1.3　同一段行情的六种读法

从一个可以复算的分歧开始。在项目根目录执行以下命令。输入为 115 根人工构造的日线，日期只用于排序，不对应真实证券或交易所假期。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/analyze.py zettaranc-research/data/synthetic.csv --as-of 2026-06-12 --replay 5 --source 模拟
~~~

|模拟日期|可见事实|基线|对照结论|
|---|---|---|---|
|06-08|J 低于 13，成交量 50，回撤企稳|B1，防线 10.60|四根推进阳线换手合计 32%，最大量三根合计 24%。累计版没有 B1|
|06-09|成交量从 50 到 55，增幅 10%|B2 成立|要求量增 20% 的分支仍在 B1|
|06-10|收盘从 11.15 到 11.26|B3，防线 11.10|严格量能分支缺有效 B2，不能追认 B3|
|06-11|收盘 11.00|触及 B3 防线，记录失效|预先选择 B2 实体中点 10.905 的分支仍有效|
|06-12|收盘 10.80|保留上日失败记录|中点分支也失效|

这组样本专门展示阈值分歧，不能用作策略收益证据。改用 --profile midpoint 后重跑，查看 06-11。用 --format json 检查 review.replay 中每一日的 branches、checks 和 events。--compare 只显示最新截面，--replay N 返回最近 N 根可判断日线及对照，计算仍从完整历史开始。单独使用 --profile 时只运行选中口径。可用行数从标的第 91 根开始计算。

## 六个独立分支

|--profile|与基线相比改动的一项|何时不能通过|
|---|---|---|
|base|保留 V1.2 形态与序列。J 小于 13，B2 量高于昨日，B3 守当日低点|详见[序列规则](rules.md)|
|volume|B2 成交量至少为昨日的 1.2 倍|涨幅够但量增 19.99% 仍不通过|
|relative|B1 的 J 不高于前 60 根 J 中第 12 小的值，排除当日|少一个历史 J 即缺项。该分位数为研究设定|
|dual30|另要求推进段涨幅和全部中长阳累计换手分别不超过 30%|换手缺失或超阈值。三根口径只供并列复核|
|lines|另要求白高于黄、白上行、黄不下行，收盘在黄线上方|前后两根缺任一条线即缺项|
|midpoint|B3 固定用其父 B2 的开收均值作为防线|收盘触及或低于该值即失效|

每一分支独立保存自己的前态、失效和到期事件。分歧按当日触发、在途信号或事件比较。没有分歧也可能存在尚未触发的条件差异。B1、B2、B3 当天之后分别保留至多 5、2、10 根的观察窗。风险失效优先。普通 B1 破线后只在三根内观察放量反包或冲击后二次企稳，再创新低即取消。位置版次低与冲击深坑单列，不能补齐序列。调整 --profile 会同步改变信号、历史近邻的状态比较和持仓条件，未改动个人预设退出线。

## 关键 K 和阶段

以当日前 20 根的高低点与前五根均量为参照。按下表顺序识别，当日只登记候选。先检查旧锚再记录新锚。被替换或结束的旧锚见 retired。十根观察窗内向同方向收过关键 K 的极值才标记延续，回到参考位内降级，先触及反向极值则失效。继续观察须另立新锚。

|类型|当日证据|反证|
|---|---|---|
|放量破位|收阴，收盘破前低，量比至少 1.3|收盘收复该 K 最高价|
|高区衰竭预警|高区量比至少 2，上影占全幅至少 35% 或涨幅不足 1%|收盘收复预警 K 高点。高位换手也可能继续上涨|
|放量突破|阳线收过前高，量比至少 1.2，未触发出货风险|收回前高以内先降级，触及突破 K 低点失效|
|破低收复|盘中破前低，阳线收回，量比至少 1.3|收盘再触该 K 低点|

四类阶段是可竞争的量价解释。逐日查看 hypotheses 的 match、evidence 和 counter。建仓看区间和反复放量，洗盘看起点、前峰、缩量和防线，拉升看突破及延续，出货风险看高位放量滞涨、首阴和连续放量下跌。无可比筹码快照时不推断真实持有人。阶段与序列各自独立，仍在洗盘候选也可能已经触发 B3 退出。

## 让外部数据按时出现

在同一标的、相同复权和价格区间下准备 UTF-8 辅助 CSV，供 market.py --features 使用。以下为格式示例，禁止把示例数值写进真实研究。

~~~csv
date,observed_at,white,yellow,turnover,needle,chip_low,chip_high,holders
2026-06-10,2026-06-10T16:05:00+08:00,10.12,9,8,0,60,12,100
2026-06-11,2026-06-11T16:05:00+08:00,10.13,9,8,0,50,30,120
~~~

- date 是使用该观测的交易日。observed_at 是实际可取得的带时区时间，晚于该交易所当地日末或请求时刻的记录被排除。各列应在该时刻均已可见。不同披露时点先按交易日整理，不回填到财报期末。直接传入 analyze.py 的日线可附 observed_on 日期，晚于行日则屏蔽该行全部辅助值。未给可见时间时须自行确保当日已知。
- white、yellow 是同一软件同一版本的个股线价，分别记录相对位置、斜率方向、穿越和收盘失守。缺值不填充，BBI、EMA 和指数分时线不能替代。日线只能确定全日区间包含某个收盘线值，无法还原盘中动态线值。
- chip_low、chip_high 是事前固定的两个互斥价区的筹码百分比，holders 为公告口径一致的正整数户数。比较本行与上次可用值。只有两项占比使用同一个前次日期且一增一减才判迁移。价格区间改变、扩股、数据覆盖变化都会使比较失真。换手率无法还原筹码分布。
- 复盘只保证按输入行的先后顺序计算。历史行情、复权因子或辅助指标如果后来修订，仍可能产生事后偏差。严格复原需保留同期快照和指标版本，详见[行情手册](market.md)。

## 方法出处与适用范围

研究时对照了[公开知识库的固定版本](https://github.com/lululu811/zettaranc-knowledge/tree/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts)和[概念索引](https://zknowledge.site/)。以下是可复核的整理材料，未按讲者原话认证。程序的回看长度、量比、观察期、分位数和事件优先级均为本项目的可测试定义。

- [关键 K](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/02-底层工具/关键K.md) 与 [白线黄线系统](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/02-底层工具/白线黄线系统.md) 提供位置、量能和趋势线的讨论。这里将个股输入与指数分时概念分开。
- [两个 30%](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/03-买卖信号/两个30%25原则.md) 与 [筹码三段论](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/06-市场筹码/筹码三段论.md) 用于区分累计换手和筹码移动。程序以推进段内收阳且较昨涨至少 3% 的日线代表中长阳。
- [B2 战法](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/03-买卖信号/B2战法.md) 和 [B2 突破](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/03-买卖信号/B2突破.md) 的增量要求不同。[B3 买点](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/03-买卖信号/B3买点.md) 讨论两种防线。程序保留分支，避免复盘后再挑有利口径。
- [SB1](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/03-买卖信号/SB1假摔战法.md) 与 [超级 B1](https://github.com/lululu811/zettaranc-knowledge/blob/4512a341cdfff41d475172618c60b5d5a0181fc4/wiki/zettaranc/concepts/03-买卖信号/超级B1.md) 用于区分失效后的不同修复路径。
