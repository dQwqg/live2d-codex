# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""只读检查图集里的离散色块。配合原始 layout 和 Core，区分图上存在与实际 UV 覆盖。"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

from audit import get_model, unique
from materials import need
from workspace import confined, load, save, sha


def components(mask):
    """8-connected components as horizontal runs, including diagonal contact."""
    parents = []
    runs = []

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    previous = []
    for y, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(row, prepend=False, append=False))
        current = []
        pos = 0
        for left, right in zip(edges[::2].tolist(), edges[1::2].tolist()):
            i = len(runs)
            runs.append((y, left, right))
            parents.append(i)
            current.append(i)
            while pos < len(previous) and runs[previous[pos]][2] < left:
                pos += 1
            j = pos
            while j < len(previous) and runs[previous[j]][1] <= right:
                a, b = root(i), root(previous[j])
                if a != b:
                    parents[max(a, b)] = min(a, b)
                j += 1
        previous = current
    groups = {}
    for i, run in enumerate(runs):
        groups.setdefault(root(i), []).append(run)
    return sorted(((sum(r - l for _, l, r in v), v) for v in groups.values()),
                  key=lambda item: -item[0])


def texel_centers(runs):
    x = np.concatenate([np.arange(l, r) for y, l, r in runs])
    y = np.repeat([y for y, _, _ in runs], [r - l for _, l, r in runs])
    return x, y


