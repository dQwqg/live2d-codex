# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""对指定运行模型做确定性几何抽样。可以用实测 CSV 代替合成姿态。无画面、物理或表情播放引擎。"""

import argparse
import csv
import math
import random
from collections import Counter
from itertools import product
from pathlib import Path

import numpy as np
from audit import audit, get_model
from core_probe import Model
from materials import need
from pose_input import add_base, baseline, pose_rows
from workspace import confined, folder, load, save, sha


def normalized(m, key, t):
    i = m.index[key]
    mid = float(m.rest[i])
    lo = float(m.min[i])
    hi = float(m.max[i])
    return mid + t * ((hi - mid) if t >= 0 else (mid - lo))


def sequence(m, opt):
    base = baseline(m, opt)
    yield ("reference" if base else "default"), base
    if opt.csv:
        for pose, _ in pose_rows(m, opt.csv, base, continuous=getattr(opt, "continuous", False)):
            yield "csv", pose
        return
    for tag, values in synthetic(m, opt):
        if tag == "axis" and set(values) & base.keys():
            continue
        yield tag, {**values, **base}


def synthetic(m, opt):
    for k, i in m.index.items():
        for r in (m.min, m.max):
            yield "axis", {k: float(r[i])}
    dims = ["ParamAngleX", "ParamAngleY", "ParamAngleZ"]
    have = [k for k in dims if k in m.index]
    traits = ["ParamEyeLOpen", "ParamEyeROpen", "ParamMouthOpenY"]

    def fraction(key, t):
        j = m.index[key]
        return float(m.min[j]) + t * (float(m.max[j]) - float(m.min[j]))

    if have:
        outer = [-1 + i / 8 for i in range(17)] if opt.full else [-1, -0.5, 0, 0.5, 1]
        shapes = [
            (-1, 0, 1) if k == dims[2] else (outer[::2] if k == dims[1] and opt.full else outer)
            for k in have
        ]
        for pos in product(*shapes):
            note = {k: normalized(m, k, t) for k, t in zip(have, pos)}
            stages = [(1, 1, 0), (0.15, 0.25, 0.12), (0, 0, 0.32)] if set(m.names) & set(traits) else [None]
            for state in stages:
                d = note.copy()
                if state:
                    d.update({k: fraction(k, t) for k, t in zip(traits, state) if k in m.index})
                yield "head", d
    rng = random.Random(opt.seed)
    if set(m.names) & set(traits):
        for _ in range(192 if opt.full else 12):
            d = {k: normalized(m, k, rng.uniform(-1, 1)) for k in have}
            d.update({k: fraction(k, rng.random()) for k in traits if k in m.index})
            yield "face", d
    for label, number in [("interior", 2048 if opt.full else 32), ("boundary", 1024 if opt.full else 16)]:
        for _ in range(number):
            yield (
                label,
                {
                    k: fraction(k, rng.random() if label == "interior" else rng.choice([0, 1]))
                    for k in m.names
                },
            )


def load_points(m, file):
    if not file:
        return []
    out = {}
    with Path(file).open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        need(
            rd.fieldnames == ["point", "drawable", "triangle", "w0", "w1", "w2"], "锚点表头需与模板完全一致"
        )
        for row in rd:
            need(None not in row and None not in row.values(), "锚点表列数错误")
            name = row["point"].strip()
            need(name and name not in out, "锚点名为空或重名 " + name)
            owner = m.ids.index(row["drawable"])
            triangles = np.flatnonzero(m.owner == owner)
            k = int(row["triangle"])
            w = np.array([float(row[a]) for a in ("w0", "w1", "w2")])
            need(
                0 <= k < len(triangles)
                and np.isfinite(w).all()
                and np.min(w) >= 0
                and abs(sum(w) - 1) < 1.0e-6,
                "请核对三角形或重心权重 " + name,
            )
            out[name] = (m.tri[triangles[k]], w, owner)
    need(out, "锚点文件只有表头")
    return [(k, *v) for k, v in out.items()]


