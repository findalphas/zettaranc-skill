"""本机自动化中心。默认列出计划。只有 tick 执行已启用且到期的任务。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"zettaranc-research/scripts")]
from tools.python_runtime import require_supported

if __name__ == "__main__":
    require_supported()

from casebook import VERSION
from tools.desk import automation


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__, color=False, suggest_on_error=True)
    parser.add_argument("--version", action="version", version="zettaranc-research "+VERSION)
    parser.add_argument("action", nargs="?", default="list",
                        choices=["list","preview","enable","pause","stop","tick"])
    parser.add_argument("--demo", action="store_true", help="使用演示预览")
    parser.add_argument("--kind", choices=list(automation.KINDS))
    parser.add_argument("--time", help="北京时间 HH:MM")
    parser.add_argument("--pool", default="")
    parser.add_argument("--mode", choices=["csv","cache","live"], default="csv")
    parser.add_argument("--retries", type=int, default=0)
    parser.add_argument("--id", help="要暂停的计划 ID")
    parser.add_argument("--confirm", help="核实预览后传入 token 保存并启用")
    args = parser.parse_args(argv)
    if args.demo and args.action not in ("list","preview"):
        parser.error("演示仅支持 list 或 preview")
    if args.action=="enable" and not args.confirm:
        parser.error("使用相同设置预览，再用 --confirm 提交预览指纹")
    try:
        if args.action == "tick":
            result = automation.tick(root)
        else:
            job = dict(kind=args.kind,time=args.time,pool=args.pool,mode=args.mode,retries=args.retries)
            obj = dict(demo=args.demo,job=job,id=args.id,token=args.confirm,confirmed=bool(args.confirm))
            result = automation.handle("automation."+args.action, obj, root)
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        if args.action=="tick" and any(row["status"] in {"failed","blocked","calendar_unknown","retry"}
                                       for row in result):
            return 1
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
