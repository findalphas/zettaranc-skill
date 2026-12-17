# Windows 第一次打开

[回到首页](../README.md) · [五个练习](practice.md) · [安装技能与其他系统](getting-started.md) · [界面预览](previews.md)

**已有项目文件夹？** 直接用当前目录中的启动脚本。若准备换电脑或从备份恢复，请先看[升级指南](upgrading.md)，恢复完成前不要启动或初始化。

[V2.16.3 发布包](https://github.com/findalphas/zettaranc-skill/archive/refs/tags/v2.16.3.zip)使用 Python 3.14 或更高版本。若使用历史发布包，请对照包内启动脚本和环境说明。

1. 首次使用请取得[完整项目](https://github.com/findalphas/zettaranc-skill)。若下载 ZIP，在文件资源管理器右键选「全部解压」，放到自己可以写入的普通文件夹。不要在压缩包内启动。
2. 进入能看到 `README.md`、`Open.cmd`、`VERSION` 和 `tools` 的同一层。双击 **Open.cmd**。只在有权使用、来源可信且系统允许运行脚本的电脑上操作。
3. 已有 Python 3.14 或更高版本时优先使用它。没有时会显示 Python 官网地址、文件校验值和确认提示。接受下载按 `Y` 再回车，不接受直接回车退出。首次下载约 12 MB。无需管理员权限，不更改 PATH、系统执行策略或个人 Codex 技能。
4. 浏览器打开本机研究台后选「模拟研究 → 研究一只股票」，先读[教学报告](one-click.md)。查公司资料时展开「公司与产业 → 全球数据与公司研究」。无需填写账户、密码或持仓。保留命令窗口，结束时点侧栏「退出」。本机网址含临时访问凭据，请勿分享。
5. 以后仍双击 `Open.cmd`。便携版会复用本机文件并重新验证。首次联网获取行情或启用定时更新需要另行确认。重启会继续检查已启用的任务。

启动窗口会显示本次使用的 Python 版本。Windows 入口先查 PATH 中的可用解释器，再查已注册的解释器。跳过版本过低的程序及应用商店占位程序。只有 `Open.cmd` 提供便携版后备方案。其他入口需要系统安装的 Python 3.14 或更高版本。

## 选择启动方式

|操作|结果|
|---|---|
|双击 `Open.cmd`|初始化阅读页、模拟报告并打开工作台，无需安装 Codex 技能。|
|双击 `Start.cmd`|使用已安装的 Python，同时建立或检查 Codex 技能链接并打开工作台。仅有便携版时请先看[安装指南](getting-started.md)。|
|在项目根目录的 PowerShell 运行 `.\Open.cmd --check`|生成并核对本机配置、阅读页与演示，不启动工作台服务或安装技能。|
|运行 `.\Open.cmd --portable --check`|指定使用便携版完成相同检查。|

### 只检查现有文件

`Open.cmd --check` 会写入初始化文件，检查范围不包括技能链接。以下只读检查适用于已经初始化的项目。

在项目根目录运行 `python -B -X utf8 start.py --no-install --check`。它核对六个本地配置、演示原件和阅读页生成清单，不启动服务，也不重建页面。首次升级后若提示页面缺失、过期或损坏，运行 `python -B -X utf8 start.py --no-install` 重新生成，再执行只读检查。两步都不安装技能。若要同时检查 Codex 技能链接，运行 `python -B -X utf8 start.py --check`。

配置报错时先备份 `local/starter/`，按提示修复对应 JSON。保留原件后也可以只将报错文件移到项目外，再重新初始化以取得默认配置。已有配置不会被程序覆盖。行情内容和外部来源可用性需在对应功能中另行核对。

## 官网下载失败，或者电脑不能联网

在能访问官网的电脑打开 [Python 3.14.11 发布页](https://www.python.org/downloads/release/python-31411/)，找到与目标电脑架构一致的 **Windows embeddable package**。解压项目后，在 `Open.cmd` 同级创建 `private` 文件夹，放入下表对应的官方原始 ZIP，保留文件名和压缩格式。便携解释器只在当前工程内使用。

|Windows 架构|官网压缩包|SHA-256|
|---|---|---|
|Intel 或 AMD 64 位|[python-3.14.11-embed-amd64.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip)|`52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964`|
|ARM64|[python-3.14.11-embed-arm64.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-arm64.zip)|`e3468b4af2bec7dd6390a271f347213b1a18658b0bf33a9d2b73554a2fba536e`|
|32 位|[python-3.14.11-embed-win32.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-win32.zip)|`f1543601436a99754e06c366269424551fe78fd204a17d08b159ff6e64ac0128`|

- 遇到 SHA-256 不符或运行目录有额外文件，先停止。只隔离提示中的压缩包或对应解释器目录，重新取得官网原件。不要删除整个 `private` 或 `local`，它们还存有授权和研究记录。
- 如果系统不允许 PowerShell 脚本，按组织要求安装支持的 Python 并加入 PATH 后重试。不要绕过执行策略。如果当前系统无法运行 Python 3.14，请在支持它的电脑上使用 V2.16.3。
- 如果网页没有自动打开，按命令窗口给出的本机地址访问。若窗口已经关闭，请重新启动。移动或升级前先按[本机备份指南](local-backup.md)保留自己的数据。
- 便携版只含标准库。离线研究和读取随版历史结果无需安装依赖。重新解析日本名册 PDF 等维护任务另见[历史验证](historical-universe.md)。

Windows x64 上已验证本机解释器和官方便携包。ARM64、32 位核对了官网文件指纹，尚无对应硬件启动记录。