def run(opt):
    need(not getattr(opt,"continuous",False) or opt.csv, "--continuous 需要 --csv")
    model = get_model(opt.model)
    summary = audit(model)
    src = confined(model.parent, load(model)["FileReferences"]["Moc"])
    m = Model(src)
    pts = load_points(m, opt.anchors)
    ordered = getattr(opt, "render_order", False)
    need(not ordered or (pts and "RenderOrders" in m.orders), "--render-order 需要锚点表和支持渲染顺序的 Core")
    columns = ("x", "y", "opacity", "order") if ordered else ("x", "y", "opacity")
    target = folder(opt.out)
    count = Counter()
    bad = Counter()
    problems = 0
    lowest = None
    first = None
    with (target / "samples.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "sample",
                "test",
                "minRatio",
                "drawable",
                "invalidTriangles",
                *[k + "." + s for k, *_ in pts for s in columns],
            ]
        )
        for j, (label, d) in enumerate(sequence(m, opt)):
            count[label] += 1
            m.set(d)
            ratio = m.area() / m.refarea
            invalid = (ratio <= 0) | ~np.isfinite(ratio)
            k = int(np.argmin(np.where(np.isfinite(ratio), ratio, -np.inf)))
            v = float(ratio[k]) if np.isfinite(ratio[k]) else None
            part = m.ids[m.owner[k]]
            entry = dict(
                sample=j,
                kind=label,
                params=d,
                drawable=part,
                minRatio=v,
                triangle=int(np.sum(m.owner[:k] == m.owner[k])),
            )
            if lowest is None or (lowest["minRatio"] is not None and (v is None or v < lowest["minRatio"])):
                lowest = entry
            if invalid.any():
                if first is None:
                    first = entry
                problems += 1
                bad.update([m.ids[t] for t in m.owner[invalid]])
            samples = []
            if pts:
                flat = np.vstack(m.coords)
                for name, tri, w, owner in pts:
                    samples.extend([*(w @ flat[tri]), m.alphas[owner]])
                    if ordered:
                        samples.append(int(m.orders["RenderOrders"][owner]))
            writer.writerow([j, label, v, part, int(invalid.sum()), *samples])
    report = dict(
        moc3=summary["moc3"],
        reference=baseline(m, opt),
        continuous=getattr(opt,"continuous",False),
        renderOrder=ordered,
        sampleSha256=sha(target / "samples.csv"),
        anchorUnits="Core model units, y up",
        coreConsistency=m.consistent,
        seed=None if opt.csv else opt.seed,
        csvSha256=sha(opt.csv) if opt.csv else None,
        pointsSha256=sha(opt.anchors) if opt.anchors else None,
        parameters=m.np,
        drawables=m.nd,
        vertices=m.total_v,
        triangles=len(m.tri),
        total=sum(count.values()),
        perCategory=dict(count),
        invalidPoses=problems,
        invalidTriangleOccurrences=dict(bad),
        minimum=lowest,
        firstInvalid=first,
        staticWarnings=summary["warnings"],
        note="坐标为 Core 原生单位。合成测试可产生日常追踪不会到达的组合。无物理积分及画面验收。",
    )
    save(target / "stress.json", report)
    print(
        "Core 采样",
        dict(count),
        "总计",
        sum(count.values()),
        "异常姿势",
        problems,
        "最低面积比",
        lowest["minRatio"],
    )
    if problems:
        raise SystemExit("存在翻转、坍缩或非有限坐标。定位详见 stress.json")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("model")
    a.add_argument("out")
    g = a.add_mutually_exclusive_group()
    g.add_argument("--full", action="store_true")
    g.add_argument("--csv")
    a.add_argument("--continuous", action="store_true", help="用连续动作 CSV 时检查 frame 列，不允许跳帧或重复")
    a.add_argument("--seed", type=int, default=1307)
    a.add_argument("--render-order", action="store_true", help="一并记录锚点所属网格每帧的实际渲染顺序")
    a.add_argument("--anchors", help="可选重心跟踪点表")
    add_base(a)
    run(a.parse_args())
