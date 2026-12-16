# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""从中性画布标记追踪转面时的下巴、领口和眼宽。只读模型，输出到新目录。"""
import argparse
import csv
import itertools
import re
from pathlib import Path

import numpy as np

from audit import get_model
from core_probe import Model
from materials import need
from workspace import confined, folder, load, save, sha

AXES = ("ParamAngleX", "ParamAngleY", "ParamAngleZ")
EYES = ("eye_a_outer", "eye_a_inner", "eye_b_inner", "eye_b_outer")
NECK = ("neck_a", "neck_b")


def bind_points(m, file, *, required=("chin", "collar"), groups=(NECK, EYES)):
    """在指定图层中选定中性三角形。共享边上取最靠内的一片，不做最近点吸附。"""
    result = {}
    scale = np.array([m.ppu, -m.ppu])
    with Path(file).open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        need(rows.fieldnames == ["point", "drawable", "x", "y"], "请用 turn-points.csv 的表头")
        seen = set()
        for i, r in enumerate(rows, 2):
            need(None not in r and None not in r.values(), f"第 {i} 行列数错误")
            name, part, x, y = (v.strip() for v in r.values())
            need(re.fullmatch(r"[a-z][a-z0-9_]*", name) and name not in seen, f"第 {i} 行标记名无效或重复")
            seen.add(name)
            if not (part or x or y):
                continue
            need(part in m.ids and x and y, "请补全图层和坐标 " + name)
            p = np.array([float(x), float(y)])
            need(np.isfinite(p).all(), "坐标非有限值 " + name)
            owner = m.ids.index(part)
            tri = (m.coords[owner] * scale + m.origin)[m.indices[owner]]
            edges = (tri[:, 1:] - tri[:, :1]).transpose(0, 2, 1)
            good = np.flatnonzero(np.abs(np.linalg.det(edges)) > 1e-10)
            need(len(good), "图层没有有效三角形 " + part)
            uv = np.linalg.solve(edges[good], (p - tri[good, 0])[..., None])[..., 0]
            w = np.column_stack([1 - uv.sum(axis=1), uv])
            k = int(np.argmax(w.min(axis=1)))
            need(w[k].min() >= -1e-6, "点在指定网格外，请核对画布坐标和图层 " + name)
            weights = np.maximum(0, w[k])
            result[name] = (owner, int(good[k]), weights / weights.sum())
    need(result, "请至少填写一个有效标记")
    need(set(required) <= result.keys(), "至少填写 " + ", ".join(required))
    for group in groups:
        count = len(result.keys() & set(group))
        need(count in (0, len(group)), "成组填写或整组留空 " + ", ".join(group))
    return result


def bind(m, file):
    return bind_points(m, file)


def positions(m, points):
    result = {}
    for name, (owner, k, w) in points.items():
        coords = m.coords[owner][m.indices[owner][k]]
        result[name] = (w @ coords) * [m.ppu, -m.ppu] + m.origin
        need(np.isfinite(result[name]).all(), "无效顶点 " + name)
    return result


def measures(q, neutral):
    def width(a, b):
        return float(np.linalg.norm(q[a] - q[b]))

    def dx(k):
        return float(q[k][0] - neutral[k][0])

    gap = float(q["collar"][1] - q["chin"][1])
    d = dict(gapY=gap, gapDelta=gap - float(neutral["collar"][1] - neutral["chin"][1]),
             chinVsCollarX=dx("chin") - dx("collar"))
    if NECK[0] in q:
        d["neckWidth"] = width(*NECK)
        d["neckVsCollarX"] = (dx(NECK[0]) + dx(NECK[1])) / 2 - dx("collar")
    if EYES[0] in q:
        for side, pair in (("A", EYES[:2]), ("B", EYES[2:])):
            w = width(*pair)
            base = float(np.linalg.norm(neutral[pair[0]] - neutral[pair[1]]))
            need(base > 1e-6, "中性眼角重合 " + side)
            d["eyeWidth" + side] = w
            d["eyeScale" + side] = w / base
        d["eyeScaleDiff"] = abs(d["eyeScaleA"] - d["eyeScaleB"])
        d["eyesVsChinX"] = sum(dx(k) for k in EYES) / 4 - dx("chin")
    for k in q:
        if k not in (*NECK, *EYES, "chin", "collar"):
            d[k + "VsChinX"] = dx(k) - dx("chin")
    return d


