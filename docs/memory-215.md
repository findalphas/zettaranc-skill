# 存储产业研究 · 价格、需求与三大厂商

[首页](../README.md) · [公司和基金披露](memory-evidence.md) · [供需分析方法](supply.md) · [随版指标](../zettaranc-research/data/memory215.json) · [程序](../zettaranc-research/scripts/memory215.py)

## 第一次使用

1. 双击 `Start.cmd`，在「模拟研究」选择「存储产业研究」。日期选 **2026-12-16**。页面默认研究 **DRAM.US 基金**，另有「仅研究产品」可选择 DRAM、NAND 或 HBM。模拟模式离线读取随版公开资料。预填的压力场景是虚构数字，不读取个人文件。
2. 打开「基金压力」，只在美光填 `-20`，点击「重新核对」。在「基金敞口」看直接持有、存托凭证和总收益互换。点击「原件」核对表内日期和权重。
3. 改选「SK 海力士」及「DRAM」，重新核对。展开「现货走弱后，合约也会下跌吗？」下的逐月明细，再看历史降价季度中有多少次出货量足以抵消降价。展开「自设情景」，试试降价 50% 和 80% 时，出货要增加多少才能维持营收。
4. 切换到「HBM」。展开「终端需求、投片与良率情景」，将新每卡 HBM 改成 `288`，封装有效产出变化填 `10`，新 HBM 占投片填 `30`，保留其他示例值。点「重新核对」查看需求、晶圆有效产出与最终可交付量。切换产品会重置这组输入。
5. 在「三大厂商」中选择美光，展开「美光产品收入变化原因」核对财季环比和全年同比。用「导出 Markdown」保留研究摘记，用「导出 JSON」保留当次输入、完整序列、原件链接及指纹。若原站之后改版，旧适配器可能停止更新，已保存的本机资料保留。

## 从真实样本能看出什么

