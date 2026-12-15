# V1.2 人工验收记录

> 历史档案，记录 V1.0 至 V1.2 的设计和验收。现行安装及验收步骤见[入门指南](../getting-started.md)，开发状态见[当前路线](../../ROADMAP.md)。

**验收对象为完整项目。** 解压 ZIP 后进入含有 VERSION 和 verify.py 的 zettaranc-skill 目录，使用 Python 3.9 或更新版本。验收脚本不联网、不下单、不创建定时任务。只安装子目录时可运行其中的分析和测试脚本，项目级完整性验证需要外层目录。

## 一条命令检查

~~~powershell
python -B -X utf8 verify.py
~~~

最后应出现 `PASS  zettaranc-skill v1.2.0`。程序先逐项核对 [发行文件指纹](../../SHA256SUMS)，再核对版本、技能入口、纪要与目录、引用锚点、40 组回归测试和两次真实命令行输出。指纹不含清单自身、Git 历史、临时缓存和个人目录。发现差异先对照干净副本，保留自己的修订。不要为了通过验收而重建清单。离线校验不验证外部网站当前是否可访问。

## 行情验收

- 查看[实测表](../../zettaranc-research/references/market-audit.md)，再运行 `python -B -X utf8 zettaranc-research/scripts/test_market.py` 检查 14 组行情行为。所有联网请求在测试中禁用。
- 可选联网按[行情手册](../../zettaranc-research/references/market.md)取一组数据，在另一个新目录用 --snapshot 重放，比较 CSV。核对最新交易日、币种、复权口径、修订与缺项。快照采集前的 --strict 复盘须拒绝。
- 确认个人快照、持仓报告和本地备份不进入 Git。安装新版本保留旧缓存和版本信息。

## V1.1 回归

1. 在项目根目录运行 `python -B -X utf8 zettaranc-research/scripts/views.py B3 --end 20260415 --strict`，再将日期改成 20260416。后一次才有 sequence.4。该记录与前项形成分歧，不能写作已确认改口。
2. 打开 [本轮核查](../../zettaranc-research/references/audit-1.1.md) 和 [更新手册](../../zettaranc-research/references/updates.md)。同一批材料二次导入新增应为零。日期未核实的材料在无期限查询中可见，在限时复盘中须排除。
3. 运行 `python -B -X utf8 zettaranc-research/scripts/test_updates.py`。测试只向临时副本写入模拟稿，用同一套查询和报告脚本检查版本、父观点、时点、引用、失败恢复与撤回。验收时不要把演示材料放进真实库。

旧版将增量内容放在 data/updates。V2.0.2 起改为项目根目录的 local/updates。运行 update.py --list 查看本地批次。日常验收不访问上游。

## 人工检查六项能力

先打开 [8 月 31 日报告](../../zettaranc-research/references/replay-0831.md)，写下会推翻结论的条件，再看 [9 月 2 日报告](../../zettaranc-research/references/replay-0902.md)。[复盘说明](../../zettaranc-research/references/replay.md) 包含数据来源、复权口径及复跑命令。

|检查项|在示例中应看到什么|判错例|
|---|---|---|
|市场|沪深 300 可见，行业、市场宽度和 0AMV 缺失，不能确认扩散|用一只股票替代整个市场，或把缺值当成零|
|阶段|并列四种量价解释，8 月 31 日有洗盘候选|把形态推断写成某机构的已知交易|
|买点|第一次 B1 失败仍保留，8 月 26 日新 B1、27 日 B2、31 日 B3，9 月 2 日才记录 B3 失效|把 9 月 2 日的结果回填进 8 月 31 日|
|持仓|成本 64.84、100 股、假设收盘线 62.50。按线价差风险 234，9 月 2 日若仍持有则价差浮亏 304|把触发价直接当作成交价|
|相似案例|前一份报告有五个近邻，零个同级 B3，后续区间在截点内结束|以这五个样本估算 B3 成功率|
|证据|有概念依据、纪要段号和反证，工业富联原词未命中|把一般性纪要归为该股专门意见|

## 再做两项独立核对

~~~powershell
python -B -X utf8 zettaranc-research/scripts/analyze.py --version
python -B -X utf8 zettaranc-research/scripts/note_history.py 铜 --end 20260315
python -B -X utf8 zettaranc-research/scripts/note_history.py 铜 --end 20260322
~~~

版本应与当前项目的 VERSION 一致。前一条铜检索不能出现 3 月 22 日，后一条能看到 `20260322:L16`。L 以文件日期记，不能据此保证当时已经发布。W 使用相关来源中最晚的资料日。当前方法复算历史与严格还原当时观点须分开。