def levels(m, key, half):
    i = m.index[key]
    lo, mid, hi = (float(v[i]) for v in (m.min, m.rest, m.max))
    need(np.isfinite([lo, mid, hi]).all() and lo <= mid <= hi and lo < hi, "参数范围异常 " + key)
    values = [mid, *np.linspace(mid, lo, half + 1)[1:], *np.linspace(mid, hi, half + 1)[1:]]
    return list(dict.fromkeys(map(float, values)))


def table(path, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def blink_rows(m, pose):
    left, right = "ParamEyeLOpen", "ParamEyeROpen"
    for key in (left, right):
        need(key in m.index, "缺少标准开合轴 " + key)
        i = m.index[key]
        need(m.min[i] <= 0 and m.max[i] >= 1, "开合范围未覆盖 0 到 1，请单独标定 " + key)
    closing = [1, 0.65, 0.35, 0.23, 0.17, 0.12, 0.09, 0.065, 0.03, 0]
    rows = []
    for group in ("both", "left", "right"):
        for v in closing + closing[-2::-1]:
            rows.append({"group": group, **pose, left: 1 if group == "right" else v,
                         right: 1 if group == "left" else v})
    return rows


def run(arg):
    path = get_model(arg.model)
    moc = confined(path.parent, load(path)["FileReferences"]["Moc"])
    m = Model(moc)
    m.set({})
    axes = [k for k in AXES if k in m.index]
    need(axes, "需要至少一条标准 ParamAngleX、Y 或 Z 轴")
    points = bind(m, arg.points)
    neutral = positions(m, points)
    grids = [levels(m, k, 1 if k == AXES[2] else arg.half) for k in axes]
    rows, samples = [], []
    review = {}
    for i, values in enumerate(itertools.product(*grids)):
        pose = dict(zip(axes, values))
        m.set(pose)
        q = positions(m, points)
        d = measures(q, neutral)
        if not i:
            metrics = list(d)
        row = {"sample": i, **pose, **d}
        for name, xy in q.items():
            row[name + ".x"], row[name + ".y"] = map(float, xy)
        rows.append(row)
        samples.append(pose)
        if all(v in (g[0], min(g), max(g)) for g, v in zip(grids, values)):
            review[i] = ["neutral" if not i else "axis_or_corner"]
    summary = dict(mocSHA256=sha(moc), pointsSHA256=sha(Path(arg.points)), samples=len(rows),
                   axes=axes, neutral=samples[0], measures={})
    for key in metrics:
        bounds = {"neutral": rows[0][key]}
        for label, op in (("min", min), ("max", max)):
            i = op(range(len(rows)), key=lambda n: rows[n][key])
            bounds[label] = dict(value=rows[i][key], sample=i, pose=samples[i])
            if abs(rows[i][key] - rows[0][key]) > 1e-5:
                review.setdefault(i, []).append(key + "." + label)
        summary["measures"][key] = bounds
    blink = {}
    for j in dict.fromkeys(arg.blink_at):
        need(0 <= j < len(samples), "眨眼姿态编号超出采样范围 " + str(j))
        blink[j] = blink_rows(m, samples[j])
    summary["blinkSamples"] = list(blink)
    out = folder(arg.out)
    for j, trajectory in blink.items():
        table(out / f"blink-{j}.csv", trajectory)
    table(out / "turn.csv", rows)
    table(out / "review.csv", [{"sample": i, "reason": " ".join(why), **samples[i]} for i, why in review.items()])
    table(out / "anchors.csv", [
        dict(point=name, drawable=m.ids[j], triangle=k, w0=w[0], w1=w[1], w2=w[2])
        for name, (j, k, w) in points.items()
    ])
    save(out / "summary.json", summary)
    print(len(rows), "组姿态，优先复看", len(review), "帧。单位为模型画布像素。")
    for key in ("gapY", "neckWidth", "eyeScaleDiff"):
        if key in summary["measures"]:
            b = summary["measures"][key]
            print(key, "中性 %.4f，最小 %.4f，最大 %.4f" % (b["neutral"], b["min"]["value"], b["max"]["value"]))
    print("仅测静态几何。请读第 19 章，对照原画和实际渲染判断遮挡、运动与比例。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="含唯一 model3.json 的目录或具体入口")
    parser.add_argument("points", help="填写后的 turn-points.csv")
    parser.add_argument("out", help="项目工作区内不存在的输出目录")
    parser.add_argument("--blink-at", nargs="+", type=int, default=[], metavar="N",
                        help="在指定 sample 编号生成双眼和单眼开合表，0 为中性")
    parser.add_argument("--half", type=int, default=6, choices=range(1, 13), help="X、Y 默认值到每端的分段数")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, KeyError, np.linalg.LinAlgError) as e:
        parser.error(str(e))
