# 从发现新资料到核实规则

[项目首页](../README.md) · [安装与升级](getting-started.md) · [查阅纪要](knowledge-library.md) · [B2 演示报告](knowledge-example.md)

## 第一次使用

1. 只想熟悉流程，可以先看上面的演示报告。打开工作台用 **Open.cmd**，在「Z 哥知识库 → 知识中心」选择模拟演练。若要同时安装 Codex 技能，再按[安装指南](getting-started.md)使用 **Start.cmd**。
2. 需要立即检查公开来源时，先准备系统已安装的 Python 3.14 或更高版本。双击项目根目录的 **CheckKnowledge.cmd**，每次都会尝试联网，不检查是否到期。它会打开本地报告。若浏览器未打开，到 `local/knowledge/live/runs/` 核对最新一份 `report.html` 的检查时间和缺项。
3. 先看有无来源失败，再看规则差异。展开标题，核对出处、日期、原文及反证。首次运行会列入此前没有检查过的旧文章。**候选数量不能当成新观点数量。**
4. 在 Codex 中打开本项目，复制下面的请求。接受、驳回或更正前先看预览。未决定时保留候选即可。

> 请用 $zettaranc-research 读取最近一次知识更新报告和全部待核候选，不联网。先告诉我哪些来源未完成、哪些内容可能重复，再按重要性列出三条值得核实的变化。标明前版、整理者、讨论日、资料日、原始段号和反例。没有证据的地方写明未知，暂不入库。

> 请用 $zettaranc-research 对比最近 90 天和此前的 B2 成交量要求。把明确修订、不同作者的说法和仅提到 B2 的纪要分开。离线复核量增即可和至少增加 20% 两种口径。举出改善和变差的案例，找不到就说明原因。

## 怎么判断一条变化值得采纳

