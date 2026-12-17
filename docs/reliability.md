# 复核一条判断，查回当时的依据

[使用中心入门](getting-started.md) ｜ [交互图谱](atlas.md) ｜ [更新与审核](knowledge-updates.md) ｜ [报告生成](report-recipes.md)

## 第一次使用

双击 **Open.cmd**，点侧栏的离线阅读页，在使用中心打开图谱，搜索 B2。点开概念卡的规则，核对条件、失效和参照段。再打开 W362、W365 看两种量能要求的区别。两篇资料均为整理来源，不能据此认定整套程序参数来自讲者。

如需在 Codex 中提问，先按[安装指南](getting-started.md)安装技能，再任选一段发送。仅打开工作台不会安装技能。未初始化或未采纳过资料时，本地增量可能为空。

> 请用 $zettaranc-research 离线检查 B2。分开列出整理稿怎么说、现行程序怎么算、实验条件改了什么。逐条给出出处和相反证据，缺证时直说。

> 请用 $zettaranc-research 查询截至北京时间 2026 年 12 月 15 日 15 点本机已采纳的增量，只看资料日不晚于 12 月 10 日的内容。选一条从原段追到批次、审核和发现记录，列出哪些资料因日期缺失被排除。请勿联网。

> 请用 $zettaranc-research 在本机复核使用中心 6 月 11 日的模拟日报，重算信号，检查前期引用，再核对当周周报。分别列出已验证、环境变更和没有复算的部分。

## 读懂五层证据

|层级|能回答的问题|不能据此推断|
|---|---|---|
|原始资料入口|资料索引指向何处，何时发表，谁整理|外链未核实全文，未必是第一手录音或讲者原话|
|纪要整理|日期页、段落与上下文写了什么|不能把讨论日直接当作公开日|
|体系归纳|概念、术语和观点之间有什么关系，有哪些分歧|同词、同场和同址不能证明内容一致或存在因果|
|量化代理|当前基础规则怎样把描述转成可复算条件，何时失效|阈值属于项目的操作定义，不能据此宣称胜率|
|实验规则|改动哪个条件、对照哪条基线、为什么保留|实验口径不会自动修改正式信号|

[规则目录](../zettaranc-research/data/rule-registry.json)列出七条基础说明及五条实验说明。它用于解释程序，编辑此文件不会改变信号。只在全期图谱关联当前规则，按日期截断时不展示全期解释。以下命令均从项目根目录执行。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/evidence_layers.py B2
python -B -X utf8 zettaranc-research/scripts/atlas.py show W362
python -B -X utf8 zettaranc-research/scripts/atlas.py show B2 --json
~~~

## 分开问资料日期和本机采纳时间

举例说，1 月 8 日的文章在 2 月 1 日被发现，2 月 3 日经审核采纳，2 月 6 日被撤回。回看 2 月 2 日时只可能有候选，4 日可查到生效摘要，7 日按当时状态已停用。今天的有效版本无法替代这三个截面。

- `--end YYYYMMDD` 约束资料日期。单独使用时会按当前有效版本回看。核实日期优先，图谱可加 `--strict` 排除只有来稿日期的记录。
- `--as-known-at` 约束发现、决定和批次生效时间，必须带时区。未指定资料日时按截点所在的北京时间日期筛选。显式资料日不得晚于此日。只有日级公开日期的材料不能证明日内几点已公开。
- 图谱默认使用随项目发行的资料。显式启用 `--include-local` 才引入个人增量。公开部分始终基于当前发行版按日期过滤，不能证明某一旧版本当时已收录。旧批次没有采纳时间时保留在正常查询中，按时刻重放排除并报告，依赖不全的记录也会排除。
- 审核采纳的稿件可以沿段号查到生效版本、批次指纹、候选编号、发现及审核时刻。手动导入仅显示已有记录。网页换版不会把旧审核凭据挪给新版。原始候选、审核单和资料正文在本机分别保管，缺少档案时不要推定审核来源。
- 图谱只展示生效稿。`knowledge.py trace` 单列当时待核的线索，已审核的结果不再算作待核。按时刻重放不能追加 `--validate-b2` 的事后教学检验。请求使用个人数据时，在本地核实后再决定分享范围。

~~~powershell
$at = '2026-12-15T15:00:00+08:00'
python -B -X utf8 zettaranc-research/scripts/note_versions.py list --at $at --json
python -B -X utf8 zettaranc-research/scripts/knowledge.py trace B2 --end 20261210 --as-known-at $at
python -B -X utf8 zettaranc-research/scripts/atlas.py audit --include-local --as-known-at $at
python -B -X utf8 zettaranc-research/scripts/atlas.py export --include-local --as-known-at $at --end 20261210 --open
~~~

