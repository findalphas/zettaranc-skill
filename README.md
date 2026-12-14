# zettaranc-skill

**V1.2.0 · 公开研究版**　用日线复盘市场环境、相对强弱、阶段假设、B1 至 B3 序列、持仓约束和同标的历史近邻。

[技能入口](zettaranc-research/SKILL.md) ｜ [行情口径](zettaranc-research/references/market.md) ｜ [规则与反证](zettaranc-research/references/rules.md)

## 快速开始

使用 Python 3.9+ 标准库。在仓库根目录先运行离线模拟测试。

~~~powershell
python -B -X utf8 verify.py
~~~

按需联网或用本机已有快照复盘。以下示例按美国市场交易日选择已结束的收盘数据。

~~~powershell
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-14 --sector SOXX.US
python -B -X utf8 zettaranc-research/scripts/market.py DRAM.US --as-of 2026-12-14 --sector SOXX.US --offline
~~~

自主提供 UTF-8 CSV 时，表头为 date,open,high,low,close,volume，日期使用 YYYY-MM-DD，按日升序。标的至少 91 行，宽基至少 61 行。给定复权方式和来源。持仓参数仅在本地使用。完整的 2026 年常规假期表以外需要人工确认。

公开包只分发程序、方法摘要、模拟测试和使用说明，不附带私人档案、逐字纪要、图像、持仓、行情库或过往版本历史。不要上传本地快照和含持仓的报告。程序不下单，未验证收益。代码许可见 [LICENSE](LICENSE.md)，外部行情遵循各提供方的使用条件。
