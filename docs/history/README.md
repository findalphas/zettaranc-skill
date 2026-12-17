# 历史版本与升级

[升级与迁移](../upgrading.md) · [当前使用指南](../getting-started.md) · [V2 最终验收](../acceptance.md) · [维护范围](../../ROADMAP.md)

日常使用双击 `Open.cmd`。准备升级时，先读[升级与迁移](../upgrading.md)。V2.16.2 将此前沿用 V2.16.1 编号的本地维护内容合并发布。复现历史判断时，除版本号外，还要核对原报告中的方法指纹、资料批次和判断日期。历史代码无法恢复未发布的个人文件、行情缓存或已变更的上游网页。

## Python 3.14 迁移

V2.16.5 的最低版本是 Python 3.14。Windows 启动和维护入口会自动跳过旧版本。独立运行脚本前请按[命令行指南](../command-line.md)核对解释器。旧的 Windows 定时任务需要检查其可执行文件路径。

历史实验中部分锁定脚本仍保留当年的兼容说明。当前环境要求以根目录的 `pyproject.toml` 为准，解释器选择见[运行说明](../command-line.md)。复算旧战法实验时，先按[量价边界对照](../../zettaranc-research/scripts/fixtures/boundary-replay.json)核对 V2.16.5 与 V2.16.4，再按[收官版对照](../../zettaranc-research/scripts/fixtures/final-replay.json)核对 V2.16.4 与 V2.16.3。确认行情身份没有冲突后，再按[维护修复对照](../../zettaranc-research/scripts/fixtures/maintenance-replay.json)核对 V2.16.3 和 V2.16.2 的完整脚本集合。再按[发布前源码对照](../../zettaranc-research/scripts/fixtures/release-replay.json)核对 V2.16.1 维护副本和 V2.16.2 的完整源码摘要。更早的冻结记录还需用[运行环境迁移对照](../../zettaranc-research/scripts/fixtures/runtime-replay.json)核验整套源码，必要时再核对更早的研究锁与原始路径。只有原锁和输入完整匹配后才允许复算。其他实验各自核验。

从 V2.16.5 起，已识别的旧研究锁调用封存的[量价](../../zettaranc-research/scripts/frozen/engine.py)、[成交](../../zettaranc-research/scripts/frozen/execution.py)和[扫描程序](../../zettaranc-research/scripts/frozen/scan.py)。[旧协议校验](../../zettaranc-research/scripts/archive_rules.py)将可接受的摘要限定在已登记的原件。2027 年的[预登记程序](../../tools/registered/forward_study.py)沿用原信号。不要更新旧锁或用新结果覆盖旧实验。新日报需要按当前方法另行冻结的研究。

**在途计划能否继续登记？** 只有方法指纹仍匹配、尚未停止的计划可以继续登记。V2.16.5 更新综合规则和前瞻登记方法。已识别的 V2.16.4 及更早计划仅能手动结算已有窗口，新观察须另建计划。具体范围见[连续前瞻观察](../prospective-study.md)。

## 到哪里查旧版

