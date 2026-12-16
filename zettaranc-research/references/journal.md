# 决策日志与复盘研究规程

[工作台操作指南](../../docs/journal.md) · [只读演示](../data/journal-demo.json) · [命令行入口](../scripts/journal.py) · [监测规程](monitor.md) · [备份与恢复](../../docs/local-backup.md)

每个编号对应一个原判断。先写出可观察、可否决的假设和当时反证，复盘时再对照原计划与实际执行。原判断和历次证据一经登记只读。更正、跟踪和结果变化都追加复盘并说明理由。若假设本身改变，请另立编号。

## 按登记时间还原失败案例

从完整项目根目录运行以下命令。带 `--demo` 的查询只读内置演示。模拟证券、收益和试验阈值只用于说明记录方法。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/journal.py list --demo
python -B -X utf8 zettaranc-research/scripts/journal.py show --demo --id FAIL-01 --at 2026-06-05T18:02:00+08:00 --format md
python -B -X utf8 zettaranc-research/scripts/journal.py show --demo --id FAIL-01 --at 2026-06-12T18:05:00+08:00 --format md
python -B -X utf8 zettaranc-research/scripts/journal.py show --demo --id FAIL-01 --at 2026-06-12T20:03:00+08:00 --format md
~~~

|北京时间截点|当时可见内容|核对重点|
|---|---|---|
|6 月 5 日 18:02|原判断与三项证据|平台下沿为 98。核查收盘笔记、纪要和 WATCH 监测摘要，留意行业收窄的反证|
|6 月 12 日 18:05|新增一次失败复盘|分别定位判断偏差、晚一个交易日退出和行业基准回落|
|6 月 12 日 20:03|新增一项实验提案|检查提案指向第二条记录，观察期和否决标准明确，原判断保持不变|

`list` 的 `items` 按最近可见登记时间倒序排列。`summary` 对每个编号只取最近可见复盘的状态和主要影响，提案数另计。完整演示含四个编号、一个提案。另三例为待复盘 `OPEN-02`、符合预期 `HIT-03`、未触发 `WAIT-04`。样例与个人选择的观察记录都不能用来推算策略胜率。

## 个人输入

命令行 `preview` 与 `save` 读取同一个 UTF-8 JSON 对象，仅接受以下四个顶层字段。不得复制已经带有登记时刻、指纹和派生字段的演示记录作为写入请求。

|字段|填写方式|
|---|---|
|`id`|1 至 40 位大写英文字母、数字或短横线，首位须为字母。避开设备保留名，使用无个人信息的编号|
|`kind`|首次为 `decision`，以后仅接受 `review` 或 `proposal`|
|`expected`|首次为空字符串。追加时取同一编号最新 `show` 的 `head`，或上次成功保存返回的 `head`。使用全部 64 位小写十六进制字符|
|`payload`|该类记录的输入字段。下列说明以外的字段会被拒绝，勿填写系统生成的 `project_version`|

### 事前判断 decision

以下示例可用于预览。日期为演练日期，实际填写应据实记录。标题 `title` 最多 80 字，规则与版本 `rule` 最多 120 字，均为非空单行。其他叙述字段每项 1 至 1000 字，允许换行，去除首尾空白和控制字符。证券代码 `symbol` 必须使用规范格式，例如 `000001.SZ`、`0700.HK`、`ABC.US`、`000660.KS`。

~~~json
{
  "id": "CASE-01",
  "kind": "decision",
  "expected": "",
  "payload": {
    "decided": "2026-06-05T18:00:00+08:00",
    "title": "模拟回踩能否守住平台",
    "symbol": "900091.SH",
    "rule": "模拟 B1 回踩假设 1.0",
    "judgment": "预计未来五个交易日收盘守住 98。",
    "assumption": "平台附近仍有承接。",
    "observe": "记录回踩量能及能否收回 100。",
    "counter": "同组标的已先行走弱。",
    "environment": "模拟行业横盘，领涨标的减少。",
    "invalidation": "任一日收盘低于 98。",
    "plan": "模拟确认后观察，失效后在下一可用时点退出并计费。",
    "evidence": [
      {
        "kind": "manual",
        "title": "收盘观察",
        "source": "模拟观察表",
        "known": "2026-06-05T17:00:00+08:00",
        "text": "收于平台上方，成交量下降。"
      },
      {"kind": "note", "note": "20250706", "anchor": "L92"}
    ]
  }
}
~~~

