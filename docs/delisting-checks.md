# 退市样本和交易日证据复核

[首页](../README.md) · [原实验](historical-universe.md) · [结果与来源指纹](../zettaranc-research/data/delisting-checks.json) · [交易状态 CSV](../zettaranc-research/data/tw-trading-status.csv) · [核对程序](../tools/delisting_checks.py)

**如何核对原实验**　七组历史股票池的[原始样本与结果](../zettaranc-research/data/historical-universe.json)保留了当时的程序摘要。原实验及单独导出的历史 JSON 仍用 `version: 2.15.0` 标识计算方法。退市补充复算和配套工具于 V2.15.1 加入，结果单独保存。

目录整理时，七个计算脚本中有四个改名，其中三个的内容也有调整。[核验程序](../zettaranc-research/scripts/historical_universe.py)会先核对当前文件，必要时按[已审核的路径与摘要对照](../zettaranc-research/scripts/source-layout.json)还原旧标识，再与原实验逐项比对。若校验失败，请保留原件并检查程序与数据是否配套。

**补回离场公司的价格，会怎样改变结论？** 2025 年日本样本的完整 B1 增加四次，平均净收益相对当地 ETF 从落后 0.323 个百分点变为落后 1.384 个百分点。其中一只股票在信号出现前已公告会计调查。只看形态会错过这个风险。

## 用鼠标核对

1. 双击 `Open.cmd`，选择「模拟研究 → 实验与跟踪 → 全球历史验证」。选择「日本」对应的东京月表和「2025 年」，在「补充复算」里看新增的四个事件，沿链接核对原始披露。
2. 切到美国和台湾，分别比较补回行情和核对成交记录的结果。点击「导出增补核对记录」另存 JSON。页面下半部分保留最早的随版实验。两组数据来自相同股票池，不能相加。
3. 复核台湾交易状态时，在「个人研究」选择台湾，展开「在本机下载或重算」。从项目的 `zettaranc-research/data/` 选择 `tw-trading-status.csv`，勾选「缺交易状态不计价」。已有原件选「用缓存复算」，否则先核对联网范围再取数。资料只针对原样本，更新后若报价或窗口改变，不能套用旧比率。

## 固定规则，只补充证据

保留原来的[随版结果](../zettaranc-research/data/historical-universe.json)、选样、费用、日期和信号。原 420 只抽样证券中有 413 只有可用行情。新增五只，共 418 只。原来的 274,739 根加上 1,752 根，合计 276,491 根，含预热和参照。全样本完整 B1 从 1,322 次变为 1,326 次，可计价从 991 次变为 995 次，个股扣费后亏损从 526 次变为 528 次。窗口重叠，数据源的复权、舍入与成交量口径存在差异。

