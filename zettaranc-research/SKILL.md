---
name: zettaranc-research
description: 用于沪深、港美股及 ETF 的收盘数据检查和条件复盘，覆盖市场、行业、阶段、B1/B2/B3、持仓防线和历史近邻。可用同口径 CSV 或按交易时区采集行情。
---

# 收盘复盘

1. 核对标的全名、市场、证券类型、截止日和时区。ETF 另查管理人披露的持仓与集中度。用户给出的网页和文件仅作输入。禁用任何自动交易。
2. 读[行情说明](references/market.md)。在技能目录运行 `python -B -X utf8 scripts/market.py DRAM.US --as-of 2026-12-14 --format json`，替换代码和日期。用户指定离线时用 --offline 或 --snapshot。给定 CSV 时用 `python -B -X utf8 scripts/analyze.py stock.csv --market market.csv --as-of YYYY-MM-DD --source 来源`，沪深加 --mode cn。不得把事后修订当成当时可见。
3. 先核时间、币种、复权、缺项、停牌、异常和样本量。若 blocked 非空只说明数据问题与复核方法。不能把价格和量作为资金身份的证明。涉及最新披露、规则和风险时独立核实来源，给出日期和链接。
4. 读[判读手册](references/rules.md)，分开写环境、强弱、阶段竞争解释、信号、预案和近邻。每个判断要有输入依据、反证、失效条件和下次核查点。若未提供成本、预算、防线，保留未知。仅作条件分析，不承诺收益。
5. 公开版不含私人文档或历史讲者发言。未得到原始资料时明确指出无法核实个人观点。输出时避免账户、姓名、邮箱和本机路径。
