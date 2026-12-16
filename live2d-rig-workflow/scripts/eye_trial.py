# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""以本次角色的单眼拆件与实测睑缘为输入，构建可编译的局部开合、视线与遮罩试验。"""

import argparse
import csv
import math
from pathlib import Path

import numpy as np
from materials import need, putcsv
from rigdata import check, layout_info
from workspace import folder, save


def run(opt):
    need(0.2 <= opt.lid_thickness <= 1, "闭眼上睑厚度比例应在 0.2 至 1 内")
    atlas = layout_info(opt.packed)
    entries = {e["id"]: e for e in atlas["list"]}
    requested = [opt.white, opt.upper, opt.lower, *opt.iris]
    need(
        len(set(requested)) == len(requested) and set(entries) == set(requested),
        "练习图集只装入指定的一侧眼白、上睑、下睑、虹膜及其附属层，ID 不重复",
    )
    need(all(not e.get("hidden") for e in entries.values()), "请单独选取中性可见的眼睛拆件")
    need(
        all(not entries[k].get("mask") for k in requested[:3])
        and all(entries[k].get("mask") == opt.white for k in opt.iris),
        "眼白与上下睑不带遮罩，虹膜组应剪贴到同一眼白",
    )
    need(
        all(entries[k]["order"] > entries[opt.white]["order"] for k in requested[1:]), "眼白应在其余层后面"
    )
    need(
        min(entries[k]["order"] for k in [opt.lower, opt.upper])
        > max(entries[k]["order"] for k in opt.iris),
        "将上睑与下睑置于虹膜组前面",
    )
    dx, dy = opt.travel
    need(
        all(math.isfinite(n) and n > 0 for n in [dx, dy, *opt.canvas]),
        "请按统一设计坐标输入画布和正的视线行程",
    )
    with Path(opt.profile).open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        need(r.fieldnames == ["x", "top", "bottom", "closed"], "使用眼缘表头 x,top,bottom,closed")
        rows = [[float(row[k]) for k in r.fieldnames] for row in r]
    need(len(rows) >= 3, "至少填内外端点和中间的睑缘坐标")
    x, top, bottom, closed = np.asarray(rows).T
    need(np.isfinite(rows).all() and np.all(np.diff(x) > 0), "眼缘 x 应从画面左到右严格递增")
    need(
        np.all(bottom >= top) and np.max(bottom - top) > 0 and np.all((closed >= top) & (closed <= bottom)),
        "闭眼目标应位于上下睑之间",
    )
    white = entries[opt.white]["box"]
    need(
        white[0] <= x[0] < x[-1] <= white[2] and np.all(top >= white[1]) and np.all(bottom <= white[3]),
        "确认睑缘和眼白处于同一设计框内",
    )
    op = "ParamEye" + opt.side + "Open"
    ax = "ParamEyeBallX"
    ay = "ParamEyeBallY"
    opening = [0, 0.1, 0.25, 0.5, 0.75, 1]
    levels = [-1, 0, 1]

    def parameter(k, label, rng):
        return dict(id=k, label=label, group="单眼试验", range=rng)

    def frame(ids, pad):
        l, t, r, b = np.asarray([entries[k]["box"] for k in ids]).T
        return [float(l.min() - pad), float(t.min() - pad), float(r.max() + pad), float(b.max() + pad)]

    margin = max(dx, dy) + max(bottom - top) + 1.0
    eye = frame(requested, float(margin) * 2)
    pupil = frame(opt.iris, 0.5)
    gaze = dict(
        axes={ax: levels, ay: levels},
        cells={
            f"{i},{j}": [u * dx, -v * dy] * 9 for i, u in enumerate(levels) for j, v in enumerate(levels)
        },
    )
    spec = dict(
        name="单眼局部试验",
        canvas=opt.canvas,
        parameters=[
            parameter(op, "单眼开合", [0, 1, 1]),
            parameter(ax, "视线水平", [-1, 0, 1]),
            parameter(ay, "视线垂直", [-1, 0, 1]),
        ],
        warps=[
            dict(id="TrialSocket", label="眼区", parent=None, box=eye, grid=[3, 3], shape=None),
            dict(id="TrialGaze", label="视线", parent="TrialSocket", box=pupil, grid=[2, 2], shape=gaze),
        ],
        meshes=[],
    )
    for k, e in entries.items():
        follow = k in opt.iris
        nx, ny = (8, 8) if follow else (36, 6)
        opacity = None
        shape = None
        if k == opt.white or follow:
            opacity = dict(axes={op: [0, 0.05, 0.15, 1]}, cells={"0": 0, "1": 0.28, "2": 1, "3": 1})
        if k == opt.lower:
            opacity = dict(axes={op: [0, 0.10, 0.35, 1]}, cells={"0": 0, "1": 0.4, "2": 1, "3": 1})
        if not follow:
            l, t, r, b = e["box"]
            xx = np.linspace(l, r, nx + 1)
            edge = np.interp(xx, x, top if k == opt.upper else bottom)
            line = np.interp(xx, x, closed)
            # 曲线仍由读者量取，局部轻微平滑抑制栅格阶梯。
            line = np.convolve(np.pad(line, 2, mode="edge"), np.array([1, 4, 6, 4, 1]) / 16, mode="valid")
            samples = {}
            for i, value in enumerate(opening):
                moves = []
                for y in np.linspace(t, b, ny + 1):
                    if k == opt.white:
                        # 保留少量正面积。隐藏由透明度负责，避免闭合时三角形彻底退化。
                        offsets = (line - y) * (0.975 * (1 - value))
                    elif k == opt.upper:
                        # 围绕睑缘收薄线条，闭眼时保留睫毛轮廓。
                        shift = line - edge
                        shift = np.convolve(
                            np.pad(shift, 2, mode="edge"), np.array([1, 4, 6, 4, 1]) / 16, mode="valid"
                        )
                        offsets = (shift - (y - edge) * (1 - opt.lid_thickness)) * (1 - value)
                    else:
                        offsets = (line - edge) * (1 - value)
                    for shift in offsets:
                        moves.extend([0, float(shift)])
                samples[str(i)] = [] if value == 1 else moves
            shape = dict(axes={op: opening}, cells=samples)
        spec["meshes"].append(
            dict(
                id=k,
                parent="TrialGaze" if follow else "TrialSocket",
                grid=[nx, ny],
                shape=shape,
                opacity=opacity,
            )
        )
    check(opt.packed, spec)
    out = folder(opt.out)
    save(out / "eye.json", spec)
    putcsv(
        out / "keys.csv",
        [
            ["seconds", op, ax, ay],
            [0, 1, 0, 0],
            [0.5, 1, 0, 0],
            [0.62, 0, 0, 0],
            [0.70, 0, 0, 0],
            [0.87, 1, 0, 0],
            [1.5, 1, -0.7, 0.2],
            [2, 1, 0.7, -0.25],
            [2.3, 0.45, 0.7, -0.25],
            [2.7, 1, 0.7, -0.25],
            [3.25, 1, 0, 0],
            [4, 1, 0, 0],
        ],
    )
    print("局部练习已生成。闭眼弧线、眼角厚度、目光和眼白边界仍需看图复核。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("packed")
    p.add_argument("profile")
    p.add_argument("out")
    p.add_argument("--white", required=True)
    p.add_argument("--upper", required=True)
    p.add_argument("--lower", required=True)
    p.add_argument("--iris", nargs="+", required=True)
    p.add_argument("--side", required=True, choices=["L", "R"])
    p.add_argument("--travel", required=True, nargs=2, type=float)
    p.add_argument("--canvas", required=True, nargs=3, type=float)
    p.add_argument("--lid-thickness", type=float, default=0.62, help="闭眼时相对原上睑厚度")
    run(p.parse_args())
