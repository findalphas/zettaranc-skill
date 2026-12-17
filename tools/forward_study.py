"""用登记时的原程序和量价引擎复核 2027 年留出样本。"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from registered import forward_study as protocol
from frozen import engine as original_engine

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "zettaranc-research/scripts"


class RegisteredFiles:
    """只把已迁移的两份源文件指回原件。原协议仍逐字节核对六个登记摘要。"""

    def __truediv__(self, name):
        if name == "tools/forward_study.py":
            return Path(protocol.__file__)
        if name == "zettaranc-research/scripts/engine.py":
            return Path(original_engine.__file__)
        return ROOT / name


def _private_module(path):
    # 单独加载两层调用方，不能覆盖工作台中同名的现行函数。
    spec = spec_from_file_location("_protocol_" + path.stem, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _bind():
    cohort = _private_module(SCRIPTS / "cohort_data.py")
    cohort.indicators = original_engine.indicators
    cohort.signals = original_engine.signals
    markets = _private_module(ROOT / "tools/public_markets.py")
    markets.features = cohort.features
    protocol.markets = markets
    protocol.ROOT = RegisteredFiles()
    protocol.PLAN = ROOT / "docs/forward-2027.json"


_bind()
verify = protocol.verify
replay = protocol.replay
receive = protocol.receive
definition = protocol.definition
validate_time = protocol.validate_time
quotes = protocol.quotes
time = protocol.time
SPLIT = protocol.SPLIT
FIRST = protocol.FIRST
END = protocol.END
PLAN = protocol.PLAN
markets = protocol.markets
main = protocol.main

if __name__ == "__main__":
    main()
