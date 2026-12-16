# 第一次使用 Z 哥研究助手

[项目首页](../README.md) · [直接复制中文指令](daily-use.md) · [报告目录](../examples/reports/README.md) · [知识图谱](knowledge-map.md)

**只想打开工作台？** Windows 先完整解压，双击 `Open.cmd`。不安装技能，不需要账户。首次缺少 Python 时请看[便携启动说明](portable.md)。[照着完成五个练习](acceptance-215.md)。

先选适合你的入口。想用鼠标完成一次复盘，可直接看[工作台操作指南](workbench.md)。

|你想做什么|第一步|
|---|---|
|用自己的股票做公司研究|在[全球数据与公司研究](global-215.md)选择个人研究并获取证券与当地对照。|
|先看一只股票的完整报告|双击 Open.cmd，进入「一键研究」，分别查看配置、形态、环境、风险和 15 项证据。[按步骤操作](one-click.md)|
|了解研究方法和项目局限|读[投资体系评议](investment-method.md)和[V2.x 的八个问题](v2-review.md)，对照原段和历史检验。|
|先看看效果，不想安装|直接打开[模拟周报](../examples/reports/demo/week.md)和[历史回放](../examples/reports/replay.md)|
|在 Windows 同时安装 Codex 技能|下载整个项目，在解压后的根目录双击 `Start.cmd`|
|查术语、分歧或来源|打开使用中心的[交互知识图谱](atlas.md)，按 `/` 搜索|
|核对一只股票的不同看法|打开[多策略比较](compare.md)，点「最新截面」，查看成长与周期为何得出相反判断。|
|记录判断并追查失败原因|打开[决策日志与复盘](journal.md)，选择 FAIL-01，先看当时的材料，再对照实际执行和环境变化。|
|检查买点表现有无衰减|打开[策略持续监测](monitor.md)，选择分段之前、近期跟踪和计划末日，查失败样本与未触发对照。|
|复核多币种净值、盈亏来源与持仓重叠|打开[组合风险与归因](allocation.md)，对照完整账单、历史缺价与对账差异。|
|判断宏观环境有没有变化|打开[宏观与市场状态](macro.md)，依次点时差、首发、采集滞后和修订，核对原行业假设。|
|复核建仓、洗盘、拉升和出货|打开[市场结构与资金行为](structure.md)，按顺序比较放量突破、假突破、缩量回踩和洗盘转弱。|
|查业绩是否超预期、消息后为何反转|打开[事件与预期差](events.md)，试盘后业绩、盘前融资和首发截点。|
|研究存储板块和客户融资|打开[产业链与供需](supply.md)，先看 ETF 调仓，再选择单股做量价和股本压力测试。|
|核对财报或估值|打开[财务与估值](valuation.md)，先试成长股、周期股和修订对照。个人研究先导入完整资料。|
|自动复盘、检查知识或备份|先在[自动化中心](automation.md)预览。默认关闭，确认启用的计划会随工作台服务再次启动。|
|检查公开知识库是否有更新|双击 `CheckKnowledge.cmd` 联网检查一次，按[更新与回滚指南](knowledge-updates.md)核对候选|
|已经用 GitHub Desktop 管理这个仓库|选中公开仓库，点 Repository → Show in Explorer，找到 `Start.cmd`|
|已安装过，想确认版本|打开 Codex 新对话，按下面的验收指令检查实际入口和版本|

## 1　取得完整项目

想先查原话或出处时，打开[纪要查阅指南](knowledge-library.md)。从日历点日期或段号，用名词表核对公司简称。基础资料随项目提供，无需联网或创建个人目录。

