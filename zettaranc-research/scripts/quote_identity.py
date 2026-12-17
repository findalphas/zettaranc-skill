"""单证券行情的身份核对。无身份列的旧文件仍须由使用者确认来源。"""
import csv
from datetime import date
from io import StringIO
import re


_FIELDS = {"symbol", "ticker", "code", "security_code", "stock_code", "ts_code",
           "证券代码", "股票代码", "代码"}


def check_columns(header):
    """返回原始身份列名。大小写与首尾空格不同也不能重复定义同一列。"""
    if not header or any(not isinstance(k, str) or not k.strip() for k in header):
        raise ValueError("请提供完整日线表头")
    names = [k.strip().lower() for k in header]
    if len(names) != len(set(names)):
        raise ValueError("日线表头存在重名列，请核对证券代码和各列")
    return {k for k in header if k.strip().lower() in _FIELDS}


def _normalized(value, expected):
    if not isinstance(value, str) or not value.strip() or not value.strip().isascii():
        return ""
    code = value.strip().upper()
    if code.endswith(".SS"):
        code = code[:-2] + "SH"
    if expected.endswith(".HK") and re.fullmatch(r"[0-9]{1,5}(?:\.HK)?", code):
        return str(int(code.removesuffix(".HK"))).zfill(4) + ".HK"
    if expected.endswith(".US"):
        short = code.removesuffix(".US")
        if re.fullmatch(r"[A-Z][A-Z0-9]{0,8}\.[A-Z]", short):
            return short.replace(".", "-") + ".US"
    return code


def check_symbol(row, expected, line=None):
    """每个已声明的身份字段都要核对，裸代码只匹配表单所选证券的代码部分。"""
    location = f"第 {line} 行" if line is not None else ""
    if None in row:
        raise ValueError(f"文件内{location}列数超出表头，请核对证券代码")
    for key in check_columns(row):
        if not isinstance(expected, str) or not expected.strip():
            raise ValueError("提供带身份的日线时须填写证券代码")
        actual = _normalized(row[key], expected)
        if not actual or actual not in {expected, expected.rsplit(".", 1)[0]}:
            raise ValueError(f"文件内{location}证券代码与所填代码不符或缺失，请核对 {expected}")


def check_csv(raw, expected, end, basis=None):
    """只比对截止日可使用的行。单文件多角色调用方须分别传入已规范化的代码。"""
    try:
        reader = csv.DictReader(StringIO(raw.lstrip("\ufeff")), strict=True)
        fields = check_columns(reader.fieldnames)
        if not {"date","open","high","low","close","volume"} <= set(reader.fieldnames):
            raise ValueError("请提供 date,open,high,low,close,volume 且列名唯一")
        for row in reader:
            if date.fromisoformat(row["date"]) > end:
                continue
            if fields or None in row:
                check_symbol(row, expected, reader.line_num)
            # 研究日线只表达有成交的价格。拒绝将停牌标记价当有效收盘。
            meta = {k.strip().lower(): (v or "").strip().lower() for k,v in row.items()
                    if k.strip().lower() in {"basis","flag","close_flag"}}
            declared = meta.get("basis")
            if declared:
                if declared not in {"raw","split","qfq","total"}:
                    raise ValueError(f"文件内第 {reader.line_num} 行复权口径无法识别")
                if basis and declared != basis:
                    raise ValueError(f"文件内第 {reader.line_num} 行复权口径与所选口径或前文不符")
                basis = declared
            for column in ("flag","close_flag"):
                status = meta.get(column)
                if status == "halt":
                    raise ValueError(f"文件内第 {reader.line_num} 行停牌，不能作为完整研究日线")
                if status and status not in ("open","limit_up","limit_down"):
                    raise ValueError(f"文件内第 {reader.line_num} 行交易状态无法识别")
        return basis
    except (TypeError, csv.Error) as exc:
        raise ValueError("日线 CSV 有误，请核对日期、列数与引号") from exc
