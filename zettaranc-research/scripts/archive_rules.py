"""封存规则仅用于旧实验和旧报告。当前分析不能通过这些接口签发旧版本。"""
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = {'engine.py': '07d09a068b0384423d50bfaf558fa50c78baeb6889688d50a6d73c8afd222fdf',
          'execution.py': '01dbce2976b3848664f31409dd2ae40f9793e4b226f6837eb85927744e963f0f',
          'scan.py': '53f7c1fb803cb85f39fbda624e8d2465a5b1f607263ab957aaafc8799cb059f8'}
DAILY = {'engine.py': '07d09a068b0384423d50bfaf558fa50c78baeb6889688d50a6d73c8afd222fdf',
         'metrics.py': '1e6066a5e5b3ebec30f51002daf3502b61de2d22759db84e161ecbab57236cba',
         'scan.py': '60c19cd7ca341f816b5cbb319d4a4e27efd3deb41d75b8a7ae847072a50988b2',
         'quotes.py': '5743d4e7daf5699038764daf8041109cdbe4134aacbcde9a4dcde38ee80afe13',
         'trading_calendar.py': 'eb75fce7214df180ef33721cab6975256ff5cc49d68f2c1a1cb509ad3c6ad099'}

# 仅核对已发布的静态档案，禁止把新规则产生的计算结果签为旧实验。
CALIBRATION = {'engine': ('8d456b04433bc82f60699b7de838402d0bad4789fd71212003e4c3ba419b16ea', '07d09a068b0384423d50bfaf558fa50c78baeb6889688d50a6d73c8afd222fdf'),
               'price_math': ('b36123dc1ecaa61cab2367ac8b2b6a4ae4e2f260f1d802155a28c14d33c382fc', None),
               'historical_universe': ('1593bbd8eeb9f81665a59657402185ec1b2c789e28276e43de89cca80a5d6ee1', '7dcd5105fefeb49e58fc58df15cc2f362ea9e3a35bcaed3b4fd7fcb1b8417963'),
               'selection_report': ('8f4fda56206f0a97212efbfe51e69f2a5ef1cf88d4f73752ce22d8d0f512e4b6', '0bad7f028970b7dd4ebd563907bcc6190c6de14ff1978122a1d30fac65cd8df8')}


def frozen_intact():
    return all(sha256((HERE/"frozen"/name).read_bytes()).hexdigest() == digest
               for name,digest in FROZEN.items())


def daily_compatible(recorded,current,version):
    """锁定原信号、扫描器及交易日历依赖，只对登记过的旧版本启用。"""
    if tuple(map(int, version.split("."))) > (2,16,4) or recorded != DAILY:
        return False
    return frozen_intact() and all(current[k] == v for k,v in DAILY.items() if k != "engine.py")


def historical_inputs(actual, reader, *, paths=False):
    if reader not in ("historical_universe","selection_report"):
        return None
    prior = dict(actual)
    for name in ("engine","price_math",reader):
        key = f"zettaranc-research/scripts/{name}.py" if paths else name
        current, original = CALIBRATION[name]
        if prior.get(key) != current:
            return None
        if original is None:
            del prior[key]
        else:
            prior[key] = original
    return prior
