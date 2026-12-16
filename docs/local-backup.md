# 本机资料备份与恢复

[使用中心入门](getting-started.md) · [知识更新与回滚](knowledge-updates.md)

**此处备份项目内的 local。** 已迁出的原图和网页快照请用 [BackupArchive.cmd 与 RestoreArchive.cmd](source-archive.md) 单独保管。尚未迁移的老目录仍包含在 local 备份中。自定义资料库路径保存在 `private/archive.json`，换电脑后请重新选择。

[决策日志](journal.md)的原件存放在 `local/journal/`，随整个 local 备份。恢复到新位置后，核对原编号、实际登记时间和末条指纹。项目外的报告原件、手工另存的附件和 `private/` 下的草稿请单独保管。

研究快照在 `local/records216/`，连续前瞻计划与观察在 `local/prospect216/`，同属本机备份范围。定时授权文件位于 `private/`，换机后需重新确认。独立答卷和浏览器下载的报告在下载目录，需另行保管。

## 双击备份

1. 等待复盘、导入、审核及定时任务结束，关闭正在编辑本地文件的软件。
2. 在完整项目根目录双击 **BackupLocal.cmd**。没有 `local` 时只显示提示。备份全程离线，使用 Python 3.9 或以上版本。
3. 核对窗口里的备份目录。默认位于 `private/backups/local-时间-随机编号/`，按 UTC 命名。每次新建一份，不清理老备份。每份包含 `files/` 和 `manifest.json`，应当一起保管。请预留足够的磁盘空间。

程序复制 `local/` 内的普通文件及空目录，包括个人配置、增量稿、审核历史、持仓记录、行情和报告。它会复读原件，核对目录、文件及 SHA-256，检测到来源变化会停止。文件时间、访问权限和系统属性不在恢复范围。源目录中含链接、重解析点、Git 元数据、特殊文件或任务锁时会拒绝备份。请先查明原因，不要直接删除锁或移动生效中的档案。

**备份未加密，可能含私人资料。** 本项目默认忽略 `local/` 和 `private/`。请勿提交、公开分享或把资料发给行情服务。只在同一磁盘保留备份无法应对磁盘故障。长期保管请另存到由你管理的受保护磁盘，同时记下对应的项目版本。

## 双击恢复

双击 **RestoreLocal.cmd**，程序会选择默认目录中时间最新的一份，核对内容并显示即将写入的路径。**只有输入 Y 并回车才写入。**

- `local/` 不存在时，新建并恢复到原位。换电脑时请先取得对应版本的项目，把完整备份目录放入 `private/backups/`，在第一次运行 Start.cmd 前恢复。
- `local/` 已存在时，另存到 `private/recovered/` 下的独立新目录，保留当前资料。新副本不会自动生效。如要整套换回，先核实两份资料并单独保留当前目录，再在 `local/` 不存在时重新执行恢复。避免手工拼接不同版本的知识日志。
- 恢复后再次双击 **Start.cmd** 可刷新离线阅读页。操作系统定时任务、Git 历史、仓库程序、外部行情目录和用户技能链接均未打包。

## 自选位置、旧备份及校验

命令从项目根目录执行。以下位置仅作示例。自选目录应在本机仓库以外，恢复目的地须为尚未存在的全新路径。

~~~powershell
python -I -B -X utf8 tools/local_backup.py backup --out "E:\个人备份"
python -I -B -X utf8 tools/local_backup.py verify
python -I -B -X utf8 tools/local_backup.py verify "E:\个人备份\具体备份目录"
python -I -B -X utf8 tools/local_backup.py restore "E:\个人备份\具体备份目录" --to "E:\恢复副本"
python -I -B -X utf8 tools/local_backup.py restore "E:\个人备份\具体备份目录" --to "E:\恢复副本" --apply
~~~

`verify` 和 `restore` 不指定备份时只查默认目录。单独执行 `restore` 是只读预览。未通过验证时不会跳过损坏的最新备份自动回退，可明确指定旧备份。SHA-256 校验用于识别意外变动，不能判断提供者的身份。请只使用自己的可信备份，可在另一处保存 `verify` 显示的清单指纹供日后比对。
