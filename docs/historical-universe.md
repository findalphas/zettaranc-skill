# 全球历史验证 · 交易所名册、退市样本与同仓对照

[项目首页](../README.md) · [随版结果与原件指纹](../zettaranc-research/data/historical-universe.json) · [复算入口](../zettaranc-research/scripts/historical_universe.py) · [单独复核程序](../tools/universe_audit.py) · [旧版六地科技样本](public-markets.md)

**补充复算**　原缺价七只中五只已补回 1,752 根日线，另核台湾 139 个窗口的双边进出日。见[新增数据、260A.T 反例和月报证据](delisting-checks.md)。下文保持原实验口径，便于追溯。

**把已经离场的公司放回历史名单，能否看到完整 B1 持续领先当地 ETF？** 按下面的名单和成本假设，2026 年前九个月七组样本的 B1 信号平均都落后于当地参照。2025 年沪市与台湾样本曾领先。不同年份和报价来源会改变观察结果。所有结果均为事后回放，缺乏完整交易状态，不代表实际成交或讲者账户。

## 在工作台亲手核对

1. 双击 `Open.cmd`，打开「实验与跟踪 → 全球历史验证」。随版结果可离线查看，无需下载原始行情或安装 PDF 工具。
2. 选择「美国标普历史池」和「2026 年 1 至 9 月」。查看 86 个 B1 触发如何分成 75 个可计价和 11 个未到期。展开「逐只证券与来源」输入 `JNPR`。历史名单保留这家公司，原件不足时显示缺数据。
3. 换到「台湾上市证券」和「2025 年」。150 个 B1 中只有 46 个观察窗口能按假设计价。先看这批缺口，再读平均值。切换地区或区间不会联网。
4. 点击「导出 Markdown」获得各市场简报，或「导出 JSON」检查逐股计数、名单、来源、费用与摘要。切换为个人研究后可以打开「在本机下载或重算」，更改成本、选择是否只用主行情来源，再点「下载并复算」。只重算当前所选市场，两个期间同时生成。联网会向公开源发送代码和日期。点击「停止后续下载」将在本批完成后停止，下次复用已存文件。
5. 同一目录再点「用缓存复算」，勾选「缺交易状态不计价」。未提供独立状态的样本在该模式下没有可确认成交。下载受限、证书失败或接口异常时请保留错误提示，仍可返回「查看随版结果」。勿绕过数据源使用限制或关闭 TLS 验证。

## 怎样构造历史股票池

2024 年末固定观察范围。按 SHA-256 对文本 `V2.15|2024-12-31|` 加供应商证券代码排序，每池取前 60 个。代码内包含原来的市场后缀。抽样不读取以后收益，也不因后续退市、无价格、交易中止或缺少信号更换对象。此规则在历史期间结束后设计，无法作为事前注册的证据。按现有历史登记回放当时的观察对象另见[历史名单实验](cohorts.md)，真正的后续观察见[预登记](forward-study.md)。

