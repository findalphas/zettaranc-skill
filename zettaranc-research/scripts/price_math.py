"""按输入数值的十进制表示计算，比较前不按显示位数取整，也不扩宽边界。"""
from decimal import Decimal, localcontext
from fractions import Fraction


def decimal_value(value):
    """使用报价的十进制文本，避免把浮点存储误差带进乘法。"""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def price_product(*values):
    """供数值报告使用。保留各因子的有效位，最后再转为 JSON 数值。"""
    with localcontext() as ctx:
        ctx.prec = max(ctx.prec, 17 * len(values))
        result = Decimal(1)
        for value in values:
            result *= decimal_value(value)
        return float(result)


def per_share(income, shares, *factors):
    """先乘金额、倍数与汇率，最后除以股数。中间的展示 EPS 不参与计价。"""
    amount = Fraction(str(income))
    for factor in factors:
        amount *= Fraction(str(factor))
    return float(amount / Fraction(str(shares)))


def pct(value, base):
    """先算差额再除以基数，例如 11.33 相对 11 恰好为 3%。"""
    reference = decimal_value(base)
    return float((decimal_value(value) - reference) * 100 / reference)
