# 港、日、韩的 B1 复核

[四组实验](historical-universe.md) · [退市补查](delisting-checks.md) · [数据摘要与原件指纹](../zettaranc-research/data/exchange-checks.json) · [复算程序](../tools/exchange_checks.py)

**补算股息和交易成本，原来的结论变了吗？** 在能配对的窗口内，三地的两段样本都落后当地 ETF。个股赚钱也可能跑输，例如日本 2025 年的个股平均含息收益约 1.16%，仍落后 0.63 个百分点。

本次沿用每地 60 只证券的固定名单、D 组完整 B1 和原有的下一开盘进场、持有 20 个观察日再按开盘价退出。三地共 410 次信号，原本可计价 332 次。用含公司行动的行情重新匹配个股和基准两端的开收盘价，322 次通过。再看第二来源与交易限制，剩 308 次有下文所述的补充证据。这些窗口可能重叠，不能当作独立交易、组合业绩或成交证明。

## 同批窗口如何变化

个股三列均为平均收益率，超额为个股减去同窗 ETF 的平均差，单位为百分点。2026 年仅截至 9 月末，分段之间不跨期。

| 市场 | 期间 | 配对 / 原可计价 | 原个股 | 补费税 | 再加股息 | 含息扣费后超额 | 筛后窗口 | 筛后超额 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 香港 | 2025 | 36 / 38 | 0.74% | 0.51% | 1.01% | −1.41 | 35 | −1.58 |
| 香港 | 2026 | 15 / 15 | −3.95% | −4.16% | −3.48% | −1.79 | 14 | −2.27 |
| 日本 | 2025 | 84 / 84 | 1.03% | 1.03% | 1.16% | −0.63 | 84 | −0.63 |
| 日本 | 2026 | 68 / 68 | 1.00% | 1.00% | 1.03% | −1.09 | 68 | −1.09 |
| 韩国 | 2025 | 83 / 91 | −0.35% | −0.50% | −0.42% | −2.72 | 77 | −2.38 |
| 韩国 | 2026 | 36 / 36 | −1.63% | −1.83% | −1.70% | −6.97 | 30 | −7.50 |

**最需要警惕的是退市缺口。** 香港的 0489.HK、1558.HK 各少一次，韩国的 005390.KS、010620.KS、019440.KS 分别少 3、1、4 次。缺公司行动的证券保留原计价，不按零分红补进新表。日本 260A.T 有四次先前补查的退市前窗口，原口径平均超额 −23.67 个百分点，使日本 2025 年的 84 次扩至 88 次，超额从 −0.32 变为 −1.38 个百分点。此项只用原来的价格和统一成本，与表内的 84 次含息试算分开读。摘要中的 `exits` 列出观察截止与最后有效日，没有补造清算价格。

## 核对了哪些证据

新增 171 份 Yahoo Finance 行情与公司行动回包，覆盖香港 59、日本 56、韩国 56 个代码，各含一只 ETF。样本期内合计 70,291 根日线，开收盘与本次使用的原批次对应值在百万分之一内一致。同源不同请求只能排查数据修订。配对时另查以下资料。

