# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""用 Core 变形后的三角形和图集真实 Alpha 估算两个部件的接触面积。可选检查指定标记的前景遮挡。支持单源正向剪贴。"""

import argparse
import csv
import math
from pathlib import Path

import numpy as np
from audit import audit, get_model
from core_probe import Model
from materials import need
from PIL import Image
from pose_input import add_base, baseline
from stress import sequence
from workspace import confined, folder, load, save, sha


def bilinear(tex, uv):
    h, w = tex.shape
    x = np.clip(uv[:, 0] * w - 0.5, 0, w - 1)
    y = np.clip((1 - uv[:, 1]) * h - 0.5, 0, h - 1)
    # 在像素中心附近消去 float32 顶点舍入引起的约千分之一个纹素以内误差。
    x = np.where(np.abs(x - np.rint(x)) < 0.00025, np.rint(x), x)
    y = np.where(np.abs(y - np.rint(y)) < 0.00025, np.rint(y), y)
    a = x.astype(int)
    b = y.astype(int)
    c = np.minimum(a + 1, w - 1)
    d = np.minimum(b + 1, h - 1)
    fx = x - a
    fy = y - b
    return (
        (1 - fy) * ((1 - fx) * tex[b, a] + fx * tex[b, c]) + fy * ((1 - fx) * tex[d, a] + fx * tex[d, c])
    ) / 255.0


class Coverage:
    def __init__(self, m, root, refs, options):
        self.m = m
        self.tex = {}
        self.root = root
        self.refs = refs
        self.options = options
        self.mult = options.samples / options.scale
        self.pages = {}
        self.ids = {key: i for i, key in enumerate(m.ids)}

    def page(self, i):
        idx = int(self.m.arrays["TextureIndices"][i])
        if idx not in self.pages:
            need(0 <= idx < len(self.refs["Textures"]), "纹理页超出范围")
            with Image.open(confined(self.root, self.refs["Textures"][idx])) as img:
                need(img.mode == "RGBA", "当前工具只读 RGBA 图集")
                self.pages[idx] = np.array(img.getchannel("A"), dtype=np.uint8)
        return self.pages[idx]

    def xy(self, i):
        return (self.m.coords[i].astype(float) * [self.m.ppu, -self.m.ppu] + self.m.origin) * self.mult

    def raster(self, i, rect, visited):
        m = self.m
        need(i not in visited, "遮罩成环")
        name = m.ids[i]
        masks = m.maskmap[name]
        need(len(masks) <= 1 and int(m.flags[i]) & 11 == 0, "只对普通混合、单个正向遮罩进行测量 " + name)
        left, top, right, base = rect
        mat = np.zeros((base - top, right - left), dtype=np.float32)
        texture = self.page(i)
        uv = m.uv[i]
        tri = m.indices[i]
        xy = self.xy(i)
        triangles = xy[tri]
        mins = np.floor(triangles.min(axis=1)).astype(int)
        maxs = np.ceil(triangles.max(axis=1)).astype(int)
        keep = (mins[:, 0] < right) & (maxs[:, 0] > left) & (mins[:, 1] < base) & (maxs[:, 1] > top)
        for j in np.flatnonzero(keep):
            xl, yt = np.maximum(mins[j], [left, top])
            xh, yb = np.minimum(maxs[j], [right, base])
            if xh <= xl or yb <= yt:
                continue
            a, b, c = triangles[j]
            u, v = b - a, c - a
            det = u[0] * v[1] - u[1] * v[0]
            need(math.isfinite(det) and abs(det) > 1e-12, "三角形坍缩 " + name)
            X = np.arange(xl, xh)[None, :] + 0.5 - a[0]
            Y = np.arange(yt, yb)[:, None] + 0.5 - a[1]
            s = (X * v[1] - Y * v[0]) / det
            t = (Y * u[0] - X * u[1]) / det
            take = (s >= -1e-8) & (t >= -1e-8) & (s + t <= 1.00000001)
            if not np.any(take):
                continue
            pa, pb, pc = uv[tri[j]]
            pos = pa + s[take, None] * (pb - pa) + t[take, None] * (pc - pa)
            view = mat[yt - top : yb - top, xl - left : xh - left]
            view[take] = np.maximum(view[take], bilinear(texture, pos))
        if masks:
            mat *= self.raster(self.ids[masks[0]], rect, visited | {i})
        mat *= float(m.alphas[i])
        return mat

    def area(self, keyA, keyB):
        a, b = self.ids[keyA], self.ids[keyB]
        A = self.xy(a)
        B = self.xy(b)
        lo = np.floor(np.maximum(A.min(0), B.min(0))).astype(int)
        hi = np.ceil(np.minimum(A.max(0), B.max(0))).astype(int)
        width, height = hi - lo
        if min(width, height) <= 0:
            return 0.0
        need(int(width) * int(height) <= 8_000_000, "重叠计算区过大，请降低 samples 或核对文档倍率")
        rect = tuple([*lo, *hi])
        passed = self.raster(a, rect, set()) >= self.options.threshold
        passed &= self.raster(b, rect, set()) >= self.options.threshold
        return float(np.count_nonzero(passed)) / self.options.samples**2



