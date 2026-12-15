# 知识更新手册

维护目标是让同一条结论能回到资料、时点、适用条件和相反证据。基础归档和增量批次分开。日常复盘无须联网。以下命令在 `zettaranc-research` 目录运行，使用 Python 3.9 或更高版本。

## V2.1 发现与复核

日常使用看[知识更新与回滚指南](../../docs/knowledge-updates.md)。先用 `python -B -X utf8 scripts/knowledge.py plan` 离线看计划，按需用 `scan --live` 检查两个上游、订阅与搜索。`scan --live --due` 只在到期时执行。`demo` 仅演示。`queue` 列出当前待核资料，`trace B2 --days 90 --validate-b2` 分列已整理观点、命中段落和未审核线索，并对照两种量能要求。比较多档量能用 `python -B -X utf8 scripts/rule_review.py --end 20261215 --thresholds 10 20`。

`knowledge.py review` 使用一条手工核实的审核单和预览指纹。此路径已调用下文的导入逻辑，无须重复导入。直接处理个人文件时，仍可单独使用以下命令。

## 从问题开始

|问题|命令|阅读重点|
|---|---|---|
|铜的退出条件何时变了|`python -B -X utf8 scripts/views.py 铜 --end 20260322 --full`|通过 copper.3、copper.4、copper.5 的关联回看。某铜、江铜和行业要分开|
|两版 B2 如何分歧|`python -B -X utf8 scripts/views.py B2 --conflicts`|volume.2 的前项为 volume.1。分别查看 W365、W362 的资料日和原页|
|4 月 15 日当时能看到哪一版 B3|`python -B -X utf8 scripts/views.py B3 --end 20260415 --strict`|4 月 15 日的 W2 到次日才纳入。将截止日改为 20260416 再比较|
|何时能把主题落到公司兑现|`python -B -X utf8 scripts/views.py AI --json`|逐项核实主题、条件和反证。AI 判断由原文与编辑归纳共同构成|
|只想读原段|`python -B -X utf8 scripts/lookup.py --at 20260322:L16`|仅核对该段与前后文。用 --context 1 补上下段|
|查同一日期的后续修订|`python -B -X utf8 scripts/update.py --versions 20260322 --end 20261214`|列可见版本，以首份可见正文为参照做逐行比较。格式差异可单独复核|

[基础观点手册](evolution.md) 是首批 13 个主题的静态版本。[结构化记录](../data/views.json) 包含 54 条判断。新增观点用 views.py 动态汇合，原版不会被重写。--conflicts 只选修正、分歧、反例和失效，原观点 ID 可单独查询。--full 输出 L/W 对应段或外部材料标题，未在本地保存的外部文章需点原页核读。

**时间约定**　L 用原来稿日期作为回顾代理，W 用同页所有资料中最晚的资料日。独立网页的讨论日不明时只列资料日。新稿的 published 必须有资料支撑，不知道就留空，不能用文件修改时间或下载日补齐。带 --end 的新稿检索排除未知资料日。--strict 进一步排除只有原文件日期的 L 稿。日级过滤仍无法证明盘中或收盘前可见，也不证明编辑提炼当时已经存在。

## 第一步　检查上游

~~~powershell
python -B -X utf8 scripts/upstream.py
python -B -X utf8 scripts/upstream.py --full --report ../local/review-01.json --snapshot ../local/snapshot-01.json
python -B -X utf8 scripts/upstream.py --baseline ../local/snapshot-01.json
~~~

