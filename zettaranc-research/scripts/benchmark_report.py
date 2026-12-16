"""证券及宏观只读报告共用命令行和复核入口。"""
import argparse
import json
from pathlib import Path

from casebook import VERSION, check
from portfolio import unique
import quality
from valuation import select_version


FIELDS = {"demo", "q", "benchmark", "day", "at", "strict", "revision", "vintage"}


class ResearchReport:
    """实际入口定义复算用的查询字段及帮助文字。"""
    fields = FIELDS

    def add_query(self, parser):
        raise NotImplementedError

    def query(self, report):
        raise NotImplementedError

    def __init__(self, kind, template, run, description):
        self.kind = kind
        self.template = template
        self.run = run
        self.description = description

    def verify_report(self, root, report):
        check(isinstance(report, dict) and report.get("schema") == self.kind + "-1" and report.get("version") == VERSION,
              "请使用原项目版本及相应的 JSON 报告")
        args = self.query(report)
        result = self.run(root, args)
        check(quality.encoded(result) == quality.encoded(report), "复算与原报告不一致，请检查输入版本、条件和文件完整性")
        return dict(verified=True, fingerprint=result["fingerprint"], revision=result["revision"],
                    id=args["q"], day=result["day"])

    def handle(self, action, obj, root):
        if action == self.kind + ".list":
            check(set(obj) <= {"demo", "vintage", "revision"}, "版本查询字段不正确")
            revision, _, versions, _ = select_version(root, obj, self.template)
            return dict(revision=revision, revisions=versions)
        if action == self.kind + ".verify":
            raw = obj.get("report_text")
            check(isinstance(raw, str) and 0 < len(raw.encode()) <= 6 * 1024 * 1024, "请选择 6 MiB 内的原始 JSON")
            try:
                report = json.loads(raw.lstrip("\ufeff"), object_pairs_hook=unique)
            except (ValueError, RecursionError) as exc:
                raise ValueError("报告 JSON 格式异常，请选择原文件") from exc
            check(type(obj.get("demo")) is bool and isinstance(report, dict) and report.get("demo") is obj["demo"],
                  "请切换到原报告的模拟或个人研究模式")
            return self.verify_report(root, report)
        check(action == self.kind + ".run", "未知研究操作")
        result = self.run(root, obj)
        return dict(result, json_text=quality.encoded(result).decode("utf8"))

    def main(self, argv=None):
        parser = argparse.ArgumentParser(description=self.description)
        parser.add_argument("--version", action="version", version="zettaranc-research " + VERSION)
        parser.add_argument("--demo", action="store_true", help="使用内置模拟数据")
        self.add_query(parser)
        parser.add_argument("--at", help="可见截止，含时区")
        parser.add_argument("--strict", action="store_true", help="限制实际采集时间")
        parser.add_argument("--revision", default="", help="资料完整版本指纹")
        parser.add_argument("--vintage", default="", help="本机整批入库截止，含时区")
        parser.add_argument("--verify", type=Path, help="按完整原始 JSON 复核")
        parser.add_argument("--format", choices=("json", "md"), default="json")
        parser.add_argument("--out", type=Path, help="另存新文件，不覆盖既有报告")
        a = parser.parse_args(argv)
        try:
            if a.verify:
                check(all(getattr(a, k) == parser.get_default(k) for k in vars(a) if k != "verify"),
                      "复核时只传 --verify 和报告路径")
                report = json.loads(a.verify.read_text("utf-8-sig"), object_pairs_hook=unique)
                print(quality.encoded(self.verify_report(quality.ROOT, report)).decode())
                return
            result = self.run(quality.ROOT, {k: v for k, v in vars(a).items() if k in self.fields and v is not None})
            output = result["markdown"] if a.format == "md" else quality.encoded(result).decode()
            if a.out:
                with a.out.open("x", encoding="utf8", newline="\n") as f:
                    f.write(output)
                print("已保存", a.out)
            else:
                print(output)
        except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as exc:
            parser.error(str(exc))


class BenchmarkReport(ResearchReport):
    def add_query(self, parser):
        parser.add_argument("--q", help="证券代码、名称或稳定 ID")
        parser.add_argument("--benchmark", help="同市场基准，留空可只看标的")
        parser.add_argument("--day", help="交易所当地资料日 YYYY-MM-DD")

    def query(self, report):
        check((FIELDS - {"q"}) <= report.keys() and report.get("revision") and isinstance(report.get("identity"), dict),
              "报告缺少查询条件或版本")
        benchmark = report["benchmark"]
        check(benchmark is None or (isinstance(benchmark, dict) and isinstance(benchmark.get("id"), str)), "基准身份缺失")
        args = {k: report[k] for k in FIELDS - {"q", "benchmark"}}
        args.update(q=report["identity"].get("id"), benchmark=benchmark["id"] if benchmark else "")
        return args