- **先看来源。** 程序检查 [GitHub 知识库](https://github.com/lululu811/zettaranc-knowledge) 的文档对象和 [Zettaranc Wiki](https://zknowledge.site/) 的目录与正文，读取 [Wiki 订阅](https://zknowledge.site/rss.xml) 和 [手记订阅](https://zknowledge.site/blog/rss.xml)，另用 Bing 与 Google 新闻检索公开线索。搜索可能受地区、索引、上限或限流影响，不能覆盖登录后内容与所有直播。程序不会自动访问搜索结果里的任意网页。
- **再查时间。** 资料日指内容能被读到的日期，讨论日可能更早。原页同址修订、整理者转引和同文转载要分别核实。目录移除不会抹掉已有记录。网站每次检查新增页面并轮查最多 12 个已有页面。急需全面核查正文时才用 `--full`，可能耗时较长。
- **读懂等级。** A 表示有摘要，原链接和资料日与目录相符。B 有链接、日期和摘要。C 包括检索片段、缺日期、仅标题或与目录日期冲突的材料。等级说明出处是否容易查证，无法证明讲者亲自确认或策略有效。相同摘要只算一条线索。
- **看清差异。** 自动提取仅覆盖部分明确表述，包括 B1 的 J 值上限、B2 较前日量增、B3 实体幅度。问句、否定、不同基准和图中信息需要人工辨别。识别结果会与当前程序口径及同批表述比较，关联原观点、概念和反证。未提示差异也可能有新内容。
- **分开验证。** 确定有人提出某条规则是一项查证，判断该规则是否改善历史结果是另一项检验。新内容不会直接改变信号算法、历史报告或公开仓库。

## 读懂 B2 示例

[演示报告](knowledge-example.md)使用五条虚构候选，合并一条转载。两篇整理给出了不同门槛。可回到[观点手册](../zettaranc-research/references/evolution.md)核对 W362 和 W365 的来源。整理者有分歧时，要找到可核实的原话、日期和适用情境，才有依据说本人修订了规则。

对明确的“较昨日增加至少 N%”正整数条件，报告会按相同普通 B1 起点、等待期、费用与退出日进行配对，最多选取最小的 20 档。无确认的窗口按持有现金处理。先看两种规则是否真的产生不同交易，再看净差、跨年度覆盖、失效及反向案例。

示例只有 13 个可比窗口，只有 1 个窗口出现分歧。较严条件避开了一次亏损，同时没有产生任何成交。**这不足以支持提高门槛。** 内置教学行情只含两只股票和一个基准，存在事后选样、复权及交易状态限制。换用自己的数据时查[量化研究手册](../zettaranc-research/references/study.md)。本版自动配对检验只覆盖 B2 量能。

## 核实、采纳与撤回

复核新稿上下文时可以使用[交互图谱](atlas.md)。使用中心始终只含公开内容。采纳、停用或恢复后，按需重新导出包含本地增量的版本。

> 请用 $zettaranc-research 核对我指定的候选编号，允许打开原始来源。把支持和反对依据、作者身份、日期及可公开范围列出来。在 local 下另存一份单条审核草稿。保留原地址和候选编号，写原创摘要，能建立关联再填观点变化。先预览，不执行写入。

复核后可以让 Codex 按指定审核单和预览指纹执行一次。通过后，摘要会进入 `local/updates/`，可按原词检索。填入有效观点关系后，跨期查询也会显示这条观点。驳回仅留下决定和原因。来源再次修订会生成新候选。请按[本机备份说明](local-backup.md)一起保管 `local/knowledge/` 和 `local/updates/`。重新初始化无法找回已删除的审核历史。

> 请查看本地增量批次、替代稿和依赖关系，预览停用我指定的批次。说明哪些正文和观点将不再参与检索，如何恢复。不要删除文件。

更正时先导入新批次，确认新稿独立有效，再指定其替代旧批次。恢复旧批次会重新启用旧稿，替代稿仍保留。若只想保留旧稿，另行检查新稿依赖并预览停用。不会改写此前已生成的报告。

### 回看一次采纳或撤回

在「版本管理」找到对应批次或操作，点「按此时刻回看」。也能在「待核资料」按发现时刻回看。切换到查阅或重新检索时保留精确时间。手填北京时间时，小数秒支持 1 至 6 位，留空表示整秒。历史待核视图只读，返回当前版本再做审核。

## 知识检查的三种运行方式

|需要什么|运行时机|来源配置|
|---|---|---|
|工作台按计划检查|在[自动化中心](automation.md)预览并启用「知识检查」。服务运行时按每日指定时刻执行，不受 `interval_days` 间隔限制。|`local/knowledge/sources.json`，缺省使用[项目模板](../zettaranc-research/data/knowledge.json)。|
|临时联网查一次|双击 `CheckKnowledge.cmd`，效果等同于运行 `knowledge.py scan --live --open`。即使刚检查过也会再次尝试联网。|默认读取 `local/starter/knowledge.json`，文件不存在时使用项目模板。|
|由系统定时器按间隔触发|使用 `knowledge.py scan --live --due`，每次触发先判断是否到期，未到期不联网。|默认与手动检查相同，也可用 `--config` 指定独立配置。|

工作台的知识检查默认关闭，独立脚本不会自动注册系统任务。三个入口共用本机联网检查记录，手动扫描或配置变更可能改变下一次到期时间。请避免为同一批来源重复排程。两处个人配置不会自动同步，修改工作台来源后需重新预览并确认。搜索词会发给检索服务，不要填写账户、持仓或其他隐私信息。

> 请用 $zettaranc-research 离线预览知识更新计划。列出将访问的站点、搜索词、检查间隔、最近一次状态和下次到期时间。现在不要注册任务。

希望自动检查时，可在 Windows 任务计划程序中创建一个仅当前用户运行的任务，设为每天固定时间触发。程序选择本机已安装的 Python 3.14 或更高版本的 `python.exe` 完整路径，起始位置填项目根目录，参数填下面这一行。已有任务不会自动切换解释器。升级或移动项目前先停用任务，核对程序和起始目录后再恢复。

~~~text
-E -s -B -X utf8 zettaranc-research/scripts/knowledge.py scan --live --due
~~~

每次触发先按北京时间判断。初次或配置变化时立即检查，成功后默认间隔 7 天。部分失败仍生成报告，1 小时后允许再次尝试，实际执行要等下一次触发。未到期不联网。双击 CheckKnowledge.cmd 会立即检查，不受间隔限制。停用时在任务计划程序中禁用自己创建的任务。工作台里的「全部停用」只管自动化中心，其他授权见[停用清单](automation.md)。

## 命令参考

在项目根目录使用 Python 3.14 或更高版本。下面第一组命令均可离线运行。`plan` 只检查独立脚本的到期状态，不注册任务。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/knowledge.py demo --open
python -B -X utf8 zettaranc-research/scripts/knowledge.py plan
python -B -X utf8 zettaranc-research/scripts/knowledge.py queue
python -B -X utf8 zettaranc-research/scripts/knowledge.py trace B2 --days 90 --end 20261215 --validate-b2
python -B -X utf8 zettaranc-research/scripts/rule_review.py --end 20261215 --thresholds 10 20
~~~

确认允许本次联网后，才单独运行这一条。只希望到期时检查，可在命令末尾加 `--due`。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/knowledge.py scan --live --open
~~~

- `demo` 在 `local/knowledge/demo/` 隔离演练，不允许审核入库。`scan --input local/items.json` 离线处理自己的 JSON 数组，格式参考[虚构样例](../zettaranc-research/data/knowledge-demo.json)。用 `queue --inbox` 和 `review --inbox` 访问离线候选。线上与离线候选分开存放。
- `trace` 以截止日当时可见的资料日筛选当前有效版本，按日计算，含首尾。未核线索还要求当时已经发现。可加 `--with-local-dates` 纳入仅有来稿日期的旧纪要，结果会标明限制。加 `--json` 可读全部正文命中。回查过去真实使用的批次时，应对照当时的归档和操作日志。
- `rule_review.py` 可加 `--manifest local/manifest.json --plan local/plan.json --strict --json` 使用自备研究数据。严格核验需要截止日前已采集的快照和交易状态表。请先确认数据与计划文件存在。
- 每次扫描在对应 `runs/` 下保存 `report.html`、`report.md`、`result.json`、`snapshot.json`、`links.json`、`review.json` 和校验指纹。`links.json` 记录与主题、出处、前版、重复及反证的关联。不要直接编辑归档。

从 `review.json` 数组中复制**一个对象**到 `local/review-one.json`，不要保留外层方括号。保留 `candidate` 和 `source`，填写 `action` 为 `accept` 或 `reject`，以及原因 `reason`。采纳还需核实 `date` 和 `published` 两个八位日期字符串，填写 `author`、`title`、原创 `text` 与 `changes`。未能确认变化时填空数组。关系字段和行号见[增量手册](../zettaranc-research/references/updates.md)。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/knowledge.py review local/review-one.json
python -B -X utf8 zettaranc-research/scripts/knowledge.py review local/review-one.json --apply --expect 预览返回的指纹
python -B -X utf8 zettaranc-research/scripts/note_versions.py list
python -B -X utf8 zettaranc-research/scripts/note_versions.py disable 批次号 --reason "原文需要重新核实"
python -B -X utf8 zettaranc-research/scripts/note_versions.py restore 批次号 --reason "已经复核"
python -B -X utf8 zettaranc-research/scripts/note_versions.py correct 旧批次号 --replacement 新批次号 --reason "以更正稿为准"
~~~

最后三行是独立预览示例。替换实际批次号，确认其中一项后仅给该命令加 `--apply`。发现断开的依赖或无效替代稿时会停止。日志保存在 `local/updates/_versions/history.json`。

|现象|处理方式|
|---|---|
|有来源未完成|阅读缺项。检查网络、订阅和限流情况后重试。上游核验失败会保留上次完整基线|
|同一资料没有再次出现|未变资料不重复列入当次日志。用 queue 查尚未决定的候选|
|审核单过期|重新核对原址最新版本，重新预览。修改审核单后旧指纹失效|
|提示审核中断|先确认进程已停止，备份本地目录。保留原审核单，按原指纹重试。发现 .running 时核实是否仍有任务占用，再处理遗留锁|
|归档校验失败|暂停写入，从完整可信备份恢复。不要手改日志和校验码|