打开 [GitHub 公开项目](https://github.com/FindAlphas/zettaranc-skill)。任选一种方式。

- **推荐长期使用 GitHub Desktop。** 在 File → Clone repository → URL 中粘贴仓库网址，选一个长期保留的文件夹。以后点 Fetch origin，有新版本时点 Pull origin。
- **仅下载 ZIP。** 点绿色 Code 按钮，选 Download ZIP。完整解压到固定文件夹。不要在压缩包预览窗口里启动。

正确的项目根目录里同时有 Start.cmd、start.py、README.md、VERSION 和 zettaranc-research 文件夹。下载前请核对仓库和发布者。仅在你信任的项目上运行启动脚本。

## 2　首次启动

Windows 需要 [Python 3.9 或更高版本](https://www.python.org/downloads/windows/)。已安装时无须重装。首次安装 Python 后重新打开文件资源管理器。日常使用不需要安装第三方 Python 包。

1. 双击 **Start.cmd**，等待控制台完成检查。
2. 它会在当前用户的 `.agents/skills/` 下建立指向仓库 `zettaranc-research` 的目录链接。没有复制第二份代码。如果同名目录指向别处，保留原目录并提示链接未安装。仍能打开工作台。
3. 它会在项目的 `local/starter/` 初始化股票池模板、计划模板和五天模拟复盘。默认不联网，不启用计划，不连接券商。
4. 浏览器自动打开 **研究工作台**。在侧栏点 **离线阅读页** 可查使用中心和高清图谱。启动窗口请保持打开。浏览器没有出现时，可将窗口中的完整本机入口复制到自己的浏览器。链接含会话凭据，请勿发送给他人。单独阅读也可以双击 `local/starter/index.html`。
5. 用完后在侧栏点 **退出**，工作台关闭后再次双击 Start.cmd 可刷新阅读页。已有配置和同版本演示会保留。新版本的演示使用新的目录。

想在终端中运行演示或批量复盘，可读[命令行示例](command-line.md)。

仅需离线初始化而不想安装全局技能时，可以让 Codex 在根目录运行 `python -B -X utf8 start.py --no-install --workbench --open`。macOS 或 Linux 可用 `python3 -B -X utf8 start.py --workbench --open` 建立用户级符号链接，首次发布主要在 Windows 验证。

## 3　让 Codex 认出技能

在 Codex 中打开项目文件夹并新建一次对话。输入 `$zettaranc-research`，也可直接粘贴下面的完整请求。若技能列表暂未刷新，关闭并重新启动 Codex。路径及链接方式见 [OpenAI 技能说明](https://developers.openai.com/codex/skills/)。

> 请使用 $zettaranc-research。先告诉我当前技能的版本、实际项目位置和安装检查结果。不要联网。读取内置模拟复盘，说明 6 月 10 日 SIM.US 的防线，以及 6 月 11 日发生了什么。把日报和周报链接发给我。

预期结果是 6 月 10 日识别 B3，原防线 11.10。次日收盘为 11.00，应保留首次失效记录。若没有找到已生成的演示，可让 Codex 运行五天模拟复盘。若选了其他项目，先让 Codex 确认访问的是你希望使用的公开仓库。

## 4　开始第一次实际研究

> 请用 $zettaranc-research 建立一个仅保存在本机的美股观察池，包含 DRAM.US、SMH.US 和 NVDA.US。允许本次获取公开日线。请用最近一个已经结束且数据可见的美国交易日复盘，提供报告链接，说明哪些结论还缺证据。不要改动公开配置、提交仓库或启用定时任务。

如需替换标的，直接告诉 Codex 股票名称和市场。首次建议只看少量标的。使用 ETF 时另查成分股与跟踪偏差。免费行情接口可能限流、无法访问或暂时没有当日收盘，此时不能把演示数据或旧收盘当成最新结论。

|本地文件|用途|
|---|---|
|`local/starter/index.html`|离线阅读页，收录公开指南与脱敏报告|
|`local/starter/atlas.html`|公开交互图谱，双击即可查询。另行导出的历史或个人版本在 `local/atlas/`|
|`local/starter/us.json`、`cn.json`、`hk.json`|个人可编辑的市场模板，初始代码仅作示例|
|`local/starter/workflow.json`|离线模拟配置，演示时与真实行情分开|
|`local/starter/schedule.json`|时间表样例，只有手动执行或注册计划才运行|
|`local/starter/knowledge.json`|知识来源、搜索词及检查间隔。初始化时不联网|
|`local/starter/demo-2.15.0/`|五份日报、周报、截至演示日的月报以及配套 JSON|
|`local/starter/pages/`|程序生成的阅读页，每次初始化重新生成，请勿在里面保存私人资料|

日常用法见[中文提问指南](daily-use.md)。想自己指定输入、生成历史案例和各类报告时，查看[分步操作及排错](report-recipes.md)。

## 5　升级、迁移与卸载

- **旧版图册与原始快照。** 项目升级后先在个人研究的本机设置中查看[独立资料库](source-archive.md)。显示待迁移时，退出工作台，双击 **MigrateArchive.cmd**。只读公开正文可跳过此步。
- **原目录升级。** 可双击 [BackupLocal.cmd](local-backup.md) 备份 local 中需要保留的私人资料，包括 `local/journal/` 的个人决策记录、`local/knowledge/` 的发现和审核记录、`local/updates/` 的增量正文和更正记录。再用 GitHub Desktop 拉取更新，重新双击 Start.cmd 更新图谱和阅读页。目录链接继续指向原项目，修改过的个人配置会保留。V2.15.0 仍可校验和汇总 2.0.0 至 2.13.0 的已发布版日报。详见[报告复核与知识重放](reliability.md)。若要复算旧版专项报告或冻结研究，请一并保留签发时的程序、原始 JSON 和对应的本机数据批次。
- **换目录。** 先核实技能链接指向的原文件夹。只解除当前用户技能目录内的那一个链接，再到新目录双击 Start.cmd。原仓库和 local 由你单独保管。
- **卸载。** 可以直接告诉 Codex 下面这句话。若原来是手工复制的普通文件夹，先备份，避免误删。不会自动停止此前由你另行创建的操作系统任务。

> 请核对我用户技能目录下 zettaranc-research 的实际目标。仅当它是指向本项目的目录链接时，移除这个链接。保留仓库、私人数据、历史报告和其他技能。若是普通文件夹，请停止并说明。

## 6　遇到问题时

|现象|怎么处理|
|---|---|
|找不到 Python|安装 Python 后重新打开窗口。也可以直接使用预先整理的公开报告|
|出现权限提示或同名技能冲突|不要删除旧目录。让 Codex 检查用户技能目录是否已有独立安装、链接是否失效|
|想确认安装成功|让 Codex 在项目根目录运行 `python -B -X utf8 start.py --check`|
|阅读页没有刷新|再次双击 Start.cmd，重新打开 local/starter/index.html|
|日报提示已存在|打开原报告，或指定一个新的本地归档目录。不要编辑原始 JSON|
|演示目录不完整|先把该版本的演示移到备份目录，再重新启动|
|想检查程序完整性|让 Codex 运行 `python -B -X utf8 verify.py`，检查指纹、入口、链接和离线测试|

**隐私提醒**　不要把原始券商对账单、登录凭证、个人账户或未经脱敏的截图提交到公开项目。local 默认被 Git 忽略，但你仍应单独备份。公开样例均可直接阅读，真实持仓只在本机核对。