|要查的内容|入口|
|---|---|
|当前维护版的程序、清单和验收说明|[v2.16.5 发布快照](https://github.com/findalphas/zettaranc-skill/tree/v2.16.5) · [本版验收](../acceptance.md)|
|收官前的研究判断与模拟复核|[v2.16.3 发布快照](https://github.com/findalphas/zettaranc-skill/tree/v2.16.3)|
|目录整理和 Python 3.14 升级后的原始版本|[v2.16.2 发布快照](https://github.com/findalphas/zettaranc-skill/tree/v2.16.2)|
|V2 常规功能收官时的程序、清单和验收原件|[v2.16.1 发布快照](https://github.com/findalphas/zettaranc-skill/tree/v2.16.1)|
|合并前的验收记录、旧版路线与 V1 说明|[V2.16.0 验收](https://github.com/findalphas/zettaranc-skill/blob/v2.16.1/docs/acceptance-216.md) · [V2.15 验收](https://github.com/findalphas/zettaranc-skill/blob/v2.16.1/docs/acceptance-215.md) · [历版路线](https://github.com/findalphas/zettaranc-skill/blob/v2.16.1/ROADMAP.md) · [早期说明](https://github.com/findalphas/zettaranc-skill/tree/v2.16.1/docs/history)|
|当时的界面与初版知识图|[发布时的图片](https://github.com/findalphas/zettaranc-skill/tree/v2.16.1/docs/assets) · [当前预览](../previews.md)|
|查找其他已经公开的版本|[版本标签](https://github.com/findalphas/zettaranc-skill/tags)，选择报告上对应的版本。早期私人资料不随公开项目分发。|

## 如何保留旧结论

- **升级前**，用 [BackupLocal.cmd](../local-backup.md) 备份整个本机资料目录。另行保管[独立原始资料库](../source-archive.md)、旧程序、输入文件与已签发的 JSON。
- **升级后**，先重开原件，再按[报告校验指南](../reliability.md)核对复算差异。目录或环境指纹变化不等同于原始判断发生变化。
- **连续观察**，请核对原计划、观察记录与行情批次。`BackupLocal.cmd` 备份 `local/`，自动授权另存于 `private/`。换机后需重新确认可用计划的授权。
- **历史实证**，原实验与补充证据共同构成当前对照。删掉其中一份就会丢失核验依据。例如[连续账户](../simulation-account.md)和[美股拆股单位](../us-share-units.md)的指南与当前程序都已按用途命名。

## 常用入口对照

|以前按版本查找|现在按任务查找|
|---|---|
|多版验收与演练|[当前验收](../acceptance.md) · [五个练习](../practice.md)|
|历次系统评议和对照|[八个研究问题](../research-review.md) · [收益口径](../return-methods.md)|
|统一存放的教学和验证文件|[教学数据导航](../../examples/README.md) · [旧计划回归样本](../../zettaranc-research/scripts/fixtures/legacy-prospect.json)|
|历史发布截图|[当前工作台与图谱](../previews.md)|

## 脚本和资料现在放在哪里

使用工作台时，仍从项目根目录打开 `Open.cmd`。旧的自定义命令和外部快捷方式如果直接写了脚本名，需要改成下面的入口。没有在原位置保留第二套程序。日常操作可参考[命令行示例](../command-line.md)。

|原命令中的文件|当前入口|用途|
|---|---|---|
|`global215.py`|[company_research.py](../../zettaranc-research/scripts/company_research.py)|公司资料、估值与报告|
|`memory215.py`|[memory_research.py](../../zettaranc-research/scripts/memory_research.py)|存储及基金研究|
|`records216.py`|[research_records.py](../../zettaranc-research/scripts/research_records.py)|快照、差异和历史复判|
|`sim215.py`|[simulation_account.py](../../zettaranc-research/scripts/simulation_account.py)|连续模拟账户|
|`universe215.py`|[historical_universe.py](../../zettaranc-research/scripts/historical_universe.py)|全球历史池|
|`factor_view216.py`|[selection_report.py](../../zettaranc-research/scripts/selection_report.py)|核对四地实验与风险对照|
|`tools/check_company215.py`|[tools/check_company.py](../../tools/check_company.py)|独立复算公司研究|
|`tools/factor_batch216.py`|[tools/selection_batch.py](../../tools/selection_batch.py)|按市场重算选股与时机|
|`tools/universe215_audit.py`|[tools/universe_audit.py](../../tools/universe_audit.py)|复核历史名单与结果|
|`tools/recheck215.py`|[tools/delisting_checks.py](../../tools/delisting_checks.py)|补充退市前资料|
|`tools/exchange216.py`|[tools/exchange_checks.py](../../tools/exchange_checks.py)|核对交易所证据|
|`tools/us_units216.py`|[tools/us_share_units.py](../../tools/us_share_units.py)|复核拆股和每股单位|

**版本号相邻的资料可能承担不同任务。** 以下文件都在 `zettaranc-research/data/` 中。它们各有原始来源和内容校验，文件内部引用的旧名称用于核对当时的实验。

|问题|需要一起看的资料|
|---|---|
|如何比较选股和入场时机|[原始实验](../../zettaranc-research/data/selection-timing.json)、[持现与风险对照](../../zettaranc-research/data/selection-controls.json)、[逐笔事件压缩包](../../zettaranc-research/data/selection-events.json.gz)|
|退市样本、交易限制怎样处理|[历史池](../../zettaranc-research/data/historical-universe.json)、[退市补充](../../zettaranc-research/data/delisting-checks.json)、[交易所复核](../../zettaranc-research/data/exchange-checks.json)、[台湾逐日交易状态](../../zettaranc-research/data/tw-trading-status.csv)|
|公司披露与存储周期如何对应|[存储产业和基金](../../zettaranc-research/data/memory-industry.json)、[周期与月度配对](../../zettaranc-research/data/memory-cycles.json)、[产业专题](../../zettaranc-research/data/sectors.json)|

**不要批量改名本机目录。** 工作台的接口名、已签发的规则编号、参数值（如 `--mode global215`）、`local/` 下的缓存及 `private/` 下的授权均保留原标识。旧计划、旧报告和新结果采用各自的校验条件。程序按[已审核的路径和摘要](../../zettaranc-research/scripts/source-layout.json)识别这次迁移，不能只靠文件名或版本号认定两个算法等价。

[战法重放对照](../../zettaranc-research/scripts/fixtures/study-replay.json)仅适用于已验证的战法实验。旧锁中的代码集合、行情、计划和输入摘要均须符合原件。公司研究和连续观察使用各自的规则指纹。旧日报可能提示复盘程序发生变化，核对原始信号请看报告的日线复算结果。

**从整理前的目录升级**，先保留旧项目和本机备份，再按[升级指南](../upgrading.md)完整解压到空目录，恢复个人资料，最后运行[离线验收](../acceptance.md)。避免将旧脚本留在新脚本旁边，以免影响整套源码的校验。
