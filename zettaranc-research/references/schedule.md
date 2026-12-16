# 定时复盘

工作台日常计划优先使用项目根目录下 `docs/automation.md` 的自动化中心。这里保留独立计划文件和命令行用法，尤其是盘前和周月任务。请勿在两个入口对同一目标重复排程。

[调度脚本](../scripts/schedule_review.py)每次检查一个时间窗口并退出。默认预览，不写任务、不联网、不安装后台服务、不下单。定时运行由用户选择的本地调度器触发。

## 预览

从仓库根目录运行下列示例，检查北京时间 2026 年 6 月 13 日 07:40 到期的任务。此时应选择美国市场 6 月 12 日收盘。

~~~powershell
$script = "zettaranc-research/scripts/schedule_review.py"
python -B -X utf8 $script zettaranc-research/data/schedule.json --at 2026-06-13T07:40:00+08:00
~~~

[计划模板](../data/schedule.json)中的 time 均为北京时间。每项任务从指定时间与该市场数据可见时间两者较晚者开始，窗口为半小时。盘前窗口最迟到 09:30。休市跳过。遇到未经核定的工作日，返回 `calendar_unknown` 并暂停自动执行，先查[年度休市表与补表说明](../../docs/trading-calendar.md)。

|任务|模板时间|报告日期|
|---|---|---|
|美股 close|07:30|美国市场前一自然日，休市跳过|
|沪深、港股 pre|09:00|只在开市日运行，复核上一个已结束交易日|
|沪深 close|16:30|当日收盘|
|港股 close|16:40|原行情模块把常规收盘数据可见时刻设在 16:40|
|week|周六 08:30|以前一天为周报截止日|
|month|每月一日 09:30|以上月最后一日为截止日|

## 准备本地计划

复制模板到新的个人目录。只保留需要的任务，按[工作流手册](workflow.md)修改对应行情配置。config 和 out 相对计划文件，行情配置内的路径相对该配置。每项日任务使用独立目录，周月汇总与相应收盘任务共用归档。

~~~powershell
New-Item -ItemType Directory -Path local/review-jobs
Copy-Item -LiteralPath zettaranc-research/data/schedule.json -Destination local/review-jobs/schedule.json
Copy-Item -LiteralPath zettaranc-research/data/watchlists/us.json -Destination local/review-jobs/us.json
Copy-Item -LiteralPath zettaranc-research/data/watchlists/cn.json -Destination local/review-jobs/cn.json
Copy-Item -LiteralPath zettaranc-research/data/watchlists/hk.json -Destination local/review-jobs/hk.json
python -B -X utf8 $script local/review-jobs/schedule.json
~~~

模板默认读取本地缓存。新目录没有缓存时，先提供本地 manifest 或准备行情快照。若需要联网，须在对应日任务上设置 `"live":true`，执行命令也须加入 --live。严格历史任务设置 `"strict":true`，不能同时启用联网。--at 仅用于预览。

## 按需运行

在用户明确决定执行时，去掉 --at，按当前时刻检查一次已到期任务。

~~~powershell
python -B -X utf8 $script local/review-jobs/schedule.json --execute
~~~

若需自动运行，可在 Windows 任务计划程序创建每日触发任务，每 10 分钟重复一次，持续一天。程序填写本机 Python 可执行文件，参数填写 `-B -X utf8 zettaranc-research/scripts/schedule_review.py local/review-jobs/schedule.json --execute`，起始位置填本地仓库根目录。建议设置已有实例运行时跳过新实例。停用任务即可停止，脚本不常驻。

- preview 为 true 时仅返回到期状态。early、due、missed、rest 分别表示尚未到时、窗口内、错过窗口、无需运行。
- 执行结果为 complete、duplicate 或 partial 时分别表示已完成、已有完整报告、已保存不完整报告。不同阶段共用同一日期会冲突。缺配置、超时、未授予联网、目录占用、缺少最近一期日报等情况会保留独立状态。
- 各任务以 out 下的 .schedule 记录执行状态，不保存持仓内容。单任务超时为 30 分钟。异常中断留下锁时先确认进程已退出再处理。部分失败的归档保持原样，先检查 failures，再用独立目录手动重算。
- 计划不会补跑错过的窗口。输出中检查报告对应的交易日、日志及缺口，周月报只统计已有日报，缺最近应有交易日时暂缓生成。