|样本及参数|历史口径|候选池|基准|有价格的抽样证券|有效日线|
|---|---|---:|---|---:|---:|
|深市 CN|[上市表](https://www.szse.cn/api/report/ShowReport?SHOWTYPE=xlsx&CATALOGID=1110&TABKEY=tab1)与[终止上市表](https://www.szse.cn/api/report/ShowReport?SHOWTYPE=xlsx&CATALOGID=1793_ssgs&TABKEY=tab2)，0 和 3 开头 A 股按上市和摘牌日回推|2,847|510300.SS|60|40,373|
|沪市 SH|[上交所股票列表](https://www.sse.com.cn/assortment/stock/list/share/)的主板 A 股及科创板，加[终止上市表](https://www.sse.com.cn/assortment/stock/list/delisting/)，核对分页总数|2,274|510050.SS|60|40,213|
|美国 US|[历史成分重建](https://github.com/fja05680/sp500)中 2024 年 12 月 23 日的标普 500 截面，按代码计算，含公司不同股类|503|SPY|58|40,515|
|香港 HK|[2024 年 11 月 29 日指定证券名单](https://www.hkex.com.hk/eng/market/sec_tradinfo/ds20241129.htm)，代码小于一万且豁免栏为空。包含符合条件的非普通股证券，范围小于全港市场|664|2800.HK|60|39,026|
|台湾 TW|[台湾证券交易所 2024 年末日表](https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20241231&type=ALLBUT0999&response=json)中四位、首位非零的代码，核对[终止上市记录](https://www.twse.com.tw/company/suspendListingCsvAndHtml?lang=en&type=html)|1,035|0050.TW|60|39,971|
|日本 JP|[JPX 2024 年 12 月证券月报](https://www.jpx.co.jp/english/markets/statistics-equities/price/dh3otn000000p9x4-att/st_202412.pdf)与[退市档案](https://www.jpx.co.jp/english/listing/stocks/delisted/archives-01.html)，月内出现可能包含月末前离场者|3,986|1306.T|55|36,179|
|韩国 KR|[KIND 上市公司](https://kind.krx.co.kr/corpgeneral/corpList.do?method=loadInitPage)回推有价证券市场普通股，补入[摘牌记录](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain)中的公司|848|069500.KS|60|38,462|

共 12,157 个市场代码，抽取 420 个，其中 413 个取得部分或全部日线，另有七只参照。274,739 行包含参照与预热。结果覆盖 179,040 个候选证券日。回放时使用 2024 年日线预热，分 2025 年及 2026 年 1 月至 9 月两段，持有路径不跨期。每个市场交易日期取本组所有证券的当地时间戳并集，零成交、缺价及无效 OHLC 不填。共同缺失的交易日可能无法发现。缺口会中断连续预热，恢复后需累积 91 行个股数据。

### 哪些信息当时还不可见

- 标普的[12 月 6 日公告](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20241206-1475790/1475790_dec2024apowday.pdf)和[12 月 18 日公告](https://www.spglobal.com/spdji/en/documents/indexnews/announcements/20241218-1475819/1475819_ctlt5.pdf)均在 12 月 23 日开盘前生效。程序从上一期集合应用 APO、WDAY、LII 替代 QRVO、AMTM、CTLT，核对重建文件差集。该项只核对最后一次调样，其余历史成分仍来自事后重建。
- 美国抽中 [JNPR](https://www.sec.gov/Archives/edgar/data/1043604/000119312525154400/d912160d8k.htm) 与 [DFS](https://www.sec.gov/Archives/edgar/data/1393612/000119312525122107/d928199d8k.htm)，按合并及停牌披露保守截断。两只均缺整段日线。日本缺 1712.T、260A.T、3458.T、5251.T 和 7125.T。前三者可在退市表核对，后两者在 2024 年 12 月 JPX 月报的 TPM 行没有月成交价格。缺行情不能直接推定破产。
- 香港按[主板长期停牌报告](https://www2.hkexnews.hk/-/media/HKEXnews/Homepage/Exchange-Reports/Prolonged-Suspension-Status-Report/psuspenrep_mb.pdf)的 2026 年 11 月 30 日版核对 0468、1448 和 0754，原件 SHA-256 为 `1aea5e37b9b29b7327ef109d44456574ecc76bb48757ce97d300b2899d44b163`。另按 [0489 预期最后交易日](https://www1.hkexnews.hk/listedco/listconews/sehk/2026/0212/2026021201453_c.pdf)和 [1558 撤销上市批准](https://www1.hkexnews.hk/listedco/listconews/sehk/2025/0805/2025080500008_c.pdf)设置停止边界。仅与[披露易已除牌代码](https://di.hkex.com.hk/di/NSDelistedStockList.aspx?lang=EN)重合而无日期的记录单列待核，防止把代码复用误当除牌。
- 交易所当前列表加摘牌表可以找回部分离场者，仍可能遗漏改名、换码、跨板、重新上市、清算价格和早期停牌。韩国摘牌表只有五位公司号，补零推定普通股，五个抽中对象在界面标注待核。其原上市日无法全部核实。纳入名单并不保证发生过正常交易。
- 事后获得的停止边界用于核对可交易性，边界日及以后不再计入信号，之前触发且跨越边界的观察记为未结。不会利用未来公告提前卖出。没有把 2026 年采集的名单或价格描述为交易当时已取得的原件。该方法减轻幸存者偏差，仍有身份、截点、选择和数据修订偏差。固定集合没有跟随 2025 年以后的指数成分调整。

## 结果及不确定性

每个候选日先区分停止观察、缺资料、J 不在低区、仅低 J、完整 B1。C 组为日线 J 小于 13，包含 D 组完整 B1。[信号计算](../zettaranc-research/scripts/engine.py)与原项目共用。收盘判断，下一开盘进入，持有 20 个当地观察日后在下一开盘退出。双方每边各按 5 基点手续费和 5 基点滑点处理，压力情景单边再加 20 基点。没有计入本地税表、逐笔冲击、股息、汇兑和整手约束。

以下均为平均相对当地 ETF 的净变化，单位为百分点。第一列为 2025 年，其余列为 2026 年前九个月。仅在可观察的窗口上计算，股票和参照按相同日期与成本。间隔后同股同组只取第一个信号，之后 20 日跳过，即使先前窗口缺价也不改选。信号高度重叠，不能当作独立试验。

|市场|上期 B1 超额|本期 B1 触发|可计价|亏损|低 J 超额|B1 超额|间隔后 B1 超额|共同可比起点|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|深市|−0.268|97|73|44|−1.815|−1.118|−1.071|35|
|沪市|+1.371|88|69|47|−0.542|−3.004|−2.983|44|
|美国|−1.536|86|75|42|+0.092|−1.168|−1.597|49|
|香港|−1.350|24|15|8|−2.335|−2.286|−3.021|7|
|台湾|+0.974|119|93|52|−4.432|−4.917|−4.704|45|
|日本|−0.323|83|68|35|−8.226|−0.977|−0.230|46|
|韩国|−2.502|52|36|20|−4.691|−6.819|−4.932|20|

两期合计 1,322 个 B1，991 个可按假设计价，其中 526 个扣费后亏损。其余 183 个未到期、136 个缺路径、12 个开盘所在日价格区间为零。无独立交易状态时，严格模式可确认的窗口为零。这里的亏损看个股本身，与是否跑赢参照是两个问题。

资金对照把初始资金分成 21 份，每个观察日轮到其中一份，当日入选证券等权。任一足期交易缺失，就不显示整组累计净收益。到期回撤只在子组合退出时更新，会漏掉持有中的波动。另取两组都触发且均可结算的共同起点，使用相同资金份额与参照。筛掉未结窗口用到了后续事实，该组结果仅作敏感性检查。持有期内最差单笔低价相对入场价的跌幅另列，未计出售成本。

### 独立计价和第二来源

- 主程序逐笔用 Decimal 交叉核对手续费及滑点。另用[核对脚本](../tools/universe_audit.py)读取导出明细，按行情原件检查入场日、退出日、成本、相对收益及分组。验证 30,440 个 C、D 窗口，其中 24,568 个可计价。C、D 有重叠。两份程序共用实际行情读取和信号定义，未进行外部第三方审计。
- 主来源为 [Yahoo Finance 历史行情](https://finance.yahoo.com/)，保留价格口径。九个缺整段代码使用第二来源补回。腾讯提供 300391.SZ 前复权及 0489.HK、1558.HK 的日线。台湾证交所提供 6288.TW 的 20 个月份原件。韩国 Naver 提供五只摘牌对象的历史报价。整只替换，未把不同来源逐日拼接。原始价、调整价及成交量口径可能不同。
- [台湾 2025 年 8 月 1 日收盘表](https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20250801&type=ALLBUT0999&response=json)覆盖 61 只，包括基准。回放数据只有两只具备当日有效报价。前后相邻交易日均有 61 只可比，其中各 54 只收盘价在万分之一容差内，成交量口径也有差异，故未用该表填单日空缺。
- 用腾讯替换香港整组日线，2026 年前九月可计价的 B1 从 15 个变为 60 个，平均净超额从 −2.286 变为 −0.251。用 Naver 替换韩国整组，36 个变为 44 个，−6.819 变为 −5.889。变化同时反映覆盖、报价与信号选择，不能全部归于选股规则。没有把第二来源与原组重复合计。

## 从命令行复算

所有命令从项目根目录执行。默认只读随版汇总。第一个示例可在无个人资料、无网络的新副本中运行。第二条显式联网取得美国样本价格。第三条用相同缓存复算并写入新的本地导出目录。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/historical_universe.py
python -B -X utf8 zettaranc-research/scripts/historical_universe.py --fixed --folder local/universe215 --region US --fetch
python -B -X utf8 zettaranc-research/scripts/historical_universe.py --fixed --folder local/universe215 --region US --cost 30 --export local/us-cost30
~~~

- `--fixed` 直接使用随版证券名单，跳过交易所名册。工作台也采用这种模式。代码仍会核对程序和名单摘要。
- 不传 `--fixed` 时从名册原件重建。按 `--region CN`、`SH`、`US`、`HK`、`TW`、`JP` 或 `KR` 单独执行，省略则按顺序运行七组。日本月报重建与从名册复算需要可选工具 PyMuPDF，可先执行 `python -m pip install pymupdf`。JPX 退市档案链接会随年份滚动，如年份不匹配会拒绝旧实验，请改用原始存档或随版固定名单。
- 从名册重建默认仍按相同规则取前 60 个。可用 `--limit 0` 对单一股票池全部代码取数。全池需要数千次请求及较大内存，先核对服务条款和访问额度，不要在限流时反复请求。全量取数入口可用，随版结果只覆盖表中的抽样证券。不同批次应使用不同的原件目录。
- `--primary-only` 只读主来源。若之前仅取得补充原件，首次切回主来源时需另外带上 `--fetch`。网络异常会停止下载，仍可保留已经核实的原件。仅将 404 或 410 视为历史无法取得。若系统信任库无法验证台湾证交所，使用可信的 `--ca-file` 证书包，或在安装了 certifi 的解释器下运行。
- 每份行情与名册保存独立的 `.info`，包含来源地址、采集时刻及 SHA-256。只复用完整且指纹匹配的本机缓存。导出目录必须是新目录，包含 `summary.json`、`report.md` 和按市场命名的 `.jsonl`。每行分别记录筛选或信号结算，保留缺项原因。

### 如何补逐日交易状态

交易状态 CSV 为一个市场一个文件，首行需为 `symbol,date,state,known_on,source`。状态可以是 `open`、`halt`、`no_buy`、`no_sell`、`delist`。使用随版市场代码和 ISO 日期。每个证券日仅限一条，含完整 HTTPS 来源。代码和日期要与本批次一致。以下行用于解释格式，不能作为真实交易凭据。

~~~csv
symbol,date,state,known_on,source
EXAMPLE,2025-01-03,halt,2025-01-06,https://example.org/notice
~~~

`date` 为交易状态发生日，`known_on` 为记录首次可查日。迟报事实用于事后验证当时能否成交，不提前进入量价判断。摘牌日开始阻止继续模拟，买入日禁买、卖出日禁卖或期间停牌均另行标明。严格模式要求标的和基准在入场与离场日都有可适用的信息。手填资料的真实性仍须独立核实，程序没有模拟排队、交易所撮合、每手股数或全部临时停牌。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/historical_universe.py --fixed --folder local/universe215 --region US --status local/us-states.csv --strict
~~~

### 从名册重新开始

下列第一条请求名册和行情并导出逐日审计明细。第二条仅在同批原件上离线核验。第三条会再访问香港、韩国和台湾的对照资料。核对脚本要求原件归一化后的价格与随版输入相同，若数据源已更正或滚动，比较新批次与随版差异，不能强制通过原实验。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/historical_universe.py --folder local/universe-origin --fetch --export local/universe-output
python -B -X utf8 zettaranc-research/scripts/historical_universe.py --folder local/universe-origin --expect a35785411240d3553ab0281b99c1990850c017c3790d48a21193eb836027d785
python -B -X utf8 tools/universe_audit.py local/universe-origin --events local/universe-output --alternative --fetch --export local/universe-check.json
~~~

本次主实验使用 2026 年 12 月 16 日 14:45 至 15:08 UTC 采集的 455 份资料，含历史名册、日线和月表。部分旧日线源来自当日滚动五年查询，新请求使用固定时间范围。归一化区间均为 2024 年 1 月 1 日至 2026 年 9 月 30 日。结果摘要覆盖采集时刻和原件哈希，新下载即使数值一致也会产生自己的摘要。七组市场结果 SHA-256 为 `a35785411240d3553ab0281b99c1990850c017c3790d48a21193eb836027d785`，含异源资料的单独计价核对 SHA-256 为 `6e2b67480b0889475334d544e1f46f02d8a16ceff584812a077005c5732cd15f`。随版只发布名单、统计、来源及核对摘要，不分发行情原件、个人资料或本机路径。
