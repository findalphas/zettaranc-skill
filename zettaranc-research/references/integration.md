# 两个来源如何进入判断

截至 2026-12-14，以 [GitHub 固定版本](https://github.com/lululu811/zettaranc-knowledge/tree/4512a341cdfff41d475172618c60b5d5a0181fc4) 的八个分类为骨架，对齐 [网站概念页](https://zknowledge.site/concepts/) 和 [材料目录](https://zknowledge.site/materials/)。两边共享大量整理材料。一条断言在两个地方重复出现，不能算两次独立验证。

## 可复查的索引

[graph.json](../data/graph.json) 中每个节点有原题、归类和两个网址。按小写及去空格标点的标题匹配，88 个 GitHub 概念全部找到对应网站页，网站另有 18 个概念。K 和 W 各存正文中指向已收录概念的双括号链接，排除自环并在页内去重，共 482 和 592 条有向关系。这里不统计网站导航、实体与未收录词，和线上关系图的口径有别。

- cited 由 GitHub 条目中原材料日期和规范化标题同时匹配 [本地来源表](../data/sources.json)。82 个概念得到 239 条对应，涉及 143 个不同材料页。仍须复核作者与上下文。
- hits 对 614 页标题和正文做规范化字面查找，83 个概念共 1,723 条命中，涉及 489 页。标题优先，正文频次至多计九次。命中只供定位。两类计数有交集，不能相加为新增材料。
- 执行 `python -X utf8 scripts/note_history.py b2` 查看一跳关系和两类出处。执行 `python -X utf8 scripts/lookup.py --source W362` 定位原材料。分析报告只引用人工挑选的相关资料，并按资料日过滤。全期概念名和固定规则只用于回顾。
- 未收录站点全部训练卡、完整视频及个人交割单。原 [概念手册](concepts.md) 保留 88 项历史版本，下面逐项列网站新增的用途。所有新增筛选、图形代理与时间窗见 [计算约定](research-rules.md)。

## 18 个新增概念

|概念|纳入研究的方式|需排除的误读|
|---|---|---|
|[B1 补丁](https://zknowledge.site/concept/b1补丁/)|已完成周线方向的独立筛选|不能用未收完的周线提前确认|
|[KDJ](https://zknowledge.site/concept/kdj/)|日 J 低区和转向分开记录|连续超卖也可能下行|
|[BBI](https://zknowledge.site/concept/bbi/)|与外部白线、双 EMA 同行比较|同名线可能不同公式|
|[倍量柱](https://zknowledge.site/concept/倍量柱/)|与上一交易日比量，再检查底部与关键位|昨量过低会夸大倍数|
|[天量柱](https://zknowledge.site/concept/天量柱/)|核对异常换手和推进效率|低位新信息和高位分歧不同|
|[关键 K 实战](https://zknowledge.site/concept/关键k实战心法/)|先选改变区间的 K，再区分转折与衰竭|收盘回箱是反证|
|[四分之三阴量](https://zknowledge.site/concept/四分之三阴量线/)|只检查关键突破后的第一根|延迟数天再套公式无效|
|[图形与消息](https://zknowledge.site/concept/图形走在消息之前/)|并列公告发布时间、异动日和后续兑现|不能推断内幕或已知消息|
|[战略回撤](https://zknowledge.site/concept/战略回撤/)|比较权重贡献与全市场宽度|无法从一根阴线验证意图|
|[筹码循环](https://zknowledge.site/concept/筹码不死循环/)|把换手和成本带变化放在一条时间轴|成交总量不能识别最终持有人|
|[村委会](https://zknowledge.site/concept/村委会/)|按语境核对核心资产与权重角色|没有固定成分和政策担保|
|[ETF 策略](https://zknowledge.site/concept/etf策略/)|核对趋势、成分、集中度和轮动|分散个股后仍可能集中于同一风险因子|
|[止损](https://zknowledge.site/concept/止损/)|交易前锁定依据与口径，保留首次触发|不能将波段亏损改记长期持有|
|[超短线交易](https://zknowledge.site/concept/超短线交易/)|先复核交易制度、分钟数据与可卖数量|日线不给分钟执行结论|
|[知行合一](https://zknowledge.site/concept/知行合一/)|区分判断错误、执行偏差和规则内损失|盈利不能证明合规|
|[散户不死牛市不止](https://zknowledge.site/concept/散户不死牛市不止/)|对照最大浮盈、已实现损益和回吐|口号不能判断牛市终点|
|[490 场景题](https://zknowledge.site/concept/490别把送分题做成送命题/)|用截点盲判和下一截面再评分|事后识图不能代替事前决策|
|[黑话词典](https://zknowledge.site/concept/z哥黑话词典/)|先查角色，再回读日期和市场|同一昵称跨期可能换人|

## 影响结论的版本冲突

1. **量增多少算 B2。** [W362](https://zknowledge.site/materials/知行小菜鸟/202601080056-151还没搞懂B2买点一文讲透B1B2B3核心逻辑/) 明列两成增量，[W365](https://zknowledge.site/materials/知行小菜鸟/202601100122-152B2战法实战体系三大暴力图形与五条铁律/) 述及超过昨量。报告标出“仅增量版”与“双口径”。阳线、涨幅、J 与有效前态仍须一同检查。
2. **换手分母和阈值。** [W605](https://zknowledge.site/materials/TANGOO/202602200801-新增B1补丁/) 是周线顺序，[W606](https://zknowledge.site/materials/TANGOO/202603151539-新增B1补丁换手限制/) 另谈换手。后者区分流通和自由流通，也说明作者自己调整过筛选数值。脚本只把常规流通口径的三根大阳累计与涨幅双 30 单列，不把整理者自行选择的 38、62 当作统一参数。
3. **B3 到底在什么位置。** [4 月 12 日](../data/notes/20260412.md#W2) 对应 W273 的系统冲击和单针语境，[4 月 15 日](../data/notes/20260415.md#W2) 对应 W274 的序列语境。前者需要外部图形，后者可对照 B2 的后续。二者既不同步，也不能互相补足前提。
4. **S1 未出是否继续等。** [20260208:L64](../data/notes/20260208.md#L64) 与 [20260322:L16](../data/notes/20260322.md#L16) 展示退出依据的变化。跨期只能说铜类讨论的变化，不能还原某证券的完整交割记录。

先由 [研究入口](../SKILL.md) 确定问题，再查来源。数据结构只帮助回读，不能从链接数量给买点或股票打分。