def weights_at(points, triangles, target):
    """返回覆盖该点的三角形及重心坐标。可用于图集 UV 和变形后的画布。"""
    a, b, c = points[triangles].transpose(1, 0, 2)
    x, y = (target - a).T
    u, v = (b - a).T
    s, t = (c - a).T
    d = u * t - v * s
    live = np.abs(d) > 1.e-12
    w1 = np.divide(x * t - y * s, d, out=np.zeros_like(d), where=live)
    w2 = np.divide(u * y - v * x, d, out=np.zeros_like(d), where=live)
    w = np.c_[1. - w1 - w2, w1, w2]
    hits = live & (w.min(axis=1) >= -1.e-7)
    return triangles[hits], w[hits]


def checked_layer(cov, i, seen):
    m = cov.m
    name = m.ids[i]
    need(i not in seen, "遮罩成环 " + name)
    masks = m.maskmap[name]
    need(len(masks) <= 1 and int(m.flags[i]) & 11 == 0, "仅支持普通混合与单个正向遮罩 " + name)
    if masks:
        checked_layer(cov, cov.ids[masks[0]], seen | {i})


def finish_alpha(cov, i, point, ink):
    m = cov.m
    a = float(m.alphas[i])
    need(math.isfinite(a) and -1.e-6 <= a <= 1.000001, "图层透明度异常 " + m.ids[i])
    masks = m.maskmap[m.ids[i]]
    if masks:
        a *= alpha_at(cov, cov.ids[masks[0]], point)
    return float(ink) * min(1., max(0., a))


def alpha_at(cov, i, point):
    m = cov.m
    tri, w = weights_at(cov.xy(i), m.indices[i], point)
    if not len(tri):
        return 0.
    uv = np.einsum("nk,nkd->nd", w, m.uv[i][tri])
    need(np.isfinite(uv).all(), "UV 非有限")
    return finish_alpha(cov, i, point, np.max(bilinear(cov.page(i), uv)))


def exposure_points(cov, plan):
    need(isinstance(plan, list) and plan, "可见性检查需要非空的标记数组")
    result = {}
    for item in plan:
        need(isinstance(item, dict) and set(item) == {"name", "layer", "atlas", "blockers", "minVisible"},
             "标记必须包含 name、layer、atlas、blockers、minVisible")
        name, layer, loc, front, limit = (item[k] for k in ("name", "layer", "atlas", "blockers", "minVisible"))
        need(isinstance(name, str) and name.strip() == name and name and name not in result, "标记空白或重复")
        need(isinstance(layer, str) and layer in cov.ids, "目标层不存在 " + name)
        need(isinstance(front, list) and front and all(isinstance(v, str) and v in cov.ids for v in front)
             and layer not in front and len(set(front)) == len(front), "候选遮挡层缺失、重复或包含自身 " + name)
        need(type(limit) in (int, float) and 0 < limit <= 1, "可见比例须在 (0,1] 内 " + name)
        i = cov.ids[layer]
        obstacles = [cov.ids[k] for k in front]
        for idx in [i, *obstacles]:
            checked_layer(cov, idx, set())
        tex = cov.page(i)
        h, w = tex.shape
        need(isinstance(loc, list) and len(loc) == 2 and all(type(x) in (int, float) for x in loc)
             and 0 <= loc[0] <= w-1 and 0 <= loc[1] <= h-1, "图集坐标超出范围 " + name)
        uv = np.array([(loc[0]+.5)/w, 1.-(loc[1]+.5)/h])
        tri, weights = weights_at(cov.m.uv[i].astype(float), cov.m.indices[i], uv)
        need(len(tri) == 1, "坐标落在网格外、UV 重叠区或公共边上，请向内挪动 " + name)
        ink = float(bilinear(tex, uv[None, :])[0])
        need(ink > 0, "标记落在透明底上 " + name)
        result[name] = (i, tri[0], weights[0], ink, obstacles, limit)
    return result