**现货和合约可能背离。** 2026 年 11 月的 DDR4 8Gb 月末现货快照较前期约降 9.46%，同月 PC 合约均价约升 1.82%。12 月 16 日的最新现货读数仍是月中观察值。不能把该读数和 11 月合约配成同月。[11 月合约报道](https://en.sedaily.com/market/2026/11/30/dram-price-growth-slows-to-18-percent-in-november-as-nand) · [9 月合约交叉核对](https://www.thelec.kr/news/articleView.html?idxno=63057)

|合约滞后月数|完整配对月数|其中现货下降|随后合约下降|持平|上涨|
|---|---:|---:|---:|---:|---:|
|0|22|5|0|1|4|
|1|21|4|0|1|3|
|2|20|4|0|0|4|
|3|19|4|0|0|4|

上表只统计随版样本。不同交期和速度、月末快照与月均报价，以及样本集中于涨价年份，都限制了推论。滞后月数越长，尚未公布的合约越多。观察数很少，多个窗口也会重叠。不可据此认定合约不会跟跌。系统同时保留全部滞后窗口和非降价月的对照。NAND 的 512Gb TLC 晶圆和 128Gb MLC 合约规格不同，不配对。

**降价可能伴随出货下滑。** 取 SK 海力士 2015 年一季度至 2020 年四季度的 24 份公告，DRAM 有 13 个降价季度。其中 5 季量价齐跌，4 季出货增长足以抵消降价。NAND 有 15 个降价季度，分别为 3 季、6 季。以 DRAM 为例，[2019 年一季度](https://news.skhynix.com/en/sk-hynix-inc-reports-first-quarter-2019-results-2/)均价下降 27%，位元出货下滑 8%，两者相乘约下降 32.84%。[2019 年三季度](https://news.skhynix.com/en/sk-hynix-inc-reports-third-quarter-2019-results/)均价下降 16%，位元出货增加 23%，量价相乘约升 3.32%。这项近似没有加入汇率及其他业务。

系统统计降价期的 `ln(1 + 位元增幅) / ln(1 + 均价增幅)` 中位数，并保留全部单期数值。均价持平、缺项及对数无定义时不计算。销量同时受客户补库存、分配份额、竞争、产品升级和供给约束影响。这类同季联动无法单独回答降价有没有导致需求改善。特别是 2015–2020 年的结果无法直接推广到 HBM。[SK Securities 的 2026 年季度估计](https://www.sks.co.kr/data1/research/qna_file/20261029082350454_0_ko.pdf)仅供旁证，单独显示 2026 年前三季，不计入历史统计。

## 终端需求、产能与良率

终端证据区分已发布统计、公司披露、厂商规格、计划、预测和媒体传闻。每项都显示时期、口径、核对重点和来源。供需演练只使用输入框内的值。

- **手机**　[IDC 二季度](https://www.idc.com/promo/smartphone-market-share/market-share/)和[三季度](https://www.idc.com/promo/smartphone-market-share/)追踪提供出货变化。对照 [TrendForce 的平均 DRAM 容量预测](https://www.trendforce.com/presscenter/news/20260514-13044.html)。低配手机退出会抬高市场平均搭载量，即使同款并未加量。研究时应检查型号和价位分层。
- **电脑**　[IDC 季度统计](https://www.idc.com/promo/pcdforecast/)中的笔记本子项独立于平板和桌面电脑。[2026 年 3 月](https://www.trendforce.com/presscenter/news/20260330-12992.html)和[9 月](https://www.trendforce.com/presscenter/news/20260904-13217.html)的同一年度出货预测发生了变化。再检查[终端库存和前置备货](https://www.trendforce.com/presscenter/news/20261111-13303.html)，防止把提前采购当成长线需求。
- **服务器**　按 [NVIDIA H100/H200/B200](https://docs.nvidia.com/reference-architectures/hgx-ai-factory-h100-h200-b200/components) 和 [B300](https://docs.nvidia.com/reference-architectures/hgx-ai-factory/components) 的 HGX 规格，八卡 B200 的 GPU 合计内存为 1,440 GB，八卡 B300 为 2,304 GB，增加 60%。每台机器之外还要核对服务器出货、GPU 数量与配置占比。机房建设延期会影响出货，参见 [AI 服务器需求修订](https://www.trendforce.com/presscenter/news/20261204-13338.html)。GPU HBM 不含主机 DRAM。
- **供给与工艺**　[海力士 M15X 满产计划](https://news.skhynix.com/en/q3-2026-business-results/)和[龙仁洁净室进度](https://news.skhynix.com/en/new-facility-investment-for-yongin-semiconductor-cluster/)只能约束达产假设。投片份额、位元份额、市场收入份额口径不同。[三大厂投片估计](https://www.trendforce.com/presscenter/news/20260602-13074.html)和 [HBM 份额估计](https://counterpointresearch.com/cn/insights/global-dram-and-hbm-market-share)均不能推导厂商真实良率。测试良率和制造良率的媒体传闻单列，未进入模型。
- **定价**　[HBM3e 与服务器 DDR5 相对价差](https://www.trendforce.com/presscenter/news/20251218-12843.html)和[2027 年 HBM 混合均价预测](https://www.trendforce.com/presscenter/news/20260929-13255.html)应分别理解。混合均价还受 HBM4 占比影响。材料未披露逐客户合同、同工序连续量产良率和各厂真实可用晶圆数，无法逐项验证。

### 三个可以手算的场景

|问题|计算方法与示例|
|---|---|
|普通 DRAM 是否出现供给压力？|假设原 HBM 投片份额 20%，新份额 30%，总投片、理论位元及良率不变。普通 DRAM 有效产出倍率为 `(1−30%)/(1−20%) = 0.875`，下降 12.5%。若 HBM 需求下滑、份额从 30% 回到 20%，相同条件下普通 DRAM 产出反而增加约 14.29%。参见[美光风险披露](https://www.sec.gov/Archives/edgar/data/723125/000072312526000023/mu-20260903.htm)。|
|HBM 的瓶颈在哪？|以上述升至 30% 的投片份额、八卡 B200 换 B300 为例。晶圆有效产出增加 50%，需求增加 60%。若有效封装能力仅增 10%，假设基期无闲置，交付增幅为两者较小值 10%，需求增速高 50 个百分点。不能将该差值解读为实际市场缺口。|
|收入保住了，利润也保得住吗？|模拟收入 100、变动成本 50、固定开支 10、税率 25%、股数 10。均价下降 20%，搭载量增加 25%，单位成本下降 10%。收入不变，毛利额降至 43.75，每股收益 2.53125。要保住毛利额，出货需增约 42.86%。|

普通 DRAM 与 NAND 的需求按服务器、手机、PC 的基期位元权重加权，每类需求倍率为出货倍率乘搭载倍率。假设三类占满市场，PC 为剩余权重。HBM 仅演练 GPU 服务器，省略 ASIC 等需求。供给倍率为投片倍率乘产品分配比例变化、每片理论位元变化和新旧良率之比。NAND 不使用 DRAM 投片分配。模型默认基期供需均为 100，未包含库存缓冲、长约和交货时滞。

单一公司情景再加入市场份额相对变化，受影响产品按指定收入比重变化，其他部分不变。固定费用不变，亏损不记税盾，不给亏损的每股收益乘市盈率。单一公司情景与行业演练独立设置。将行业结果用于公司之前，需另行判断客户组合、币种及定价方式。

## 公司与 ETF 分开核算

|对象|随版范围|如何使用|
|---|---|---|
|美光|[SEC 公司事实数据](https://data.sec.gov/api/xbrl/companyfacts/CIK0000723125.json) 2021–2026 财年 24 季度，另核验 2024 财年第二季至 2026 财年末的 11 份申报|库存是期末余额。收入、毛利、购建固定资产支出取财年累计数相减。10-K 中的第四季度产品收入按全年减前九月计算，原文量价说明则是全年同比。10-Q 中量价说明为当季环比。原文的定性区间不伪造精确点值。|
|SK 海力士|[合并公告](https://news.skhynix.com/en/q3-2026-business-results/) 2025 年第一季至 2026 年第三季共 7 期。另有 24 季早期量价数据和 3 季近期研究估计|核对收入、营业利润与产品变化。公司 DRAM 销售中的 HBM 占比与全球 HBM 营收份额分别处理。|
|三星电子|[业绩文件](https://www.samsung.com/global/ir/financial-information/earnings-release/) 2024 年第一季至 2026 年第三季共 11 期|存储收入取业务分类，库存取合并资产负债表，统一十亿韩元。集团库存含非存储业务。|
|两家韩国厂商|Yahoo Finance 的 2025 年第三季至 2026 年第三季各 5 期合并库存、资本开支、毛利及营业利润|未核首发日，仅作回看。三星最近 5 期库存和公司披露取整后相符。若有差异请核对来源、会计期和合并范围。|
|DRAM.US|[Roundhill 文件](https://www.roundhillinvestments.com/assets/data/filepointroundhill.40ru.ru_holdings_12152026.csv) 2026 年 4 月 30 日至 12 月 16 日共 13 份持仓表|优先读表内日期。2026 年 12 月 16 日美光直接持股和两笔互换经济权重合计 28.86%，若只指定美光下跌 20%，贡献为 −5.772 个百分点。未指定股票、现金、抵押物、费用和汇率不计。|

基金按发行人合并直接持股、存托凭证及互换，使用发行人权重列，校验账户、日期、合计、重复行与持仓名称。未识别成分留在覆盖率之外。基金已识别经济权重偶尔超过 100%，不能再将国债抵押品和互换名义本金相加。美光的盈利或估值无法代表基金整体。

## 价格样本和可知时间

程序读取[公开历史汇编](https://github.com/gregthomasschuck-cell/memory-price-tracker)，使用 [TrendForce 现货](https://www.trendforce.com/price/dram/dram_spot)及[闪存页面](https://www.trendforce.com/price/flash/flash_spot)标注的品名和汇编日期字段。部分原站在测试环境证书核验未通过。未关闭验证，未将汇编视为逐条核验过的官方历史数据库。每月取最后一个可用读数，变化以相邻自然月为限。仓库只放计算后的月度变化、时间、来源和摘要，原始价格表不随包分发。

|追踪项|原始观察|随版月数（含计算起点）|
|---|---:|---:|
|DDR4 8Gb 1G×8 3200 现货|85 个周度值及 51 个近期读数|24|
|DDR5 16Gb 2G×8 4800/5600 现货|51 个读数|3|
|512Gb TLC 晶圆现货|79 个读数|24|
|PC DDR4 8Gb 合约|33 个月均、3 个下半月表、1 个新闻补录，含重复月份|35|
|128Gb MLC 合约|同上|35|

[周度表](https://raw.githubusercontent.com/gregthomasschuck-cell/memory-price-tracker/main/data/history_weekly.csv)和[月度表](https://raw.githubusercontent.com/gregthomasschuck-cell/memory-price-tracker/main/data/history_contract.csv)均提供原文链接。[近期表](https://raw.githubusercontent.com/gregthomasschuck-cell/memory-price-tracker/main/data/prices.csv)按更新日和采集日分别核对。2026 年 8 月和 9 月的重叠合约读数在取整容差内，保留原月度序列。后续下半月表口径与月均可能有差异。11 月另补新闻中的月度数据。2026 年 12 月含月中数据。各品类首期只作计算基数，所以报告中的变化行比月数少一。

- **事后回看**允许查看已经收集的相应历史数据。仅有公告日时从次日开始使用。无可核首发日的行情服务、基金表和合约汇编可能晚于观察日采集，不能据此回测当日交易。部分后续报道会补述上一周价格，按所指文章日期截断。
- **严格日截点**要求公告日及采集日均早于资料日，采集日期使用 UTC。缺少可核首发日的汇编、基金或自备 CSV 不用于该模式。随版原件于 2026-12-16 核验，该日打开严格模式会看到资料不足。
- JSON 中每行的 `cite` 对应 `sources` 从 1 开始的编号。价格项原件链接指向公开报道或报价页，其摘要和采集时刻对应 `feed` 标注的汇编文件。人工查证的数字标作「人工核对字段摘要」，无法替代原网页内容摘要。

## 更新、自备资料与复算

切到「个人研究」后点「更新存储资料」并确认。程序访问 `raw.githubusercontent.com`、`data.sec.gov`、`query1.finance.yahoo.com`、`www.idc.com` 和 `www.roundhillinvestments.com` 上的固定来源，不发送自备数据。每个 UTC 日只尝试一轮。原件、时间及指纹位于本机 `local/memory215/`，每次独立创建目录。保留原批次，单个来源故障不会清空旧资料。默认重新核对不联网。需启用定时更新时，按工作台公开数据任务的提示另行授权。

联网范围包括价格汇编、美光 SEC 季度字段、两家韩股的合并季度指标、IDC 全球手机季度出货和最新基金持仓。2026-12-16 首次归档成功取得美光 SEC 数据，后续联网复核时 SEC 返回 403，另外五组成功。受限来源沿用有日期的旧结果，不保证所有用户都可访问。公告产品拆分、供应商历史量价、HBM 计划、展望和传闻仍需逐条复核后再更新。网站改版、访问受限或证书错误时，请保留已有批次并查看更新提示。

上传同规格月度 CSV 时，点击「自备月度资料」下载空模板。只在当前报告处理，不修改后续研究。以下为完全虚构的练习。所有行保持同一产品、货币和计量单位，按日期递增，每月最多一条，缺项留空。

~~~csv
date,published,sku,unit,spot,contract,bits,stock,capacity,yield_pct
2026-10-31,2026-11-01,X,USD,20,24,30,40,60,95
2026-11-30,2026-12-01,X,USD,18,20,40,30,60,95
~~~

`date` 为资料日，`published` 为发布日期。现货和合约同规格。出货、库存和产能均按相同位元当量填报。良率以百分数填报。报告日选 2026-12-16，结果应为「降价去库」。自备序列只替代传导检验及同规格供需判断，随版公开报价仍单列以便比较。同期变化和断月情况会随 JSON 一并导出。

在根目录可运行以下命令。只有带 `--refresh` 的命令联网。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/memory215.py --demo --q DRAM.US --day 2026-12-16 --out local/memory-demo
python -B -X utf8 zettaranc-research/scripts/memory215.py --q MU.US --product HBM --refresh
python -B -X utf8 zettaranc-research/scripts/memory215.py --q 000660.KS --day 2026-12-16 --csv local/sku.csv --out local/memory-own
python -B -X utf8 zettaranc-research/scripts/test_memory215.py
~~~

`--out` 需用新目录。可选 `--params` 指向 JSON 文件。按导出报告的 `scenario.inputs`、`market.inputs` 及 `stress` 分别填写顶层键 `inputs`、`market` 和 `stress`，无需重复填写未变参数。旧资料的后续修订与价格采样方式会影响结果，复核时请保留原报告以及相应的本机批次。
