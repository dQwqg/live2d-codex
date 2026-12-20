# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""以接缝的中性重叠区为基准，分别量测两个网格上同一点的位移。仅写入新目录。"""
import argparse
import csv
from pathlib import Path
import numpy as np
from audit import get_model
from contact import Coverage
from core_probe import Model
from materials import need
from pose_input import add_base, baseline
from stress import sequence
from turn_check import positions
from workspace import confined, folder, load, save, sha


def locate(m, i, p):
    s = np.array([m.ppu, -m.ppu])
    tri = (m.coords[i] * s + m.origin)[m.indices[i]]
    a = (tri[:, 1:] - tri[:, :1]).transpose(0, 2, 1)
    valid = np.flatnonzero(np.abs(np.linalg.det(a)) > 1e-10)
    need(len(valid), "中性网格无有效三角形")
    uv = np.linalg.solve(a[valid], (p - tri[valid, 0])[..., None])[..., 0]
    w = np.column_stack((1 - uv.sum(1), uv))
    k = int(np.argmax(w.min(axis=1)))
    need(w[k].min() >= -1e-5, "标记超出网格")
    return i, int(valid[k]), w[k]


def pick(cov, a, b, name):
    ia, ib = cov.ids[a], cov.ids[b]
    x, y = cov.xy(ia), cov.xy(ib)
    lo = np.floor(np.maximum(x.min(0), y.min(0))).astype(int)
    hi = np.ceil(np.minimum(x.max(0), y.max(0))).astype(int)
    need((hi > lo).all() and np.prod(hi - lo) <= 8000000, name + " 没有交集或面积超限")
    rect = (*lo, *hi)
    alpha = np.minimum(cov.raster(ia, rect, set()), cov.raster(ib, rect, set()))
    q = np.argwhere(alpha >= cov.options.threshold)[:, ::-1]
    need(len(q) >= 3, name + " 可见重叠不足，请核对两层和遮挡底图，换装后用 --base 指定服装或姿势")
    # 取沿重叠区域主轴分布的三个实心像素，避免把形心放进镂空处。
    centered = q - q.mean(axis=0)
    direction = np.linalg.eigh(centered.T @ centered)[1][:, -1]
    if direction[np.argmax(np.abs(direction))] < 0:
        direction *= -1
    ordered = q[np.argsort(centered @ direction, kind="stable")]
    for k in (0.12, 0.50, 0.88):
        p = (ordered[round((len(q) - 1) * k)] + lo + .5) / cov.mult
        yield p, locate(cov.m, ia, p), locate(cov.m, ib, p)


def run(opt):
    need(0 < opt.threshold <= 1, "Alpha 阈值范围为大于 0 且不超过 1")
    path = get_model(opt.model)
    ref = load(path)["FileReferences"]
    moc = confined(path.parent, ref["Moc"])
    m = Model(moc)
    reference = baseline(m, opt)
    poses = list(sequence(m, opt))
    need(len(poses) > 1, "需要至少一行测试输入")
    m.set(reference)
    opt.scale, opt.samples = 1, 1
    cov = Coverage(m, path.parent, ref, opt)
    points, samples, names = {}, [], set()
    with Path(opt.pairs).open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        need(r.fieldnames == ["pair", "a", "b"], "接触表头应为 pair,a,b")
        for row in r:
            need(None not in row and None not in row.values(), "接触表列数错误")
            name, a, b = (v.strip() for v in row.values())
            need(name and name not in names and a != b and {a, b} <= set(m.ids), "配对无效 " + name)
            names.add(name)
            for j, (p, u, v) in enumerate(pick(cov, a, b, name)):
                points[f"{name}/{j}/0"], points[f"{name}/{j}/1"] = u, v
                samples.append((name, j, a, b, *p))
    need(samples, "请填写配对")
    out = folder(opt.out)
    neutral = positions(m, points)
    peaks, inactive = {}, {}
    with (out / "anchors.csv").open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pair", "point", "a", "b", "x", "y"])
        w.writerows(samples)
    with (out / "drift.csv").open("x", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sample", "pair", "point", "dx", "dy", "driftPx"])
        for frame, (_, pose) in enumerate(poses):
            m.set(pose)
            now = positions(m, points)
            for name, j, layer_a, layer_b, *_ in samples:
                alpha = min(float(m.alphas[cov.ids[k]]) for k in (layer_a, layer_b))
                if alpha < opt.threshold:
                    if not j:
                        inactive.setdefault(name, []).append(frame)
                    w.writerow([frame, name, j, "", "", ""])
                    continue
                a, b = f"{name}/{j}/0", f"{name}/{j}/1"
                delta = (now[a] - neutral[a]) - (now[b] - neutral[b])
                drift = float(np.linalg.norm(delta))
                w.writerow([frame, name, j, *delta, drift])
                if name not in peaks or drift > peaks[name]["driftPx"]:
                    peaks[name] = dict(sample=frame, point=j, driftPx=drift)
    save(out / "summary.json", dict(moc3=sha(moc), csv=sha(opt.csv), pairs=sha(opt.pairs),
        textures={key: sha(confined(path.parent, key)) for key in ref["Textures"]},
        poses=len(poses), threshold=opt.threshold, maximum=peaks,
        reference=reference, inactive=inactive, units="document pixels",
        measuredFrames={k:len(poses)-1-len(inactive.get(k, [])) for k in sorted(names)},
        note="第 0 项为所选基准，其余从输入第 1 行开始。淡出或隐藏的配对记为空值。每处仅抽三点，结果包含有意滑动。另看轮廓、露底、遮挡和反向时的实际渲染。"))
    empty = [k for k, v in inactive.items() if len(v) == len(poses) - 1]
    need(not empty, "所有测试帧均不可测 " + ", ".join(empty))
    print(len(poses), "个姿势", len(peaks), "对图层", len(samples), "个标记")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("pairs")
    p.add_argument("out")
    p.add_argument("--csv", required=True)
    p.add_argument("--threshold", type=float, default=.72)
    add_base(p)
    run(p.parse_args())