第一条检查 [GitHub](https://github.com/lululu811/zettaranc-knowledge) 的 Markdown 对象和 [站点地图](https://zknowledge.site/sitemap-index.xml) 的材料、概念路径，只读取变化目录中的新增页面。第二条逐页检查正文，需要更长时间，适合正式更新前运行。第三条在确认上次结果后使用新快照。报告文件名须未被占用。检查只读取公开资料，GitHub 接口不可用时可回退到本机 Git 的只读查询。未安装 Git 且接口失败时保留错误。

- 比较 GitHub 路径与 blob ID，网站路径与正文区域文本的 SHA-256。网站只做 Unicode 和空白归一，页面样式、图片、视频及纯链接目标变化不在覆盖范围。
- 每次显示新增、修订、目录不再列出，以及相关材料号、概念与待复核模块。链接映射是检查提示。旧页消失不删除本地证据。断网、缺正文、目录截断时返回非零退出码，不生成可替代基线的快照。
- 先看差异，再查原文、作者、讨论日和发布日。把可核实的新观点整理为有出处的简短摘要。仅有标题的页面不生成直播纪要。采集不会自动改动信号规则或安装外部代码。
- 新快照只做观察记录。只有新内容的去重、归因、未采纳理由和疑点都记录完，才在下次检查时指定它作为基线。若要长期保存，连同人工核对说明纳入下一次版本提交。旧基线仍可通过 Git 标签恢复。

## 第二步　预览来稿

建议在项目根目录 local 下另建 inbox，放入待处理文件。也可直接只读预览 Downloads 中的日期文件。

~~~powershell
python -B -X utf8 scripts/update.py "../local/inbox" --author 嗨大了大叔ZGNB --source https://weibo.com/u/5756704167
python -B -X utf8 scripts/update.py ../local/inbox --author 嗨大了大叔ZGNB --source https://weibo.com/u/5756704167 --json
~~~

目录只扫描首层以八位日期起头的 TXT、MD、JSON 和 *.note.json。可以直接传单个文件。普通来稿的文件名前八位是讨论日，每个非空物理行保留行号，支持 UTF-8 和带 BOM 的 UTF-16。Markdown 输入可使用本项目的日期页锚点格式，其他 Markdown 按普通文本处理。混合来源请用 JSON 逐份填报。--published YYYYMMDD 只用于已核实且资料日相同的一批普通来稿。公开网页应使用 kind 为 web 的 JSON 编辑摘要。

下例是**虚构格式样本**，不可当作新增史料。建议只在临时副本演练。已有主题 ID 见 [基础手册](evolution.md)，新主题使用小写英文标识。

~~~json
{
  "date": "20260822",
  "published": "20260824",
  "source": "https://example.org/demo",
  "author": "演示整理者",
  "kind": "web",
  "title": "虚构的论点修订示例",
  "text": "第一段给出背景。\n\n第三行记录当次讨论的附加条件。",
  "changes": [
    {
      "topic": "copper",
      "line": 3,
      "relation": "补充",
      "claim": "演示如何追加一项条件",
      "condition": "只在相同研究周期下比较",
      "counter": "讨论对象改变时不能直接沿用",
      "prior": "copper.5"
    }
  ]
}
~~~

`published` 不明可用 null。`line` 为 text 中从 1 开始的物理行号，空行占号。`relation` 可选提出、补充、修正、分歧、反例、失效、延续。首次提出时 prior 为 null。其他关系必须关联同主题且时间不晚于本条的已有 ID。增量观点 ID 为 N 开头的版本号加点号和序号。未完成判断时 changes 留空数组，正文仍然可查询。新增记录用于研究语境，不自动改写历史行情的计算阈值。

## 第三步　去重、写入、复查

以同一组输入再次执行预览命令，并加 --apply 和 --expect 后跟预览输出的批次号。--expect 可选，能避免预览后内容改变。JSON 单独导入的示例命令如下。

~~~powershell
python -B -X utf8 scripts/update.py ../local/inbox --apply
python -B -X utf8 scripts/update.py --list
python -B -X utf8 scripts/lookup.py --source 演示整理者
python -B -X utf8 scripts/views.py 铜 --end 20260824
python -B -X utf8 ../verify.py
~~~

普通来稿写入时须保留预览命令的作者、来源和可选资料日。增量保存在 项目根目录的 `local/updates` 下。每批 index.json 保存来源、版本内容和关系，每个版本有独立的 Markdown 正文与锚点。`lookup.py --at` 可传实际的 N 版本号加 :L3 或 :W3。分析报告按截点查主题与同词，默认只显示最匹配的两个主题。新稿不会改变基础日历、来源计数或历史报告文件。

|情况|处理|
|---|---|
|空文件或无日期的普通文件|空稿跳过。目录扫描忽略无日期普通文件。无有效讨论日的单独输入拒绝|
|同日、同文、改名或换行变化|按非空段的规范化文本指纹跳过。原文中的空白、大小写差异请在提交前单独核对|
|同源同日正文改变、同日不同来源的新内容|保留独立版本，不覆盖旧段落。用 --versions 比较|
|跨日同文|预览标记待核，默认不重复写入|
|同文补发资料日或新增可核观点|以新版本保留原始证据和补充信息。不得按两个独立来源计票|
|发现未知父观点、日期错误、空锚点、损坏的批次|整批停止。先核对输入再重跑|

## 撤回与留存

写入在同盘暂存目录逐项验证，最后整体改名。内容相同的批次再次运行新增为零。若有并发导入，等已有任务结束后重新预览。异常中断时先检查项目根目录 local 下的 .import-lock 和 .stage- 开头的目录，确认没有写入任务再清理临时文件。

用 `python -B -X utf8 scripts/note_versions.py list` 查看所有批次和日志。用 `disable 批次号 --reason 原因` 预览停用，用 `restore 批次号 --reason 原因` 预览恢复。更正时先导入替代批次，再预览 `correct 原批次号 --replacement 新批次号 --reason 原因`。逐项确认后加 `--apply`。有依赖时先核实关联记录。请保留整个增量目录和版本日志，不要手工移动单批或编辑指纹。校验不能替代备份或鉴别来源真伪。

个人原始材料不随发行包分发。增量目录默认受 Git 忽略。需要公开时单独核实来源、授权与隐私，再编入基础资料。默认不启用后台任务，定时发现不会自动采纳或推送。
