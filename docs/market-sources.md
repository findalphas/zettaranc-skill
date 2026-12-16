# 市场范围、数据来源与日线口径

[交易日历与补表](trading-calendar.md) · [工作台操作指南](workbench.md)

下表说明原股票池和一键研究的输入范围。查台湾 `2330.TW`、日本 `8035.T`，或核对六地公司的日线、财报与预期，请进入[全球数据与公司研究](global-215.md)。研究历史名单、退市样本和缺失行情对结果的影响，可打开[全球历史验证](universe-215.md)。

## 哪些数据需要自己准备

| 市场 | 证券代码 | 时区与币种 | 可用输入 |
|---|---|---|---|
| 沪深 | `601138.SH`、`300750.SZ` | Asia/Shanghai · CNY | CSV、已有匹配快照。显式选择联网时可请求 Yahoo，沪深前复权可请求腾讯 |
| 香港 | `0700.HK` | Asia/Hong_Kong · HKD | CSV、已有匹配快照或显式请求 Yahoo |
| 美国 | `DRAM.US`、`MU.US` | America/New_York · USD | CSV、已有匹配快照或显式请求 Yahoo |
| 韩国 | 六位数字后接 `.KS` 或 `.KQ` | Asia/Seoul · KRW | 股票池用本地 CSV。`.KS` 一键研究可另授权查询 Yahoo。`.KQ` 可从全球研究带入或使用 CSV 只读回看。基准另填同市场证券。当前内置 2026 年日历 |

表中后缀是本项目的输入约定。行情服务的可用性、历史覆盖和许可条件因供应商及用途而异。公开项目不分发这些接口的原始行情。查询、留存或对外使用前，请核对所选数据产品的条款。原始价仅使用 CSV。录入复权价时，标的和基准须采用一致口径，避免把复权后的价格当成当时实际成交价。

## 六地历史复核和韩国单次联网

[六地科技股复核](public-markets.md)以单独脚本比较沪深、美国、香港、台湾、日本和韩国。台湾与日本只在独立实验里使用，不套用其他交易所的日历、税费或币种。

「个人研究 → 一键研究」选择「韩股公开日线」，输入 `000660.KS` 与同市场对照 `069500.KS`，明确授权后才请求日线。数据需通过代码、币种、时区、时间截点和连续性检查。缺少上一年年表时从本年首个可用日开始，预热不足不确认信号。普通联网模式、自动收盘任务和批量导入均不因此增加授权。无法联网时可使用 CSV。

## 在工作台导入韩国日线

1. 进入 **个人研究 → 股票池**，选择原始价、拆股调整或总回报复权。建立独立的韩国池。用 `.KS` 表示 KOSPI，`.KQ` 表示 KOSDAQ。保留代码开头的零。暂不处理字母数字混合的韩股代码。
2. 例如标的填 `000660.KS`，基准填写自己核实的另一只韩国上市证券，确认类型。导入相应 CSV，表头使用 `date,open,high,low,close,volume`。以首尔交易日记录，价格以韩元计，成交量使用股或份。同一股票池的日期必须能在年表内核验。标的至少 91 根，基准及可选行业至少 61 根，近期 21 个交易日须对齐。
3. 打开 **本机设置 → 交易日历** 检查目标日的北京时间。到 **报告中心** 选择该池和本地 CSV 生成日报。若年份尚未核定，先按补表说明核实完整年表。没有可用日线时保留缺项。
4. 使用命令行的研究者可走工作流的 `manifest` 本地 CSV 入口。记录证券代码、`currency` 为 `KRW`、价格口径、稳定 ID、基准、资料来源及带时区的 `observed_at`。`market.py` 联网行情路径及腾讯前复权不支持韩国。跨币种报告不自动按汇率换算。

韩国行情可从有相应权限的供应商或券商取得。[KRX Data Marketplace 使用条款第 10 条](https://data.krx.co.kr/contents/MDC/INFO/informationController/MDCINFO003.cmd) 对网站信息的复制、传播和分发有明确限制。本项目未提供下载 KRX 行情的接口，也未取得向下载者转授 KRX 数据的权利。

## 2026 年韩国交易日如何核定

- [KRX 主板规则](https://global.krx.co.kr/contents/GLB/06/0602/0602010201/GLB0602010201T1.jsp)和 [KOSDAQ 市场规则](https://regulation.krx.co.kr/contents/RGL/03/03020401/RGL03020401.jsp)规定常规交易时段为首尔时间 09:00 至 15:30。本项目只处理日间常规场，不含盘后或其他交易场所。程序再等 30 分钟，日线最早在北京时间 15:00 进入分析。
- 依据[韩国政府年度日历](https://www.kasa.go.kr/prog/plcyBrf/brief/kor/sub01_01_04/view.do?plcyBrfNo=202)、[节假日调整](https://www.mpm.go.kr/innovation2016/NewsPolicy/Newspolicy/index.jsp?cntId=4250&mode=view)、[地方选举日期](https://mnd.go.kr/bbs/mnd/11066/I_13195409/download.do)及 KRX 年末休市规则，录入 17 个周一至周五休市日，并与[年度市场日历](https://traderda.com/market/market-holidays)交叉核对。覆盖 6 月 3 日选举、7 月 17 日制宪节和 12 月 31 日年末休市。遇到后发临时通告仍须更新。
- 1 月 2 日只推迟开盘至首尔时间 10:00，收盘时间照常。参见[韩华投资证券年初通知](https://www.hanwhawm.com/main/bbs/noticeViewPop.cmd?mode=center&nn_id=67985)及[汉阳证券公告](https://www.hygood.co.kr/board/customerNotice/detail/1452)。
- 11 月 19 日开盘与收盘均延后一小时，首尔时间 16:30 收盘，北京时间 16:00 才达到程序的日线可用门槛。参见 [KOSPI 通告](https://kind.krx.co.kr/external/2026/11/05/000141/20261105000216/99303.htm)和 [KOSDAQ 通告](https://kind.krx.co.kr/external/2026/11/05/000145/20261104001218/70780.htm)。

## 台湾、日本评估

以下仅为后续接入评估。当前股票池不接收这两个市场的专用交易代码，勿借用沪深或韩国代码和日历。

| 市场 | 仍需处理的制度差异 | 接入前核对 |
|---|---|---|
| 台湾 | [TWSE 常规交易](https://www.twse.com.tw/en/products/system/trading.html)采用当地 09:00 至 13:30，另有零股与特殊撮合安排 | 区分上市和上柜市场，建立当地休市、临时停市、成交量单位与新台币口径。查阅[交易信息使用规则及合同](https://www.twse.com.tw/en/products/information/use.html) |
| 日本 | [东京证券交易所现货交易](https://www.jpx.co.jp/english/systems/equities-trading/index.html)分 09:00 至 11:30 和 12:30 至 15:30 两段 | 按年份核对收盘制度变动、交易代码和日元口径，核实日历。查阅 [JPX 市场信息使用政策](https://www.jpx.co.jp/english/markets/paid-info-equities/realtime/tvdivq00000020e5-att/b5b4pj000003wydi.pdf) |
