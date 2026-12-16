"""按编号或关键词离线查资料页正文，不读取个人资料，也不改变历史索引。"""
import argparse
import hashlib
import html
import re

from lookup import data, date, load, norm


def read(key, item):
    target = item["path"]
    if not re.fullmatch(r"(?:notes/[0-9]{8}|originals/[WCKR][0-9]{3})\.md", target):
        raise ValueError("原文路径无效")
    path = data / target
    if path.resolve() != path:
        raise ValueError("原文不能指向其他目录")
    page = path.read_text(encoding="utf8")
    mark = f'<a id="src-{key}"></a>'
    if page.count(mark) != 1:
        raise ValueError("原文定位失败 " + key)
    raw = mark + page.split(mark)[1].split('\n<a id="src-', 1)[0].rstrip()
    if item["status"] == "missing":
        raise ValueError(key + " 仅有来源记录，未取得正文")
    if hashlib.sha256(raw.encode()).hexdigest() != item["sha256"]:
        raise ValueError("原文摘要校验失败 " + key)
    return "\n".join(html.unescape(re.sub(r'\\([\\*_\[\]~|#\x60])', r'\1', line[3:]))
                     for line in raw.splitlines() if line.startswith("> 　"))


def eligible(item, end):
    return not end or bool(item["date"] and item["date"] <= end)


def search(catalog, text, end=None):
    query = norm(text)
    for key, item in catalog.items():
        if not eligible(item, end) or item["status"] == "missing":
            continue
        for line in [item["title"], *read(key, item).splitlines()]:
            if query in norm(line):
                yield key, line
                break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key", nargs="?", help="来源编号，如 W295")
    parser.add_argument("--search", help="检索正文与标题")
    parser.add_argument("--end", type=date, help="最晚资料日 YYYYMMDD，排除未核日期")
    parser.add_argument("--limit", type=int, default=10, help="最多显示的检索条数")
    a = parser.parse_args()
    if bool(a.key) == bool(a.search and a.search.strip()) or a.limit < 1:
        parser.error("请选择一个来源编号或 --search 关键词，并指定正数条数")
    labels = {"text": "正文", "excerpt": "仅短摘", "missing": "缺原文"}
    catalog = load("originals.json")
    try:
        if a.key:
            key = a.key.upper()
            item = catalog.get(key)
            if not item or not eligible(item, a.end):
                parser.error("编号不存在、资料日晚于截止日或日期未核")
            print(key, item["date"] or "日期未核", labels[item["status"]], item["title"])
            print(item["path"] + "#src-" + key, item["url"])
            print(read(key, item))
            return
        count = 0
        for key, line in search(catalog, a.search, a.end):
            item = catalog[key]
            print(key, item["date"] or "日期未核", labels[item["status"]], item["title"],
                  item["path"] + "#src-" + key)
            print("  " + line[:180])
            count += 1
            if count == a.limit:
                break
        print("显示来源数", count)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
