# 存储研究实操 · 同一天看公司、产品与基金

[首页](../README.md) · [一键研究](one-click.md) · [产业供需](supply.md) · [六地市场验证](public-markets.md) · [公开披露摘要](../zettaranc-research/data/public-facts.json)

双击 `Open.cmd`，切到「个人研究」，点侧栏「研究一只股票」。在「一键研究」展开「选择证券、资料与研究假设」，将来源设为「本地 CSV」。下列三只证券只填代码和资料日即可，不选择文件，也不勾选联网复核。点「生成研究报告」，在「公司披露与基金敞口」核对原件和日期。没有日线时，交易条件保留未知。输入自己的股票日线和参照后再看量价。

下文保留原披露样本和练习日期。要追踪 DRAM、NAND、HBM 或核对美光、三星、海力士在 `DRAM.US` 基金中的敞口，请打开[存储产业研究](memory.md)。对照单家公司的股价、财报与市场预期时，在[全球数据与公司研究](company-research.md)选择同一资料日。

## 第一次练习 · 将资料日设为 2026 年 6 月 11 日

|研究对象|屏幕上应当看到什么|哪些推论还不成立|
|---|---|---|
|SK 海力士 `000660.KS`|2025 年第四季度与 2026 年第一季度的合并收入、营业利润率，另有纪要中「海力士」的字面命中|不能由合并收入反推 HBM 单价、良率或市占率。此时看不到 7 月才公布的第二季度结果。|
|美光 `MU.US`|本版的美光结构化披露样本从 6 月 24 日的公告开始。该日没有可用的已收录季度报表。|缺资料不能解释为盈利为零，也不能引入下一次业绩。|
|Roundhill Memory ETF `DRAM.US`|回看 6 月 10 日的基金仓位。美光的直接持股 3.86% 与两笔互换权重合计 23.77%，合并为 27.63%。三星、海力士和美光三个对象合计 74.00%。|这是事后读到的带日期文件，不能推定研究日已经下载。其余权重没有按这三家公司分摊，不能给整只 ETF 套用美光的利润倍数。|

来源为 [SK 海力士 2025 年业绩](https://news.skhynix.com/en/sk-hynix-announces-fy25-financial-results/)、[2026 年第一季度业绩](https://news.skhynix.com/en/q1-2026-business-results/)、[美光第三财季公告](https://investors.micron.com/news/press-release/2026/Micron-Technology-Inc--Reports-Record-Results-for-the-Third-Quarter-of-Fiscal-2026/)与 [Roundhill 发行人持仓表](https://www.roundhillinvestments.com/assets/data/filepointroundhill.40ru.ru_holdings_06092026.csv)。[基金官网](https://www.roundhillinvestments.com/etf/dram/)说明，经济敞口包括直接持有和总收益互换。此处使用 CSV 的权重列，不能把互换市值和名义金额重复加到净资产上。发行人文件名与表内日期有差异，程序使用表内日期。

## 第二次练习 · 核对先前判断

将资料日切到 2026 年 12 月 15 日，证券填 `MU.US`，产品选 DRAM。打开第 3、5 和 13 项。

1. **检验一次业绩预期。** [美光第三财季业绩公告](https://investors.micron.com/news/press-release/2026/Micron-Technology-Inc--Reports-Record-Results-for-the-Third-Quarter-of-Fiscal-2026/)给出的下一季 GAAP 稀释 EPS 中值为 30.73 美元。[第四财季结果](https://investors.micron.com/news/press-release/2026/Micron-Technology-Inc--Reports-Record-Fiscal-Fourth-Quarter-and-Full-Year-2026-Results/)为 32.87 美元，较中值高 2.14 美元。该差额比较的是公司指引和实际披露，市场一致预期仍待核实。
2. **拆分产品收入。** [美光 2026 财年 10-K](https://www.sec.gov/Archives/edgar/data/723125/000072312526000023/mu-20260903.htm)的经营讨论分别披露 DRAM 和 NAND 的年收入、均价与位元出货变化。切换产品后对照。年报段落人工复核，单列来源，不参与月度周期判断。若选择 HBM，不能直接套用 DRAM 整体的变化。
3. **检查价格下跌的影响。** 同期收入变化由价格与出货量的变化相乘得到。若平均售价下降 20%，需要增加 25% 的出货量才能维持原收入。维持利润还取决于单位成本与固定开支。库存金额也受成本和产品结构影响，不能代替库存数量。

### 自己试一组年度情景

在「行业、盈利和估值假设」里填 12 倍，在「量价、成本与估值联动」填下表数字。这里使用完全虚构的公司，金额按百万元，股数按百万股。使用个人数据时要保持相同币种、口径和数量级。

|年度收入|变动成本|期间费用|税率 %|总股本|均价变化 %|出货变化 %|单位成本变化 %|股数变化 %|倍数变化 %|
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|100|50|10|25|10|−20|25|−20|20|−25|

收入保持 100，变动成本仍是 50，净利润仍是 30。股数从 10 增到 12，EPS 从 3 降至 2.5。假设倍数由 12 降到 9，估算值由 36 降至 22.5。程序将数量和单位成本同时作用于变动成本，保持期间费用不变，亏损不计算抵税收益，盈利非正停用 PE。真实估算还需核实折旧、资本开支、汇率、库存减值和非经营项目。此处不提供交易建议。

## 如何更新或复核数据

- 默认离线。随版文件包含 7 期海力士、2 期美光、1 期苹果和 6 个基金日期的指定字段、官方链接、响应摘要及采集时间。公司公告日期缺具体时刻时，保守地从下一日期开始显示。未核实首发时间的基金快照仅用于回看。严格模式还要求资料已采集，不把后取的数据加入当时判断。
- 「联网复核发行人资料」仅请求与当前证券相关的固定站点。公司核对截止日内已登记的最近一期公告，数值变化需重新审核。基金检查最近五个候选文件，核对表内日期、账户、标的、合计与重复行。失败时保留有日期的历史摘要并显示警告。它不会发现全部新财报或自动修改已发布知识库。联网结果仅随导出或确认登记的报告保留。
- `000660.KS` 选择「韩股公开日线」，基准可填 `069500.KS`。沪深、港股、美股使用「联网日线」或自备数据。台股与日股在[六地验证](public-markets.md)中单独处理。缺少的同规格月度均价、位元出货、库存、合同价和盈利预测需通过[质量中心](quality.md)补充。公司收入、基金权重、模拟值均不能替代这些数据。
- 想看港股的实际交易单位时，打开「个人研究 → 研究一只股票 → 模拟账本 → 港股交易单位」。先下载[港交所证券名单](https://www.hkex.com.hk/eng/services/trading/securities/securitieslists/ListOfSecurities.xlsx)对应的当日 CSV，再核对导入。2026 年 12 月 16 日实测取得 3,243 条股票与 ETF，0700.HK、2800.HK、9988.HK 分别为 100、500、100 股。名单只在标注当日生效，不能用今天文件反推过去。原始 XLSX 的 SHA-256 为 `ab2cd460b93b54d23d4baffa496a47b12dfcb8a16ffb3cff3824b898f60b6a3e`。

以下命令依次演练离线查证、手动联网复核发行人、单次请求韩国行情。不传登记开关就不会写入账本。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/dossier.py --q DRAM.US --day 2026-06-11
python -B -X utf8 zettaranc-research/scripts/dossier.py --q MU.US --product DRAM --day 2026-12-15 --check-public
python -B -X utf8 zettaranc-research/scripts/dossier.py --q 000660.KS --benchmark 069500.KS --mode kr_public --online --day 2026-12-14
~~~
