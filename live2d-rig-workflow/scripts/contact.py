# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""用 Core 变形后的三角形和图集真实 Alpha 估算两个部件的接触面积。支持单源正向剪贴。"""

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
    p.add_argument("pairs")
    p.add_argument("out")
    p.add_argument("--csv")
    p.add_argument("--threshold", type=float, default=0.2)
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--samples", type=int, default=2)
    add_base(p)
    run(p.parse_args())
