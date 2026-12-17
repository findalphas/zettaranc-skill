# 从直播纪要查证一项判断

[原文归档与缺口](originals.md) · [逐条核对归档状态](../zettaranc-research/references/originals.md) · [打开 2026 年 8 月 19 日的资料页正文](../zettaranc-research/data/notes/20260819.md#src-W295)

[交互知识图谱](atlas.md)可从术语反查段落，也可从段号反查引用它的观点。使用中心的纪要、名词表和来源目录都提供图谱入口。

[使用中心入门](getting-started.md) · [逐场日历](../zettaranc-research/references/calendar.md) · [名词大全](../zettaranc-research/references/glossary.md) · [资料来源](../zettaranc-research/references/sources.md)

如需查新资料、辨别修订或比较 B2 的两种量能条件，见[知识更新与回滚](knowledge-updates.md)和[配对复核示例](knowledge-example.md)。

## 我想先看懂一个案例

在日历中点日期可读整页，点段号可直接定位。也可以把下列问题复制到 Codex 新对话。

> 使用 $zettaranc-research，离线找出 2026 年 3 月 22 日第 L16 段，连同前后一段核对。分开解释“江铜”、泛指的铜板块以及防守价位，指出哪些说法只是整理者的解读。给我可以点击的正文链接。

从[该段](../zettaranc-research/data/notes/20260322.md#L16)回到[观点时间线](../zettaranc-research/references/evolution.md)。对照材料中讨论的是公司、行业、技术条件还是交易记录。若原文缺图、简称有歧义或资料日未知，就保留这个缺口。

> 使用 $zettaranc-research，对比 2026 年 4 月 15 日与 16 日可查到的 B3 表述。按严格资料日过滤，展示分歧、后续修正和反例，最后与当前程序的 B3 规则逐项对照。

可用[4 月 15 日的 W2](../zettaranc-research/data/notes/20260415.md#W2)核对。讨论日为 15 日，整页资料要到 16 日才齐。严格按日查询仍无法证明收盘前已经可见。

## 这些资料怎么读

|入口|适合查什么|
|---|---|
|[核心逻辑](../zettaranc-research/references/core.md) · [信号](../zettaranc-research/references/signals.md) · [仓位](../zettaranc-research/references/research-portfolio.md)|先选研究周期，分别写下配置仓与动态仓的失败条件|
|[逐场日历](../zettaranc-research/references/calendar.md) · [网页目录](../zettaranc-research/references/archive.md)|按讨论日找 146 个日期页，按资料编号找 647 条外部来源|
|[名词大全](../zettaranc-research/references/glossary.md) · [原附词表](../zettaranc-research/data/terms.md)|用 290 组称呼、公司代码和上下文辨认历史对象|
|[概念关系](../zettaranc-research/references/concepts.md) · [整合说明](../zettaranc-research/references/integration.md)|查 106 个概念的关联、资料层级和参数冲突|
|[观点演变](../zettaranc-research/references/evolution.md) · [案例](../zettaranc-research/references/cases.md)|核对 13 个主题中 54 条判断的适用条件、反面证据和修正|
|[工业富联双截面](../zettaranc-research/references/replay.md) · [历史规则](../zettaranc-research/references/research-rules.md) · [当前规则](../zettaranc-research/references/rules.md)|先读 8 月 31 日，再读 9 月 2 日，分开记录当时可见的信息与事后复核|
|[指标演算](../zettaranc-research/references/metrics.md) · [手工复盘表](../zettaranc-research/references/worksheet.md)|对照程序与手工核算，说明哪些变量仍缺失|
|[行情复核](../zettaranc-research/references/market.md) · [最终验收](acceptance.md) · [历史版本与升级](history/README.md)|核对当前方法、历史输入和原始发布记录|
|[高清知识图谱](knowledge-map.md) · [交互图谱](atlas.md)|从全局结构定位方法，再回到原文和反面证据|

**材料边界**　60 份微博整理稿共有 5,026 个 L 段。保留原段序号，涉及听众身份、个体经历或引流的部分作了隐去或概括。86 份补充摘要共 232 个 W 段，其中 12 份仅据汇编，另有 1 份日期待核。W 段是项目整理稿。姓名、持仓、收益和交易行为不能仅凭整理稿认定。相同内容的转引不能重复计票。外部署名和链接用于溯源，不代表获得再发布许可。

## 需要自己核对命令时

从含有 `Open.cmd` 的项目根目录打开 PowerShell，按[命令行指南](command-line.md)核对 Python 3.14 或更高版本。以下命令都能离线运行。

~~~powershell
$S = "zettaranc-research/scripts"
$D = "zettaranc-research/data"
python -B -X utf8 "$S/lookup.py" --at 20260322:L16 --context 1
python -B -X utf8 "$S/lookup.py" --name 688981
python -B -X utf8 "$S/lookup.py" --source W362
python -B -X utf8 "$S/note_history.py" b2
python -B -X utf8 "$S/note_history.py" --topic B3 --end 20260416 --strict
python -B -X utf8 "$S/views.py" B3 --end 20260415 --strict
python -B -X utf8 "$S/views.py" B3 --end 20260416 --strict --full
python -B -X utf8 "$S/analyze.py" "$D/examples/sh601138.csv" --market "$D/examples/sh000300.csv" --as-of 2026-08-31 --mode cn --term 工业富联 --source 腾讯前复权样本
~~~

`--term` 只放已经核实的原词。单股报告的纪要检索采用最后一根有效日线的日期。加 `--strict-notes` 可排除仅有文件日期的来稿，行情快照的严格模式另见[行情手册](../zettaranc-research/references/market.md)。全文未命中时仍可以查看主题依据，不能把主题推断成对个股的表态。

## 资料放在哪里

- `zettaranc-research/data/notes/` 存放日期页，段号和文件指纹由[基础清单](../zettaranc-research/data/manifest.csv)管理。`references/` 保存日历、名词、规则与案例。`scripts/` 保存检索、逐日分析与更新程序。
- 图册和网页快照请按[独立原始资料库指南](source-archive.md)单独保管。旧版用户迁移并校验之前不要清理 local。
- `local/` 由程序按需创建，Git 默认忽略。确认已恢复所需资料后，在项目根目录运行 `.\Open.cmd --check` 可刷新阅读页并核对演示。自选池、个人配置、导入批次、历史快照、案例库和真实报告需另行备份。[迁移前](upgrading.md)请先停用相关任务并核验完整备份。全局技能链接指向仓库内的技能目录，清空 `local/` 不会卸载技能。
- 想增加新资料时先读[增量更新与撤回](../zettaranc-research/references/updates.md)。`update.py` 默认只预览，写入的批次留在 `local/updates/`。`upstream.py` 需联网，仅检查公开来源变化。不要将个人目录直接提交到公开仓库。