增量导出写入 `local/atlas/`，文件名保留时间截点。进入导出的图谱搜索实际增量编号，打开日期页查审核凭据，再点同址出处。浏览器内调节资料日只会缩小已导出的范围，改变采纳时刻须重新导出。原文链接依赖项目目录。

## 核对日报和后续报告

V2.16.5 可以读取 V2.16.0、V2.16.1、V2.16.2、V2.16.3 和 V2.16.4 的日、周、月报。即使两份日报都标着 V2.16.1，复盘程序也可能不同。核对旧日报时，在命令末尾加 `--json`，先看三个字段。

|字段|怎样判断|
|---|---|
|`verified`|为 `true` 表示本次检查范围内的原件通过校验。检查范围见 `scope`。|
|`replayed`|为 `true` 表示已用封存日线重算信号且结果一致。不加 `--replay` 时为 `false`。|
|`changes`|列出当前与签发时不同的部分。`context` 指复盘程序，`signal` 指信号程序，`calendar` 指交易日历。|

**旧日报为什么显示差异？** V2.16.5 调整了量价边界和复盘校验，规则目录也随版更新。旧日报可能同时列出 `signal`、`context`、`registry`。例如对 V2.16.4 教学日报使用 `--replay`，程序会核对旧信号、扫描、日历及封存输入。校验通过并调用封存的计算规则时，`original_signal` 为 `true`。这只能说明旧信号能按原条件复现。要看新规则的影响，请另行生成新报告并保留原件。仅路径发生变化且整组摘要可还原时才标记 `layout_migrated`。详情见[原件与规则对照](history/README.md)。

双击 `Open.cmd` 初始化演示。使用 Python 3.14 或以上版本，在[项目根目录](command-line.md)执行以下命令。处理自己的日报时，将路径换成含 `report.json` 的那一级目录，保留同一归档内各日期的相对位置。

~~~powershell
$demo = 'local/starter/demo-2.16.5'
python -B -X utf8 zettaranc-research/scripts/report_evidence.py "$demo/2026-06-09" --trace W362
python -B -X utf8 zettaranc-research/scripts/report_evidence.py "$demo/2026-06-11" --replay --json
python -B -X utf8 zettaranc-research/scripts/report_evidence.py "$demo/week-2026-06-12"
python -B -X utf8 zettaranc-research/scripts/report_evidence.py "$demo/month-2026-06-12" --json
~~~

在 6 月 9 日的模拟日报中，`--trace W362` 会命中实验规则 B2-20。沿同一主题查看参与计算的 B2-01、对应标的、当日信号、反证及实际研究结果。若只想按主题查，可换成 `--trace B2`。当前池的回算证据不足，不能推断 B2-20 的有效性。加 `--json` 可以查看封存的解释、失效条件、对应研究统计及样本字段。没有相关信号的日报允许返回零个关联标的。

|想知道什么|查看哪里|
|---|---|
|正文和输入是否变过|`digest` 核对 JSON，`evidence_lock` 核对 Markdown、有效日线快照及标的清单。`inputs.json.gz` 保存截止日内实际用到的日线，相同序列只保存一次|
|当时用的哪个版本|清单保留封存时刻、程序、基础参数口径、配置、交易日历、规则目录和参考资料指纹，以及实际关联的案例库、研究计划、持仓事件和复核说明指纹|
|个人知识是否用于打分|当前工作流不读取个人知识批次。`knowledge.local_read` 为假、`used_batches` 为空。参考库指纹仅用于对比版本。人工研究另引的增量，请在研究记录中单列编号|
|现在还能重算什么|日报加 `--replay` 重新计算封存日线的信号。加 `--config 文件路径` 比较配置。未封存完整的外部文件，无法据此重建持仓流水、组合归因和整项研究统计|
|前期结论是否被换过|同目录有前期日报时核对直接引用，单独复制一天时提示仅核对本期。周报和月报验证各自指向的日报及摘要，重算需逐日执行|

命令退出码 `0` 表示检查通过且未发现差异，`1` 表示校验完成但当前环境或指定配置有差异，`2` 表示复核未完成。即使原信号复算一致，只要列出 `context` 变化，退出码仍为 `1`。信号程序或日历发生变化时，请取回签发时的程序和日历再重算。V2.0.0 至 V2.2.0 的旧报告只支持核对原始归档 JSON、日期与版本，无法补出当时未保存的输入。

遇到损坏或缺档，保留原目录，检查[私人备份](local-backup.md)。指纹能发现内容变化，不能证明材料真实、作者身份或外部时间。查询市场休市、提前收市或缺失年份请查看[交易日历](trading-calendar.md)。