def exposure(opt, cov, report):
    """跟踪应当露出的指尖或扣件，只对计划列出的前景层估计可见比例。"""
    m = cov.m
    need("RenderOrders" in m.orders, "当前 Core 无法读取实时渲染顺序")
    order = m.orders["RenderOrders"]
    plan = load(opt.pairs)
    points = exposure_points(cov, plan)
    ref = baseline(m, opt)
    cases = sequence(m, opt) if opt.csv else iter([("reference", ref)])
    if opt.csv:
        next(cases)  # 专查指定片段，隐藏手型的默认姿势不计入片段。
    out = folder(opt.out)
    warnings, worst, count = [], {}, 0
    with (out / "exposure.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["sample", "point", "x", "y", "sourceAlpha", "visibleRatio", "front", "issue"])
        for j, (_, inputs) in enumerate(cases, int(bool(opt.csv))):
            m.set(inputs)
            count += 1
            need(not m.inverted(), "几何异常，先对同一输入执行 stress.py")
            for name, (i, tri, weights, ink, obstacles, limit) in points.items():
                point = weights @ cov.xy(i)[tri]
                need(np.isfinite(point).all(), "标记投影异常 " + name)
                alpha = finish_alpha(cov, i, point, ink)
                left, hits = 1., []
                for b in obstacles:
                    if order[b] < order[i] or m.alphas[b] <= 0:
                        continue
                    a = alpha_at(cov, b, point)
                    if a > 0:
                        need(order[b] != order[i], "前后层次无法区分 " + name)
                        left *= 1. - a
                        hits.append(m.ids[b])
                issue = "source-faint" if alpha < opt.threshold else ("blocked" if left < limit else "")
                if issue:
                    warnings.append([j, name, issue])
                if name not in worst or left < worst[name]["ratio"]:
                    worst[name] = dict(sample=j, ratio=left, sourceAlpha=alpha, front=hits)
                writer.writerow([j, name, *(point / cov.mult), alpha, left, "|".join(hits), issue])
    save(out / "summary.json", dict(moc3=report["moc3"], mode="exposure", plan=plan, poses=count,
         points=len(points), samples=count*len(points), issues=warnings, minimum=worst,
         reference=ref, threshold=opt.threshold, planSha256=sha(opt.pairs),
         csvSha256=sha(opt.csv) if opt.csv else None, measuredPass=not warnings,
         textures={k: sha(confined(cov.root, k)) for k in cov.refs["Textures"]},
         note="画布坐标单位为文档像素。只检查列入计划的点和遮挡层，不覆盖网格自遮挡、其他图层或真实视口。"))
    print("指定点检查", count, "组姿势", len(points), "个点", len(warnings), "项待复核")
    if warnings:
        raise SystemExit("可见性异常，详见 exposure.csv 和 summary.json")


def run(opt):
    need(
        0 < opt.threshold <= 1 and 1 <= opt.samples <= 8 and math.isfinite(opt.scale) and opt.scale > 0,
        "采样、阈值或缩放无效",
    )
    model = get_model(opt.model)
    report = audit(model)
    ref = load(model)["FileReferences"]
    m = Model(confined(model.parent, ref["Moc"]))
    cov = Coverage(m, model.parent, ref, opt)
    if getattr(opt, "exposure", False):
        return exposure(opt, cov, report)
    with Path(opt.pairs).open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        need(r.fieldnames == ["pair", "a", "b"], "配对表头应为 pair,a,b")
        pairs = {}
        for item in r:
            need(None not in item and None not in item.values(), "配对表列数错误")
            name = item["pair"].strip()
            a = item["a"].strip()
            b = item["b"].strip()
            need(
                name and name not in pairs and a != b and a in m.ids and b in m.ids,
                "配对名重复、图层相同或 ID 不存在 " + str(item),
            )
            pairs[name] = (a, b)
    need(pairs, "需要自行指定两层的配对")
    reference = baseline(m, opt)
    cases = list(sequence(m, opt)) if opt.csv else [("reference", reference)]
    out = folder(opt.out)
    base = {}
    worst = {}
    warn = []
    with (out / "area.csv").open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["sample", "pair", "baseline", "area", "ratio"])
        for i, (mode, inputs) in enumerate(cases):
            m.set(inputs)
            if m.inverted():
                raise ValueError("几何异常，先对同一输入执行 stress.py")
            for name, (a, b) in pairs.items():
                value = cov.area(a, b)
                if i == 0:
                    base[name] = value
                    if not value:
                        warn.append(name + " 基准重叠为零，无法求比值。请核对 --base 和实际遮挡关系")
                ratio = value / base[name] if base[name] else None
                writer.writerow([i, name, base[name], value, ratio])
                if name not in worst or value < worst[name]["area"]:
                    worst[name] = dict(area=value, ratio=ratio, sample=i)
    save(
        out / "summary.json",
        dict(
            moc3=report["moc3"],
            pairs=pairs,
            neutral=base,
            reference=reference,
            pairSha256=sha(opt.pairs),
            textures={key:sha(confined(model.parent,key)) for key in ref["Textures"]},
            units="(document pixels / scale)^2",
            comparable=all(v > 0 for v in base.values()),
            minimum=worst,
            poses=i + 1,
            threshold=opt.threshold,
            samplesPerAxis=opt.samples,
            documentPixelsPerUnit=opt.scale,
            csvSha256=sha(opt.csv) if opt.csv else None,
            warnings=warn,
            note="仅为指定两层的设计平面 Alpha 重叠估计。不考虑其他层遮挡、最终混合、视口裁切及远距 mip 采样。",
        ),
    )
    print("姿势", i + 1, "配对", len(pairs), "详见 summary.json 与 area.csv。需要另查局部画面。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("pairs", help="默认读取配对 CSV。使用 --exposure 时提供标记 JSON")
    p.add_argument("--exposure", action="store_true", help="用图集坐标跟踪标记，核验前景遮挡，详见第 30 章")
    p.add_argument("out")
    p.add_argument("--csv")
    p.add_argument("--threshold", type=float, default=0.2)
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--samples", type=int, default=2)
    add_base(p)
    run(p.parse_args())
