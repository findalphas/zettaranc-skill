# Windows 第一次打开

[回到首页](../README.md) · [五个练习](acceptance-215.md) · [安装技能与其他系统](getting-started.md) · [界面预览](previews.md)

1. 下载[完整项目](https://github.com/findalphas/zettaranc-skill/archive/refs/tags/v2.16.0.zip)。在文件资源管理器右键选「全部解压」，放到自己可以写入的普通文件夹。不要在压缩包内启动。
2. 进入能看到 `README.md`、`Open.cmd`、`VERSION` 和 `tools` 的同一层。双击 **Open.cmd**。只在有权使用、来源可信且系统允许运行脚本的电脑上操作。
3. 已有 Python 3.9 或更高版本时优先使用它。没有时会显示 Python 官网地址、文件校验值和确认提示。接受下载按 `Y` 再回车，不接受直接回车退出。首次下载约 12 MB。无需管理员权限，不更改 PATH、系统执行策略或个人 Codex 技能。
4. 浏览器打开本机研究台后选「模拟研究 → 全球数据与公司研究」。首次进入不需要填账户、密码或持仓。保留命令窗口，结束时关闭该窗口。本机网址含临时访问凭据，不要分享。
5. 以后仍双击 `Open.cmd`。便携版会复用本机文件并重新验证。开启行情与每日更新需要在工作台中另行授权。

## 已有 Python 怎么选

|操作|结果|
|---|---|
|双击 `Open.cmd`|只打开工作台，适合首次使用。|
|双击 `Start.cmd`|沿用完整启动流程，包含 Codex 技能安装或更新流程，详见[安装指南](getting-started.md)。|
|在项目目录运行 `Open.cmd --check`|只生成和核对离线示例，不启动浏览器。|
|运行 `Open.cmd --portable --check`|指定使用便携版完成相同检查。|

## 官网下载失败，或者电脑不能联网

在能访问官网的电脑打开 [Python 3.14.11 发布页](https://www.python.org/downloads/release/python-31411/)，找到与目标电脑架构一致的 **Windows embeddable package**。解压项目后，在 `Open.cmd` 同级创建 `private` 文件夹，放入下表对应的官方原始 ZIP，保留文件名和压缩格式。便携解释器只在当前工程内使用。

|Windows 架构|官网压缩包|SHA-256|
|---|---|---|
|Intel 或 AMD 64 位|[python-3.14.11-embed-amd64.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip)|`52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964`|
|ARM64|[python-3.14.11-embed-arm64.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-arm64.zip)|`e3468b4af2bec7dd6390a271f347213b1a18658b0bf33a9d2b73554a2fba536e`|
|32 位|[python-3.14.11-embed-win32.zip](https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-win32.zip)|`f1543601436a99754e06c366269424551fe78fd204a17d08b159ff6e64ac0128`|

- 遇到 SHA-256 不符或运行目录有额外文件，先停止。只隔离提示中的压缩包或对应解释器目录，重新取得官网原件。不要删除整个 `private` 或 `local`，它们还存有授权和研究记录。
- 如果系统不允许 PowerShell 脚本，按组织要求安装支持的 Python 并加入 PATH 后重试。不要绕过执行策略。旧版 Windows 若不支持 3.14，请用适合系统的已安装版本。
- 如果网页没有自动打开，按命令窗口给出的本机地址访问。若窗口已经关闭，请重新启动。移动或升级前先按[本机备份指南](local-backup.md)保留自己的数据。
- 便携版只含标准库。离线研究和读取随版历史结果无需安装依赖。重新解析日本名册 PDF 等维护任务另见[历史验证](universe-215.md)。

本版在 Windows x64 上验证了本机解释器和官方便携包。ARM64、32 位核对了官网文件指纹，尚无对应硬件启动记录。