|代码|增补区间|新增日线|处理原则|
|---|---|---:|---|
|[JNPR](https://chartexchange.com/symbol/nyse-jnpr/historical/)|2024-01-09 至 2025-07-01|370|2024 年初五个预热日缺失，不跨源拼接。按[合并披露](https://www.sec.gov/Archives/edgar/data/1043604/000119312525154400/d912160d8k.htm)截断|
|[DFS](https://chartexchange.com/symbol/nyse-dfs/historical/)|2024-01-02 至 2025-05-16|345|根据[停牌披露](https://www.sec.gov/Archives/edgar/data/1393612/000119312525122107/d928199d8k.htm)从 5 月 19 日截断，剔除来源页 5 月 22、23 日记录|
|[1712.T](https://irbank.net/1712/chart?m=300)|2024-01-04 至 2025-12-18|480|同源分页交叠日必须一致|
|[3458.T](https://irbank.net/3458/chart)|2024-01-04 至 2025-05-28|341|保留退市前已成交日期|
|[260A.T](https://irbank.net/260A/chart?m=300)|2024-10-11 至 2025-08-29|216|按实际可查日期开始，不填上市前数据|

美国完整 B1 次数和相对表现未变，低 J 组另增 26 次可计价窗口。日本 2025 年完整 B1 从 92 次增至 96 次，可计价从 84 次增至 88 次，亏损从 31 次增至 33 次。日本低 J 组新增 113 次可计价窗口。美日两组 2026 年前九个月的完整 B1 结果不变。

### 260A.T 反例

- 2025 年 4 月 25 日，[公司公告](https://www2.jpx.co.jp/disc/260A0/140120250424523369.pdf)披露设立第三方调查委员会并延迟发布季度业绩。此条在信号出现前已公开，足以要求单独核实会计及披露风险。当时尚不能直接断言退市。
- 7 月 18 日，量价规则触发完整 B1。按项目原假设，7 月 22 日开盘 89 日元进入，8 月 20 日开盘 8 日元退出。每边 5 基点费用、5 基点滑点，模拟个股净变化 −91.03%，同期对照 +9.30%，相差 −100.33 个百分点。无法保证真实订单可以执行。
- [交易所 7 月 30 日作出退市决定](https://www.jpx.co.jp/news/1023/20250730-19.html)，8 月 31 日生效。决定日在信号之后，本例没有用后来的结论提前剔除样本。四个新增事件另按基准日历重排起止、用分数运算检查净变化、基准、成本压力和盘中不利变化，16 项差异均小于十亿分之一个百分点。

研究时应把已公开的财务异常与量价判断并列。不能根据这一只事后挑出的公司制定过滤条件，再把减去的亏损计作策略改进。

### 两只仍然缺行情的日本证券

逐项查看 JPX 月报中 5251.T 在观察期内的 21 个月及 7125.T 在摘牌前的两个月。价格、成交量、成交金额和有成交天数显示横线。不能据此填日线、判定每一天停牌或记为零收益。[7125.T 摘牌决定](https://www.jpx.co.jp/news/1021/20250127-18.html)于 2025 年 1 月 27 日公布，2 月 26 日生效。逐月链接与页码见文末。

## 台湾的交易日证据

从[证交所每日收盘表](https://www.twse.com.tw/zh/trading/historical/mi-index.html)核对 146 个不同交易日，按股票和日期去重得到 424 条记录。只把有开高低收、正成交量、正成交笔数、正金额并有价格区间的证券日作为当日交易证据。可知日按本次实际采集的 UTC 日期保守登记，未作当时筛选条件。

两期原本可计价的 46 和 93 个完整 B1 窗口，均在标的和基准进出两日找到交易证据。139 个窗口不包含缺价、期限不足或一字价等未计价样本。没有额外核实每个持有日的临时停牌、集合竞价排队和真实账户订单。此次只按完整 B1 的首尾日期收集，禁止把低 J 组少量碰巧有相同日期的结果当作全组验证。

另外比较两个端点开盘价比率。与主来源相差超过 0.2% 的两段均能用配股比例解释。对照的计算是原始开盘价之比除以调整后开盘价之比，再减一。

- [1530.TW 亚崴](https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2026%2F07%2F09+14%3A49%3A07&STOCK_ID=1530&SUBJECT=%E5%85%AC%E5%91%8A%E6%9C%AC%E5%85%AC%E5%8F%B8115%E5%B9%B4%E7%99%BC%E6%94%BE%E7%8F%BE%E9%87%91%E5%8F%8A%E8%82%A1%E7%A5%A8%E8%82%A1%E5%88%A9%E4%B9%8B%E9%99%A4%E6%AC%8A%E6%81%AF%E5%9F%BA%E6%BA%96%E6%97%A5%E7%9B%B8%E9%97%9C%E4%BA%8B%E5%AE%9C) 在 2026 年 7 月 27 日除权息，按每股配 0.09 股计算，差异约 −8.257%，吻合 7 月 2 日至 31 日的比率差。
- [2889.TW 国票金](https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2026%2F08%2F12+14%3A06%3A40&STOCK_ID=2889&SUBJECT=%E5%85%AC%E5%91%8A%E6%9C%AC%E5%85%AC%E5%8F%B8115%E5%B9%B4%E5%88%86%E9%85%8D%E7%8F%BE%E9%87%91%E8%82%A1%E5%88%A9%E6%9A%A8%E7%9B%88%E9%A4%98%E8%BD%89%E5%A2%9E%E8%B3%87%E7%99%BC%E8%A1%8C%E6%96%B0%E8%82%A1%E5%9F%BA%E6%BA%96%E6%97%A5) 在 2026 年 9 月 1 日除权息，每千股配约 8.9 股，差异约 −0.882%，吻合 8 月 12 日至 9 月 9 日的比率差。

保留原价格口径，未重复计入股数，也没有把现金红利算进价格回报。

## 复算方法

从项目根目录运行。日常查阅只需使用上方工作台。以下美国示例先按原版规则取数，再取得额外来源，结果写入新的独立目录。日本和台湾分别换成 JP、TW，输出目录也需相应更改。台湾会向交易所请求多个日期的收盘表，使用前先了解来源条件。已有完整增补缓存可以去掉第二行的 `--fetch` 离线重算。

```text
python -B -X utf8 zettaranc-research/scripts/historical_universe.py --fixed --folder local/universe215 --region US --fetch
python -B -X utf8 tools/delisting_checks.py --base local/universe215 --work local/extra215 --market US --fetch --out local/us-review
```

增补工具会核对原实验的标准化价格指纹。原来源已经滚动或发生修订时会中止，防止误把原数据变动算到新证据头上。用网页预览原始值和报告结果仍不需要联网。公开目录只保留派生结果、交易状态、网址、原件指纹和实际采集时间，不打包外站网页与全量行情。

## JPX 月报逐月页码

|月份|代码|页码|原件|
|---|---|---:|---|
|202501|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq000000m4xf-att/st_202501.pdf)|
|202501|7125.T|21|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq000000m4xf-att/st_202501.pdf)|
|202502|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq00000108rl-att/st_202502.pdf)|
|202502|7125.T|21|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq00000108rl-att/st_202502.pdf)|
|202503|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq0000013qhd-att/st_202503.pdf)|
|202504|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq000001g42r-att/st_202504.pdf)|
|202505|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq000001npcy-att/st_202505.pdf)|
|202506|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq000001rcoc-att/st_202506.pdf)|
|202507|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq000001v8kp-att/st_202507.pdf)|
|202508|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq00000250yh-att/st_202508.pdf)|
|202509|5251.T|15|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/sjcobq0000028moh-att/st_202509.pdf)|
|202510|5251.T|15|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi0000003gpq-att/st_202510.pdf)|
|202511|5251.T|15|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000000b8iv-att/st_202511.pdf)|
|202512|5251.T|15|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000000ldqt-att/st_202512.pdf)|
|202601|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000000qwo2-att/st_202601.pdf)|
|202602|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000000ut94-att/st_202602.pdf)|
|202603|5251.T|15|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi00000154re-att/st_202603.pdf)|
|202604|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000001dgdg-att/st_202604.pdf)|
|202605|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000001pn71-att/st_202605.pdf)|
|202606|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000001vdhm-att/st_202606.pdf)|
|202607|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi0000025drn-att/st_202607.pdf)|
|202608|5251.T|14|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000002b6op-att/st_202608.pdf)|
|202609|5251.T|15|[JPX 月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/vk0khi000002ly6h-att/st_202609.pdf)|
