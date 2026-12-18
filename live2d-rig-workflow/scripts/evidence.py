# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""共用的离屏报告和逐帧实测表读取器，只读工作区文件。"""
import csv
import hashlib
import json
import math
import re
from pathlib import Path

from materials import need
from workspace import confined, load, sha


def fingerprint(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def report(root, full=False):
    root = Path(root)
    r = load(confined(root, "report.json"))
    need(isinstance(r, dict), "报告应为 JSON 对象")
    need(r.get("schema") == 2 and r.get("isVTSRecording") is False, "需要 v9 或更新的离屏 report.json")
    n = r["frames"]
    need(type(n) is int and n > 0, "帧数无效")
    need(len(r["resolution"]) == 2 and all(type(x) is int and x > 0 for x in r["resolution"]), "分辨率无效")
    need(isinstance(r["events"], list), "缺事件清单")
    need(r["fps"] is None or type(r["fps"]) is int and 1 <= r["fps"] <= 240, "帧率无效")
    need(r["samples"] and len(r["samples"]) <= n, "没有取样或帧数有误")
    need(isinstance(r["samples"], list), "取样清单类型有误")
    last = -1
    for s in r["samples"]:
        i = s["frame"]
        need(type(i) is int and last < i < n and s["file"] == f"frame-{i:05d}.png", "取样帧号或文件名无效")
        need(isinstance(s["requested"], dict) and all(type(v) in (int, float) and math.isfinite(v)
             for v in s["requested"].values()), "取样输入不是有限数")
        last = i
    if full:
        need(r["allFrames"] is True and len(r["samples"]) == n, "请重新导出完整无损序列")
    if r["allFrames"]:
        need(len(r["samples"]) == n, "报告宣称完整，但实际样本数量不同")
        need(fingerprint([s["requested"] for s in r["samples"]]) == r["inputSHA"], "实际请求与输入摘要不符")
    for k in ("actualSHA", "source", "inputSHA"):
        need(re.fullmatch(r"[a-fA-F0-9]{64}", r[k]), "摘要无效 " + k)
    need(sha(confined(root, "actual.csv")) == r["actualSHA"], "实际参数文件已更改")
    if "eventSHA" in r:
        need(fingerprint(r["events"]) == r["eventSHA"], "事件与导出时不一致")
    if "poseSHA" in r:
        need(fingerprint(r["samples"]) == r["poseSHA"], "取样清单与导出时不一致")
    return r


def actual(root, r):
    with confined(root, "actual.csv").open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.reader(fp, strict=True)
        names = next(reader, [])
        need(len(names) >= 2 and names[0] == "frame" and all(k.strip() == k and k for k in names),
             "实测表第一列必须是 frame，其余列填写参数 ID")
        need(len(names) == len(set(names)), "实测表参数列重复")
        if "parameterIDs" in r:
            need(isinstance(r["parameterIDs"], list) and len(r["parameterIDs"]) == len(names) - 1
                 and set(r["parameterIDs"]) == set(names[1:]), "实测表的参数与导出时不同")
        rows = []
        for i, line in enumerate(reader):
            need(len(line) == len(names), f"实测帧 {i} 的列数不符")
            need(line[0] == str(i), f"实测帧号错位，预期 {i}，读到 {line[0]}")
            row = {}
            for key, raw in zip(names[1:], line[1:]):
                try:
                    v = float(raw)
                except ValueError:
                    raise ValueError(f"实测帧 {i} 的 {key} 不是数值") from None
                need(math.isfinite(v), f"实测帧 {i} 的 {key} 不是有限数")
                row[key] = v
            rows.append(row)
    need(len(rows) == r["frames"], f"实测表应有 {r['frames']} 帧，实有 {len(rows)} 帧")
    return rows