### 追加复盘 review

`payload` 采用下表字段。先说明原判断是否满足，再核实是否按计划执行。即使结果盈利，判断也可能失败。没有可比收益时仍可定性复盘。

|字段|内容|
|---|---|
|`reviewed`、`evidence`|复盘时刻与截至该时刻的证据数组。复盘使用自己的新证据，保留原判断证据|
|`status`|符合预期 `hit`、判断失败 `failed`、部分符合 `mixed` 或未触发 `untriggered`。没有复盘时系统显示 `open`|
|`primary`|填写者判断的主要影响，选 `judgment`、`execution`、`environment`、`mixed` 或证据不足 `uncertain`|
|`execution`、`deviation`、`outcome`|实际怎么做、与原计划差在哪里、最终观察到什么。若未触发，注明哪些条件未满足|
|`judgment_effect`、`execution_effect`、`environment_effect`|分别解释假设偏差、执行差异和共同环境的影响。无法分辨时写明缺口|
|`returns`|可省略或写 `null`。填写时须同时提供同期、同币种、同成本口径的 `planned`、`actual`、`benchmark` 三个百分数，范围为 −100 至 1,000,000。填 5 表示 5%|

`FAIL-01` 中 `returns` 为 `{"planned":-5,"actual":-7.5,"benchmark":-1.2}`。程序按下式生成 `attribution`。按计划表现需要明确可复核的时间、价格和费用假设。各项是算术差额，无法单独证明因果。

|贡献|计算|模拟结果|
|---|---|---|
|判断|按计划减同期基准|−3.8 个百分点|
|执行|实际减按计划|−2.5 个百分点|
|环境|同期基准|−1.2 个百分点|
|合计|判断加执行加环境|实际收益 −7.5%|

### 实验提案 proposal

至少登记一次复盘后，填写 `proposed` 提案时刻、`change` 修订建议、`rationale` 对应反证、`test` 实验设计、`reject` 否决条件。系统用 `review_seq` 和 `review_hash` 指向最近一次复盘，固定 `scope` 为 `experiment`。提案只登记设计，不自动运行实验、改变规则、回写判断或下单。后续可在[策略持续监测](monitor.md)另设计划，对照原版与试验版。

## 证据封存

判断与每次复盘分别提供 1 至 8 项 `evidence`，不能重复同一冻结项。程序在预览和保存时分别处理原始输入，冻结后仅按原件回看。证据合计不得超过 96 KiB。

|类型|输入|封存与时间约束|
|---|---|---|
|`manual`|标题 `title` 最多 120 字，来源 `source` 最多 512 字，均为单行。另填可用时刻 `known`、正文 `text` 最多 4000 字|保存原文，统一 Windows 换行。来源由填写者提供，程序不打开来源网址或文件|
|`note`|八位日期键 `note`、正文段号 `anchor`，如 `L153` 或 `W3`|按内置索引提取唯一正文段落。讨论日与索引 `cut` 取较晚者，次日北京零时才纳入。日期待核排除。微博单篇发布时间未经核实，公开摘要仅代表整理内容|
|`report`|将导出的原始 JSON 全文作为 `report_text` 字符串，最多 6 MiB，使用 JSON 序列化处理引号与换行|按原模块复算并比较完整结果。冻结摘要、软件版本、资料日期、可见截止、采集及批次信息和指纹，另行保存原报告供深入核对|

- 支持当前版的[多策略比较](compare.md)、策略监测、组合归因、宏观、市场结构、事件、供需、财务估值报告。另支持 V2.10.0 的监测报告，按相同算法重建原版指纹和正文后核对。模拟与个人报告分开，个人复算需要对应本机数据批次。多策略比较的冻结证据另存交易市场，用交易所当地日核对资料日。
- 报告的 `known` 取可用截止、入库时刻、入库截止和已注明的最晚采集时刻中的最晚者。若有数据晚于判断时刻，请改用当时可见批次及严格采集重新出具。缺少采集时刻时仍需核实来源。报告正文超过 4000 字的摘要会注明截短，监测摘要最多列出四个预警组。
- 每项证据的 `sha256` 覆盖自身其余字段。回看不重新抓取资料，不跟随网页修改而改写旧证据。日志只内嵌报告摘要，不能据此还原整批原始数据。

