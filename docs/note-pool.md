# 历史观察池 · 还原一次判断的前后变化

[项目首页](../README.md) · [决策与战法](../zettaranc-research/references/thesis.md) · [纪要日期页](../zettaranc-research/references/calendar.md) · [历史成分回放](cohorts.md)

2026 年 3 月 22 日的[第 17 段](../zettaranc-research/data/notes/20260322.md#L17)同时提到五个对象。它把兰兰、晶科和太力列在上周留下来的对象中，回顾老许止盈离开，提及厚朴后却没有清楚交代结果。研究台将这五项分别标注为三条「保留转述」、一条「退出转述」和一条「未知」。**同段出现不代表同一去向。** 真实份额、交易时间和盈亏仍然未知。

## 在工作台核对

1. 双击 `Open.cmd`，保持「模拟研究」，点侧栏「研究一只股票」，再选择「投资体系与战法」页签。在「关键词」输入「老许」，将「截至资料日」设为 2026 年 3 月 21 日，点「检索」。此时没有可见的对应材料。
2. 将日期改到 3 月 22 日，再点「检索」。展开「历史观察池」里的对象，查看原段、观点、反证与限制。点击段号核对上下文。
3. 再将日期改到 8 月 20 日，点「检索」。此时已经有 28 个后续资料日没有再次提到「老许」这个字样。这个统计只反映当前材料的覆盖，不能据此替其他没有明确退出记录的对象补记止损。
4. 清空检索词或选择「完整体系」，查看截至该日的所有已核对象。也可试「明确关注」「淘汰」「暂缓」「重提」「退出转述」「未再提及」「未知」等。命中的是整条历史，折叠标题显示最后一条已核观点，展开后才能看到此前的不同判断。

## 三条容易误读的时间线

|对象|较早的证据|后来的证据|怎样区分|
|---|---|---|---|
|阿里|[2 月 16 日](../zettaranc-research/data/notes/20250216.md#L153)谈位置和等待回调|[3 月 2 日](../zettaranc-research/data/notes/20250302.md#L24)同段回顾此前淘汰，又因云业务重提|两项记录都只能从 3 月 2 日材料看见。淘汰原日没有得到确认，重提也不能登记为买回。|
|恒恒|[3 月 23 日](../zettaranc-research/data/notes/20250323.md#L6)提到暂时不看|[8 月 17 日](../zettaranc-research/data/notes/20250817.md#L45)再次作为量价案例|暂缓有明确依据，举例只说明再次讨论，不能据此确认恢复配置。|
|曼城|[12 月 7 日](../zettaranc-research/data/notes/20251207.md#L11)提出视后续市场情况再调整|[12 月 14 日](../zettaranc-research/data/notes/20251214.md#L4)回顾条件未变，维持阵容|先后讨论反映条件变化。还需把整体阵容和单项动态仓分开。|

## 资料日、字面提及与真实持仓

- 本版从 146 个日期页里剔除 1 个日期待核页。按 2026 年 8 月 20 日截点，普通模式有 145 个可定日页，50 个核对对象、73 条对象观点。一个对象可以是昵称、行业、基金、主题或组合角色。不要把这 50 项当作 50 只股票。
- 严格模式需明确给出截至日，并排除只有文件日期的微博整理稿。同一截点保留 85 个可定日页，其中有 4 个对象已逐项核对。比如 [8 月 19 日的摘要](../zettaranc-research/data/notes/20260819.md#W2)到 8 月 20 日才纳入。资料日只能约束当时的材料范围，不能证明盘中可得。阅读原段时也要注意页面后续编写的附录。
- 标签和反证是项目事后整理的解释。观察池按资料日、纪要日和段号排列。同一对象有多条记录时保留每一条，不会根据后来涨跌改写。按同一字样检查可定日 L/W 正文，统一大小写、全半角与空白，不合并昵称和代码，不读取本机个人笔记。
- 「最后字面提及」可能比最后已核记录晚，可能来自问题、引用、同名词或更长词语。若查询没有已核对象却命中正文，至多补一条字面示例，状态为未知。没命中时保持空白。没有文字证据无法确认讲者是否继续观察。
- 这个观察池和九组实验的历史成分池分开。只有另行确认证券身份、当时公告、实际交易日、入池或移除依据、价格和交易状态后，才适合另建回放名单。不能将事后标签、昵称或沉默直接变成交易信号。

## 命令行

从项目根目录运行，附加 `--json` 可以导出结构化记录。Markdown 输出中的段落链接以 `zettaranc-research` 为相对路径起点。

```powershell
python -B -X utf8 zettaranc-research/scripts/note_pool.py 阿里 --as-of 2025-03-02
python -B -X utf8 zettaranc-research/scripts/note_pool.py 20260322:L17 --as-of 20260322
python -B -X utf8 zettaranc-research/scripts/note_pool.py 未再提及 --as-of 20260820
python -B -X utf8 zettaranc-research/scripts/note_pool.py --as-of 20260820 --strict --json
```

## 已核对象索引

以下是 2026 年 8 月 20 日普通模式的截面。列出最后一条已核记录，完整时间线见工作台。后续资料日数从最近一次字面命中之后起算，同一资料日只计一次。零表示没有更晚可比较的资料日。

|对象|最近核对标签|资料日|原段|未再提及的后续资料日数|
|---|---|---|---|---|
|机器人|行业讨论|20260820|[20260819:W2](../zettaranc-research/data/notes/20260819.md#W2)|0|
|商业航天|行业讨论|20260820|[20260819:W2](../zettaranc-research/data/notes/20260819.md#W2)|0|
|可控核聚变|行业讨论|20260820|[20260819:W2](../zettaranc-research/data/notes/20260819.md#W2)|0|
|光模块|估值分歧|20260806|[20260805:W1](../zettaranc-research/data/notes/20260805.md#W1)|3|
|老许|退出转述|20260322|[20260322:L17](../zettaranc-research/data/notes/20260322.md#L17)|28|
|晶科|保留转述|20260322|[20260322:L17](../zettaranc-research/data/notes/20260322.md#L17)|28|
|太力|保留转述|20260322|[20260322:L17](../zettaranc-research/data/notes/20260322.md#L17)|28|
|厚朴|未知|20260322|[20260322:L17](../zettaranc-research/data/notes/20260322.md#L17)|28|
|兰兰|保留转述|20260322|[20260322:L17](../zettaranc-research/data/notes/20260322.md#L17)|28|
|白酒|组合讨论|20260315|[20260315:L12](../zettaranc-research/data/notes/20260315.md#L12)|28|
|特高压|组合讨论|20260315|[20260315:L12](../zettaranc-research/data/notes/20260315.md#L12)|28|
|煤炭|组合讨论|20260315|[20260315:L12](../zettaranc-research/data/notes/20260315.md#L12)|28|
|某铜|条件讨论|20260315|[20260315:L4](../zettaranc-research/data/notes/20260315.md#L4)|30|
|有色|条件讨论|20260315|[20260315:L4](../zettaranc-research/data/notes/20260315.md#L4)|28|
|曼城|暂缓|20260315|[20260315:L12](../zettaranc-research/data/notes/20260315.md#L12)|28|
|煤炭ETF|回收意向|20260308|[20260308:L9](../zettaranc-research/data/notes/20260308.md#L9)|32|
|存储|行业讨论|20260308|[20260308:L12](../zettaranc-research/data/notes/20260308.md#L12)|32|
|半导体|行业讨论|20260308|[20260308:L12](../zettaranc-research/data/notes/20260308.md#L12)|31|
|三星|竞争讨论|20260308|[20260308:L13](../zettaranc-research/data/notes/20260308.md#L13)|32|
|OpenClaw|明确关注|20260308|[20260308:L14](../zettaranc-research/data/notes/20260308.md#L14)|32|
|阿免|阶段讨论|20260223|[20260223:L14](../zettaranc-research/data/notes/20260223.md#L14)|35|
|英伟达|行业讨论|20260208|[20260208:L51](../zettaranc-research/data/notes/20260208.md#L51)|35|
|江铜|条件讨论|20260208|[20260208:L64](../zettaranc-research/data/notes/20260208.md#L64)|40|
|队长|估值分歧|20260125|[20260125:L13](../zettaranc-research/data/notes/20260125.md#L13)|28|
|德德|估值分歧|20260125|[20260125:L13](../zettaranc-research/data/notes/20260125.md#L13)|42|
|巴巴|估值分歧|20260125|[20260125:L13](../zettaranc-research/data/notes/20260125.md#L13)|28|
|宁子|估值分歧|20260125|[20260125:L13](../zettaranc-research/data/notes/20260125.md#L13)|28|
|马老板|调入转述|20251207|[20251207:L11](../zettaranc-research/data/notes/20251207.md#L11)|49|
|铝|回收意向|20251116|[20251116:L5](../zettaranc-research/data/notes/20251116.md#L5)|28|
|瑞达|回收意向|20251116|[20251116:L5](../zettaranc-research/data/notes/20251116.md#L5)|52|
|恒恒|阶段讨论|20250817|[20250817:L45](../zettaranc-research/data/notes/20250817.md#L45)|64|
|娜娜|失败案例|20250810|[20250810:L78](../zettaranc-research/data/notes/20250810.md#L78)|43|
|迪迪|减量转述|20250622|[20250622:L11](../zettaranc-research/data/notes/20250622.md#L11)|28|
|米儿|减量转述|20250622|[20250622:L11](../zettaranc-research/data/notes/20250622.md#L11)|28|
|新消费|增量转述|20250622|[20250622:L11](../zettaranc-research/data/notes/20250622.md#L11)|32|
|券商|增量转述|20250622|[20250622:L11](../zettaranc-research/data/notes/20250622.md#L11)|27|
|创新药|增量转述|20250622|[20250622:L11](../zettaranc-research/data/notes/20250622.md#L11)|35|
|保险|明确关注|20250622|[20250622:L4](../zettaranc-research/data/notes/20250622.md#L4)|35|
|阿里|重提|20250302|[20250302:L24](../zettaranc-research/data/notes/20250302.md#L24)|32|
|新前锋|角色变化|20250216|[20250216:L83](../zettaranc-research/data/notes/20250216.md#L83)|28|
|发仔|组合讨论|20250216|[20250216:L84](../zettaranc-research/data/notes/20250216.md#L84)|42|
|红利低波|组合讨论|20250127|[20250127:L90](../zettaranc-research/data/notes/20250127.md#L90)|51|
|小兆|未知|20250127|[20250127:L59](../zettaranc-research/data/notes/20250127.md#L59)|54|
|zgsh|明确排除|20250127|[20250127:L90](../zettaranc-research/data/notes/20250127.md#L90)|86|
|cjdl|明确排除|20250127|[20250127:L90](../zettaranc-research/data/notes/20250127.md#L90)|93|
|苹果|条件讨论|20250124|[20250124:L285](../zettaranc-research/data/notes/20250124.md#L285)|47|
|芯子|明确关注|20250124|[20250124:L255](../zettaranc-research/data/notes/20250124.md#L255)|63|
|海子|未配置转述|20250124|[20250124:L194](../zettaranc-research/data/notes/20250124.md#L194)|63|
|顺子|失败案例|20250105|[20250105:L153](../zettaranc-research/data/notes/20250105.md#L153)|90|
|PCB|技术风险|20250105|[20250105:L209](../zettaranc-research/data/notes/20250105.md#L209)|61|