def inside(tri, x, y):
    """Point-in-triangle at texel centers, ignoring degenerate UVs. No raster is written."""
    ans = np.zeros(len(x), dtype=bool)
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    eps = 1.e-6
    for row in np.unique(y):
        line = row + 0.5
        rect = (lo[:, 1] <= line + eps) & (hi[:, 1] >= line - eps)
        t = tri[rect]
        if not len(t):
            continue
        a, b, c = t.transpose(1, 0, 2)
        u, v = b - a, c - a
        det = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        valid = np.abs(det) > 1.e-10
        if not np.any(valid):
            continue
        a, u, v, det = [k[valid] for k in (a, u, v, det)]
        which = np.flatnonzero(y == row)
        batch = max(1, 200000 // len(det))
        for pos in range(0, len(which), batch):
            indices = which[pos:pos + batch]
            dx = x[indices, None] + 0.5 - a[:, 0]
            dy = line - a[:, 1]
            s = (dx * v[:, 1] - dy * v[:, 0]) / det
            t = (dy * u[:, 0] - dx * u[:, 1]) / det
            ans[indices] = np.any((s >= -eps) & (t >= -eps) & (s + t <= 1 + eps), axis=1)
    return ans


def manifest(model, layout, core):
    p = get_model(model)
    ref = load(p)["FileReferences"]
    names = ref["Textures"]
    need(names and [r["file"] for r in layout["pages"]] == names, "layout 与模型图集页名或顺序不同")
    pages = [confined(p.parent, name) for name in names]
    moc = confined(p.parent, ref["Moc"])
    m = None
    if core:
        from core_probe import Model
        m = Model(moc)
    return pages, [sha(page) for page in pages], sha(moc), m


def parts(layout, textures, models):
    unique([e["id"] for e in layout["list"]], "图层 ID")
    need(layout["list"], "layout 没有图层")
    slots = {}
    for e in layout["list"]:
        key = e["id"]
        need(isinstance(key, str) and key, "图层 ID 缺失")
        need(len(e["uv"]) == 5 and all(type(v) is int for v in e["uv"]), "无效 uv " + key)
        x, y, w, h, page = e["uv"]
        need(0 <= page < len(textures), "页号越界 " + key)
        atlas = textures[page]
        H, W = atlas.shape[:2]
        need(0 <= x < x + w <= W and 0 <= y < y + h <= H, "原始图集矩形越界 " + key)
        need(e["px"] == [w, h], "px 与原始 uv 宽高不同 " + key)
        left, top, right, bottom = e["box"]
        need(all(math.isfinite(v) for v in e["box"]) and left < right and top < bottom,
             "请提供原始画布上的有效矩形 " + key)
        triangles = []
        for m in models:
            need(key in m.ids, "模型不含图层 " + key)
            i = m.ids.index(key)
            need(int(m.arrays["TextureIndices"][i]) == page, "模型图集页已变，请分开核查 " + key)
            uv = m.uv[i].astype(float) * [W, -H] + [-x, H - y]
            need(np.all(np.isfinite(uv)) and np.all(uv >= -0.02) and np.all(uv <= [w + 0.02, h + 0.02]),
                 "模型 UV 超出原始图集矩形，请用裁切前完整 layout 检查 " + key)
            triangles.append(uv[m.indices[i]])
        slots[key] = dict(group=e.get("group"), data=atlas[y:y+h, x:x+w], triangles=triangles,
                          start=(left, top), scale=((right - left) / w, (bottom - top) / h))
    return slots


def peers(slots, key, x, y, alpha, active):
    source = slots[key]
    sx, sy = source["scale"]
    lx, ly = source["start"]
    X, Y = lx + (x + 0.5) * sx, ly + (y + 0.5) * sy
    rgb = source["data"][y, x, :3].astype(np.int16)
    results = []
    for name, other in slots.items():
        if name == key:
            continue
        ax, ay = other["start"]
        dx, dy = other["scale"]
        j = np.floor((X - ax) / dx).astype(int)
        k = np.floor((Y - ay) / dy).astype(int)
        height, width = other["data"].shape[:2]
        valid = (j >= 0) & (k >= 0) & (j < width) & (k < height)
        if not valid.any():
            continue
        candidate = other["data"][k[valid], j[valid]]
        visible = candidate[:, 3] > alpha
        if not visible.any():
            continue
        matches = visible & (np.abs(candidate[:, :3] - rgb[valid]).max(axis=1) <= 3)
        cross = None
        if source["group"] and other["group"]:
            cross = source["group"] != other["group"]
        both = []
        for visible_in_source, tri in zip(active, other["triangles"]):
            visible_in_peer = inside(tri, j[valid], k[valid])
            both.append(int((visible & visible_in_source[valid] & visible_in_peer).sum()))
        results.append(dict(id=name, differentGroup=cross, overlap=int(visible.sum()),
                            similarRGB=int(matches.sum()),
                            bothCenters=both[0] if both else None,
                            candidateBothCenters=both[1] if len(both) == 2 else None))
    return sorted(results, key=lambda r: (-r["similarRGB"], -r["overlap"], r["id"]))


def scan(slots, alpha, minimum):
    records = []
    layers = []
    for name, part in slots.items():
        groups = components(part["data"][:, :, 3] > alpha)
        layers.append(dict(id=name, components=len(groups), largestPixels=groups[0][0] if groups else 0))
        for count, runs in groups[1:]:
            if count < minimum:
                continue
            x, y = texel_centers(runs)
            active = [inside(tri, x, y) for tri in part["triangles"]]
            covered = [int(mask.sum()) for mask in active]
            sx, sy = part["scale"]
            px, py = part["start"]
            rect = [px + sx * x.min(), py + sy * y.min(), px + sx * (x.max() + 1), py + sy * (y.max() + 1)]
            duplicates = peers(slots, name, x, y, alpha, active)
            records.append(dict(
                id=name, pixels=count, box=[round(float(k), 4) for k in rect],
                uvCenters=covered[0] if covered else None,
                candidateCenters=covered[1] if len(covered) == 2 else None,
                overlapCandidates=duplicates,
            ))
    records.sort(key=lambda r: (
        -max((p["similarRGB"] for p in r["overlapCandidates"] if p["differentGroup"]), default=0),
        -max((p["overlap"] for p in r["overlapCandidates"] if p["differentGroup"]), default=0),
        -r["pixels"], r["id"]))
    return layers, records


def inspect(model, layout_file, alpha=2, minimum=3, core=False, compare=None):
    need(0 <= alpha < 255 and minimum >= 1, "请检查 alpha 阈值 0..254 和最小面积")
    need(not compare or core, "--compare 需同时指定 --core")
    layout = load(Path(layout_file))
    paths, hashes, moc, m = manifest(model, layout, core)
    models = [m] if core else []
    after = None
    if compare:
        _, new_hashes, after, other = manifest(compare, layout, True)
        need(hashes == new_hashes, "两版图集不同，请用各自 layout 分开检查")
        models.append(other)
    arrays = []
    for path in paths:
        with Image.open(path) as im:
            need(im.format == "PNG" and im.mode == "RGBA", "需要包含透明度的 RGBA PNG 图集")
            arrays.append(np.asarray(im))
    slots = parts(layout, arrays, models)
    layers, groups = scan(slots, alpha, minimum)
    return dict(
        modelMoc=moc, candidateMoc=after, pages=hashes, layout=sha(layout_file), alphaGreaterThan=alpha,
        minPixels=minimum, connectivity=8, core=bool(core), layers=layers, pieces=groups,
        notInLayout=[sorted(set(a.ids) - set(slots)) for a in models],
        scope="原始矩形内按透明度找次大及更小连通区域。跨层按原画坐标对齐。"
              "UV 仅测像素中心，未模拟滤波、遮罩、遮挡、变形和最终可见性。请逐处看图，不自动删除。",
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", help="运行目录或入口 model3.json")
    p.add_argument("layout", help="原始排版 layout.json，含画布 box、完整 uv 和 pages")
    p.add_argument("--alpha", type=int, default=2, help="只看 alpha 大于此整数的像素")
    p.add_argument("--min-pixels", type=int, default=3, help="报告离散区域的最小面积，含端点")
    p.add_argument("--core", action="store_true", help="用已配置本机 Core 统计 UV 覆盖")
    p.add_argument("--compare", help="对照另一份使用同一套图集的运行模型")
    p.add_argument("--out", required=True, help="工作区中的新 JSON")
    a = p.parse_args()
    out = Path(a.out).resolve()
    for model in (a.model, a.compare):
        if model:
            need(not out.is_relative_to(get_model(model).parent), "报告应放在模型目录外")
    result = inspect(a.model, a.layout, a.alpha, a.min_pixels, a.core, a.compare)
    save(a.out, result)
    print(json.dumps(dict(layers=len(result["layers"]), pieces=len(result["pieces"]),
                          notInLayout=result["notInLayout"], core=result["core"]), ensure_ascii=False))
    print(result["scope"])


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, IndexError, ImportError, RuntimeError) as e:
        raise SystemExit("未通过 " + type(e).__name__ + " " + str(e))