## 截点和登记顺序

1. 使用含时区的 ISO 时间，如 `2026-06-12T18:05:00+08:00`。证据可用时间不得晚于对应的 `decided` 或 `reviewed`。三类事项时间均不得晚于本机实际登记时刻 `recorded`，追加时还不得早于上一条实际登记时刻。后补复盘应写本次复盘时间，把早先发生的事件写在正文里。
2. 个人原判断按证券所属交易所当地日期比较判断与登记时刻。同日标为 `live`，跨日补录为 `replay`，演示为 `demo`。同日登记并不能证明当时尚未知晓结果。
3. `--at` 包含等于截止时刻的登记，按 `recorded` 筛选，不能用填写时刻让迟录信息提前出现。个人查询的未来截止收窄到当前时刻。不传截止时 `show` 使用最后一次可见登记的时间，报告 `day` 为该截点的北京时间日期。原判断尚未登记时，列表不显示，单条查询会说明原因。

## 预览、确认与复核

以下均从完整项目根目录运行。草稿和报告请保存在本机受保护的位置。示例假定已经在项目的 `private/` 下准备好个人草稿 `case-01.json`，输出文件须尚不存在。先查编号和预览，核实 `payload`、证据、时刻及 `warnings`。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/journal.py list
python -B -X utf8 zettaranc-research/scripts/journal.py preview private/case-01.json
~~~

仅当确实要追加到个人日志时，将下方占位文字替换为该次预览返回的完整 `token`，再单独运行。保存会重做预览。草稿、证据、登记模式或上一条指纹变动后须重新核对。预览指纹用于确认本次内容，不能用来填写下一条的 `expected`。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/journal.py save private/case-01.json --token "替换为刚核对的预览指纹" --confirm
~~~

保存成功返回 `id`、`seq` 和 `head`。按同样步骤为每次复盘和提案准备新的独立草稿，更新 `kind`、`payload` 和 `expected`。出现冲突或保存中断时先用 `show` 查看最新记录，避免重复追加。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/journal.py show --id CASE-01
python -B -X utf8 zettaranc-research/scripts/journal.py show --id CASE-01 --format md --out private/case-01-read.md
python -B -X utf8 zettaranc-research/scripts/journal.py show --id CASE-01 --out private/case-01-original.json
python -B -X utf8 zettaranc-research/scripts/journal.py verify private/case-01-original.json
~~~

`verify` 读取原始 `journal-1` JSON，按其中的模式、编号和截点从原日志重建报告，核对完整内容和 Markdown。成功返回 `verified` 为 `true`。后续追加不改变旧截点。保留导出时的相同程序版本、日志原件与备份。命令行输入文件上限为 16 MiB，工作台复核日志 JSON 上限为 6 MiB。

## 本机保存与恢复

- 每个编号保存在 `local/journal/编号.json`。最多 100 条记录，单次 `payload` 上限 256 KiB，单个完整日志上限 2 MiB。每条保存序号、严格递增的登记时刻、上一条指纹及自身 SHA-256。文件另存总数和末条指纹。写入时加进程锁、复查前一版本并整体原子替换文件。
- 日志目录仅放程序生成的原件。不得手改、重排、删尾、移动锁文件或用链接替换。程序先核验全链，再按截点显示。列表中校验失败的编号见 `errors`，不计入统计。若目录本身异常，先保留现场并检查备份。
- 停止写入后按[备份与恢复指南](../../docs/local-backup.md)使用 `BackupLocal.cmd` 备份 `local/`。恢复到隔离副本后重新核对列表、报告和末条指纹。草稿、单独导出的报告及其他 `private/` 文件请自行另存。不要把日志、备份和原始报告提交到公共仓库。
- 本地文件与默认备份均未加密。指纹能帮助检查意外变动，不能证明填写者身份、外部时钟可靠性或防止有写权限者重造整条记录。必要时在独立受控位置保存经确认的旧报告和指纹。