- **香港**。与腾讯日线交叉核对，24,220 个证券日中有 23,962 个的开收盘同时相差不超过 0.1%。筛后样本要求个股与 2800.HK 在进出两天均满足该条件且有成交量。前复权差异可能导致不通过。
- **日本**。复读 [JPX 月表](https://www.jpx.co.jp/english/markets/statistics-equities/price/index.html) 21 份，识别 1,203 个证券月，44 个无交易记录，25 个缺对应日线。其余 1,134 个的有成交日数均一致。按拆股分段还原当时价格后，1,132 个的首末日期及分段首开末收在 0.01% 误差内通过。3138.T 的 2026 年 8 月第 6 页、4004.T 的 2026 年 9 月第 9 页留待复核。筛后要求个股进出月份均通过。月表不能单独核实月中成交价或 ETF 的开盘。
- **韩国**。22,990 个证券日中，Naver 有 22,989 个可比记录，直接按开收盘 0.1% 容差通过 21,127 个。仅在事后核对 069500.KS 时按 Yahoo 调整收盘价与收盘价之比对齐分派口径，合计通过 21,551 个。筛后要求个股与 ETF 两端都有成交量且对齐后通过。调整系数不用来算信号或收益。
- **交易限制**。原实验先排除一字日及路径缺失。另按前收近似基价，依据 [JPX 常规限幅](https://www.jpx.co.jp/english/equities/trading/domestic/06.html)及 [KRX 普通股票限幅](https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T6.jsp)筛查个股开盘向买入涨停或卖出跌停达到限幅 99% 的情形，缺基价或超出已实现档位也排除。本批没有额外命中。日线无法重建特殊报价、扩限、排队、除权基价或[香港市调机制](https://www.hkex.com.hk/Global/Exchange/FAQ/Securities-Market/Trading/VCM?sc_lang=en)。严格成交状态仍需独立证据。

## 计价假设与来源

- 每笔按港币 10 万、日元 100 万、韩元 1,000 万名义金额，个股与 ETF 每边各 5 基点滑点和 5 基点佣金。压力情景 `stress_net` 两项各提高到 15 基点。允许零股，未模拟最低佣金、换汇、账户税制或冲击容量。
- [香港交易费用](https://www.hkex.com.hk/Services/Rules-and-Forms-and-Fees/Fees/Securities-%28Hong-Kong%29/Trading/Transaction?sc_lang=en)按双边交易费 0.00565%、证监会征费 0.0027%、会财局征费 0.00015% 分别取到分。股票双边印花税 0.1%，不足一元进位，[ETF 豁免](https://www.hkex.com.hk/-/media/hkex-market/services/circulars-and-notices/participant-and-members-circulars/sehk/2015/ct00615e)。[结算费调整](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/HKSCC/2025/ce_HKSCC_SET_022_2025.pdf)按 2025 年 6 月 30 日前的 0.002% 和 2 至 100 港元上下限、之后的 0.0042% 模拟会员费用转嫁。
- 韩国普通股票卖出合并税率按成交日 2025 年 12 月 29 日起由 0.15% 换为 0.20%，参见[韩国法规](https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=280901)、[Toss Securities](https://p.tossinvest.com/ko/post?category=52&id=18410&type=notice) 和[未来资产证券](https://securities.miraeasset.com/bbs/board/message/view.do?categoryId=66&messageId=2336448&selectedId=1000000202&selectedId=1000000203&selectedId=1000003101)通知。韩国 ETF 与日本这组情景不另收上述卖出税。
- 行情源报告的现金分派按除息日归属，入场日不含，退出日含。以报告金额与价格单位相同为假设，未逐笔核对派付币种、到账日、预扣税或遗漏的事件，不再投资。日线已折算拆股，收益不重复乘拆股比例。日本后段 7 次跨过 [1306.T 的一拆十](https://nextfunds.jp/news/2026/pd_260330a.html)。拆股系数仅在比对原单位与筛查限幅时使用。

## 如何复算

直接查看随版校验和六行结果，无需联网或第三方包。

```text
python -B -X utf8 tools/exchange_checks.py
python -B -X utf8 tools/test_exchange_checks.py
```

从原始数据重算时，先按[全球历史说明](historical-universe.md)在同一目录采集 HK、JP、KR 的固定样本，保留元数据。JPX 原件解析需另装可选包 PyMuPDF。以下示例仅下载缺失的补充证据，会向公开站点发送代码或月份。

```text
python -B -X utf8 tools/exchange_checks.py --folder local/universe215 --extras local/exchange216 --jp-months local/jpx216 --fetch --output local/exchange-review216.json
```

缓存齐全后去掉 `--fetch` 并改用新的输出文件名。省略 `--jp-months` 时，日本的月表筛后样本为零，超额留空。上游滚动窗口和历史修订可能让复算结果改变，先看 `same_baseline`、`receipts` 和覆盖分母。只有日本原始行情指纹一致时才合并旧的退市补查窗口。公开版仅保存来源、指纹及汇总，未随附第三方原始行情。
