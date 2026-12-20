# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""参数表与服装基准的统一解析。只需标准库。"""
import csv
import math
from pathlib import Path


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def add_base(parser):
    parser.add_argument("--base", action="append", default=[], metavar="ID=VALUE",
                        help="可重复。采样前固定服装或姿势。CSV 同名列须与之相同")


def checked(m, key, raw, label):
    need(key in m.index, label + " 参数不存在 " + key)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(label + " 参数为空或不是数字 " + key) from None
    i = m.index[key]
    need(math.isfinite(value) and m.min[i] - 1.e-6 <= value <= m.max[i] + 1.e-6,
         label + " 数值非有限或超界 " + key)
    return value


def baseline(m, opt):
    base = {}
    for item in getattr(opt, "base", []) or []:
        k, sep, v = item.partition("=")
        k = k.strip()
        need(k and sep and k not in base, "基准参数格式错误或重复 " + item)
        base[k] = checked(m, k, v, "基准")
    return base


def pose_rows(m, csv_path, base, *, continuous=False):
    with Path(csv_path).open(encoding="utf-8-sig", newline="") as src:
        reader = csv.DictReader(src)
        fields = reader.fieldnames or []
        keys = [k for k in fields if k.startswith("Param") or k in m.index]
        need(keys and len(fields) == len(set(fields)) and set(keys) <= set(m.names)
             and all(k and k == k.strip() for k in fields), "CSV 列须唯一，参数名须存在且不带空格")
        if continuous:
            need("frame" in fields and "frame" not in keys, "连续采样需有 frame 帧号列")
        total = 0
        last = None
        for i, row in enumerate(reader, 2):
            label = "CSV 第 %d 行" % i
            need(None not in row and None not in row.values(), label + " 列数不符")
            if continuous and "frame" in fields and "frame" not in keys:
                text = row["frame"]
                need(text.isascii() and text.isdigit(), label + " 帧号必须为非负整数")
                frame = int(text)
                need(last is None or frame == last + 1, label + " 帧号重复或跳变")
                last = frame
            d = {k: checked(m, k, row[k], label) for k in keys}
            for k in d.keys() & base.keys():
                need(abs(d[k] - base[k]) <= 1.e-6, label + " 与 --base 冲突 " + k)
            yield {**d, **base}, row
            total += 1
        need(total, "CSV 无逐帧数据")
