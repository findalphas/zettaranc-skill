# 知识图谱查证手册

[图谱操作指南](../../docs/atlas.md) · [来源层级](sources.md) · [概念关联](integration.md) · [观点沿革](evolution.md) · [本地更新](updates.md)

## 选择查询方式

以下命令在技能目录运行，默认离线。使用标准输出返回 Markdown 或 JSON。全期结果适合了解词义和编排，带截止日时重新构建当时可见的证据范围。

~~~powershell
python -B -X utf8 scripts/atlas.py search 688981 --kind term --json
python -B -X utf8 scripts/atlas.py show T005 --json
python -B -X utf8 scripts/atlas.py show volume.2 --json
python -B -X utf8 scripts/atlas.py show 20260322:L16 --limit 40
python -B -X utf8 scripts/atlas.py path B2 W274
python -B -X utf8 scripts/atlas.py search B3 --end 20260416 --strict
python -B -X utf8 scripts/atlas.py audit
~~~

- 可选类型为 `concept`、`term`、`topic`、`event`、`session`、`paragraph`、`source` 和 `index`。遇到多义词先保留多个候选。指定 T 编号选择主释义，C 编号选择概念解释，V 编号选择观点主题，I 编号浏览同组内容。
- `show` 先查条目与前后段，再按明确关系展开证据。`neighbors` 包含指入和指出的直接关系。`reverse` 表示该边指向当前节点。`--limit` 限制邻接列表，`--direct` 隐藏其中的线索。展开内容中的 `weak` 仍需分别对待。
- `path` 默认在六步内查双向可达的最短路径，只保留收录、研读参照、引用等关系。`--depth` 可指定 1 至 10 步。`--loose` 会纳入提及、同词、目录和上游链接。路径解释查找过程，不能代替论证。未找到时核对范围及编号。
- 历史问题先选择 `--end`，核实当日是否存在该证据。`--strict` 排除仅有来稿日期的原稿。全期概念卡、术语、待核日期及无日期附词不会出现在限时版。历次观点的条件与反证是编辑归纳。按发布时间回看当前有效版本时，另查 `note_versions.py list` 才能核对当年的本地使用情况。
- `--include-local` 只读取已生效的增量批次。私人稿没有观点关系时，仍可按原文、稿号和日期找回。个人导出保存在 `../local/atlas/`，不要上传或复制到公共资料目录。

## 给出查证结论

1. 先报讨论对象和资料范围。解释同名项、近义词、示例代码及可能的错误指代。检索词可能出现在反证里，不能据此归因。
2. 给出实际段号、讨论日、资料日、整理者及可核实链接。`20260415:W2` 是本地摘要段，`W274` 是资料页。L 表示微博整理者的段落，原始微博只能定位到主页时明确说明。汇编索引的多次引用不可重复计票。
3. 将原文、整理者解释、项目计算口径和推论分开。查验前后段，不把单段的情境推广到所有标的。`volume.2` 的前一项是 `volume.1`，两者是分歧关系，不能自行改成正式修订。
4. 给出相反证据和未能查到的环节。若还要比较规则效果，转到[量化研究手册](study.md)，只用可验证的数据。图谱不生成买卖信号。

## 数据维护

公开图谱从 [106 张概念卡](../data/concept-cards.json)、[上游关系](../data/graph.json)、[名词](../data/aliases.json)、[主题](../data/views.json)、[日期页索引](../data/sessions.json)和[资料目录](../data/sources.json)生成。新增术语追加在末尾，保留已发布的 T 编号。概念卡的检索词不能充当严格同义词。`cited` 为明确的材料对照，`hits` 仅作检索线索。双库同列的同一方向链接只记一条。段落中的字面命中按规范化长词优先匹配，不按一字词或纯数字自动连边。需要完整检索时直接查正文。

将新材料作为证据时，先核出处、授权范围、日期、专题和失效条件。只在明确有依据时添加概念关联或观点变更。每次修改后复核节点、边、断链、日期边界以及旧段号的稳定性。
