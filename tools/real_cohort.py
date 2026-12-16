"""重算 V2.13 的美国股票池实验，只输出汇总指标与输入指纹。"""
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "zettaranc-research/scripts"))
import cohort


def run(folder):
    return cohort.run(
        prices=(folder/"bars.csv").read_text(encoding="utf-8-sig"),
        pool=(folder/"pool.csv").read_text(encoding="utf-8-sig"),
        start="2014-01-02", test_start="2016-01-04", end="2017-11-10",
        source="历史成分重建与公开日线，事后回放，仅限方法验证",
        basis="历史归档调整价，非当日原始成交价",
        horizon=20, fee_bps=5, slippage_bps=5, sell_tax_bps=0, require_flags=False)


def table(rows):
    return ["|"+"|".join(map(str, row))+"|" for row in [rows[0], ["---"]*len(rows[0]), *rows[1:]]]


def report(result):
    us = result["markets"]["US"]
    lines = ["## 两段实验结果", "", "实验指纹 "+result["sha256"], "",
             "净收益、相对 A 的超额、最大回撤、持现、摩擦、同仓基准均按百分数列示。"
             "换手为双边名义额相对初始资金的倍数。第一列为组别，成交只计已结算笔数。"
             "缺项统计缺少筛选证据的候选证券日。破折号表示不适用或不可计算。", ""]
    for key, name in (("train", "校准段"), ("test", "时间留出段")):
        block = us[key]
        lines += [f"### {name}　{block['first']} 至 {block['last']}", "",
                  f"{block['sessions']} 个基准日，{block['windows']} 个完整窗口，"
                  f"{block['candidates']:,} 个候选证券日。{block['b1']:,} 次 B1 中，"
                  f"{block['mature_b1']:,} 次窗口已满，{block['b1_losses']:,} 次端点净变动为负。", ""]
        rows = [["组别", "成交", "未结", "缺项", "净收益", "超额", "最大回撤", "持现", "换手", "摩擦", "同仓基准"]]
        for group, title in cohort.NAMES.items():
            s = block["groups"][group]
            rows.append([group+" "+title, s["trades"], s["unknown"], s.get("missing_signal", "—")]+
                        [cohort.fmt(s.get(k)) for k in ("net_pct", "excess_pct", "drawdown_pct", "cash_pct",
                                                       "turnover", "costs_pct", "matched_pct")])
        lines += table(rows)+[""]
    lines += ["### 每增加一项条件，指标变化多少", "",
              "每项取左边策略减右边策略。回撤差为正表示回撤减轻。除成交笔数外，差值单位为百分点。"
              "按完整精度计算后再显示两位小数。", ""]
    rows = [["比较", "校准净收益差", "留出净收益差", "留出回撤差", "留出持现差", "留出摩擦差", "留出成交笔数差"]]
    for pair in ("D-C", "E-D", "F-E", "G-F", "H-G", "I-H"):
        valid = us["test"]["contributions"][pair]
        train = us["train"]["contributions"][pair]
        rows.append([pair, cohort.fmt(train["net_pct"])]+[cohort.fmt(valid[k]) for k in
                    ("net_pct", "drawdown_pct", "cash_pct", "costs_pct")]+[valid["trades"]])
    return "\n".join(lines+table(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="由 historical_panel.py 生成两份 CSV 的目录")
    parser.add_argument("--check", action="store_true", help="逐项核对当前版本文档中的整段汇总和输入指纹")
    args = parser.parse_args()
    try:
        summary = report(run(args.folder))
        if args.check and summary not in (ROOT/"docs/us-cohort.md").read_text("utf8"):
            parser.error("汇总表或输入指纹与归档不同，请检查数据、代码和版本")
        print(summary)
    except (KeyError, ValueError, OSError) as exc:
        parser.error(str(exc))
