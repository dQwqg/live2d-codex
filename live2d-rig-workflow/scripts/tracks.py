# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""将当前模型的等列关键点表变成非循环动作和逐帧预览表。全程不改模型。"""

import argparse
import csv
import math
from pathlib import Path

from audit import audit, get_model
from core_probe import Model
from materials import need
from workspace import confined, folder, load, save, sha


def slopes(x, y):
    spans = [b - a for a, b in zip(x, x[1:])]
    rates = [(b - a) / h for a, b, h in zip(y, y[1:], spans)]
    result = [0.0]
    for i in range(1, len(x) - 1):
        left, right = rates[i - 1 : i + 1]
        a, b = spans[i - 1 : i + 1]
        if left * right <= 0:
            result.append(0.0)
        else:
            p, q = 2 * b + a, b + 2 * a
            result.append((p + q) / (p / left + q / right))
    return [*result, 0.0]


def build(x, y):
    v = slopes(x, y)
    out = [x[0], y[0]]
    for i in range(len(x) - 1):
        h = (x[i + 1] - x[i]) / 3.0
        out.extend(
            [1, x[i] + h, y[i] + h * v[i], x[i + 1] - h, y[i + 1] - h * v[i + 1], x[i + 1], y[i + 1]]
        )
    return out


def at(curve, t, i):
    j = i * 7
    f = (t - curve[j]) / (curve[j + 7] - curve[j])
    a = 1 - f
    return (
        a * a * a * curve[j + 1]
        + 3 * a * a * f * curve[j + 4]
        + 3 * a * f * f * curve[j + 6]
        + f * f * f * curve[j + 8]
    )


def run(opt):
    model = get_model(opt.model)
    summary = audit(model)
    refs = load(model)["FileReferences"]
    m = Model(confined(model.parent, refs["Moc"]))
    reserved = set()
    if refs.get("Physics"):
        ph = load(confined(model.parent, refs["Physics"]))
        reserved = {o["Destination"]["Id"] for g in ph["PhysicsSettings"] for o in g["Output"]}
    with Path(opt.table).open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        fields = r.fieldnames or []
        need(
            len(fields) >= 2 and fields[0] == "seconds" and len(set(fields)) == len(fields),
            "表头为 seconds 加唯一参数名",
        )
        ids = fields[1:]
        need(
            all(k.startswith("Param") for k in ids) and set(ids) <= set(m.names),
            "列名应为模型中已定义的 Param 参数",
        )
        need(not reserved.intersection(ids), "关键点不可直接写物理输出 " + str(reserved.intersection(ids)))
        rows = []
        for num, d in enumerate(r, 2):
            need(None not in d and all(d.values()), "缺值或多列，行 " + str(num))
            row = {k: float(d[k]) for k in fields}
            need(all(math.isfinite(v) for v in row.values()), "非有限数值")
            for k in ids:
                j = m.index[k]
                need(
                    float(m.min[j]) - 1.0e-6 <= row[k] <= float(m.max[j]) + 1.0e-6,
                    "数值超出模型范围 " + k + " 行 " + str(num),
                )
            rows.append(row)
    x = [d["seconds"] for d in rows]
    need(len(x) >= 2 and x[0] == 0 and all(a < b for a, b in zip(x, x[1:])), "时间应从零开始，严格递增")
    need(1 <= opt.fps <= 240, "帧率范围为 1～240")
    n = round(x[-1] * opt.fps)
    need(n >= 1 and abs(n - x[-1] * opt.fps) < 1.0e-5, "总时长乘帧率应为整数")
    curves = []
    for k in ids:
        vals = [r[k] for r in rows]
        need(
            max(abs(vals[i] - float(m.rest[m.index[k]])) for i in [0, -1]) <= 1.0e-6,
            "首尾请回到默认值 " + k,
        )
        curves.append(dict(Target="Parameter", Id=k, Segments=build(x, vals)))
    segments = len(ids) * (len(rows) - 1)
    meta = dict(
        Duration=x[-1],
        Fps=float(opt.fps),
        Loop=False,
        AreBeziersRestricted=True,
        CurveCount=len(ids),
        TotalSegmentCount=segments,
        TotalPointCount=3 * segments + len(ids),
        UserDataCount=0,
        TotalUserDataSize=0,
    )
    out = folder(opt.out)
    save(out / "Test.motion3.json", dict(Version=3, Meta=meta, Curves=curves, UserData=[]))
    i = 0
    with (out / "preview.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(ids)
        for j in range(n):
            t = j / opt.fps
            while i + 1 < len(x) - 1 and t >= x[i + 1]:
                i += 1
            row = []
            for c in curves:
                v = at(c["Segments"], t, i)
                a, b = sorted([rows[i][c["Id"]], rows[i + 1][c["Id"]]])
                need(a - 1.0e-6 <= v <= b + 1.0e-6, "插值越界 " + c["Id"])
                row.append(v)
            writer.writerow(row)
    save(
        out / "track-info.json",
        dict(
            moc3=summary["moc3"],
            points=sha(opt.table),
            fps=opt.fps,
            frames=n,
            parameters=ids,
            note="轨迹不包含末端重复帧。Test.motion3.json 未安装。启用动作前请检查追踪、表情与热键冲突。",
        ),
    )
    print("动作曲线", len(curves), "时间", x[-1], "秒，预览", n, "帧")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("model")
    a.add_argument("table")
    a.add_argument("out")
    a.add_argument("--fps", type=int, default=60)
    run(a.parse_args())
