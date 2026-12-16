# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""创建空绑定表，校验用户自行编写的顶点位移与关键形。无角色数据。"""

import argparse
import itertools
import math
import re
import sys

from materials import need, png_info
from workspace import confined, load, save


def ident(s):
    need(
        isinstance(s, str) and re.fullmatch("[a-zA-Z][a-zA-Z0-9_]*", s),
        "ID 仅用字母、数字、下划线 " + str(s),
    )
    return s


def shell(pack, name, width, height, scale):
    d = load(confined(pack, "layout.json"))
    need(min(width, height, scale) > 0, "设计画布参数无效")
    return dict(
        name=name,
        canvas=[width, height, scale],
        parameters=[],
        warps=[],
        meshes=[dict(id=e["id"], parent="", grid=[], shape=None, opacity=None) for e in d["list"]],
    )


def numseq(a, n):
    return (
        isinstance(a, list) and len(a) == n and all(type(v) in (int, float) and math.isfinite(v) for v in a)
    )


def axis_coords(axes):
    return itertools.product(*(range(len(v)) for v in axes.values()))


def code(idx):
    return ",".join(map(str, idx))


def layout_info(folder):
    d = load(confined(folder, "layout.json"))
    need(d["pages"] and d["list"], "图集或部件列表为空")
    regions = []
    names = {}
    depth = set()
    for j, p in enumerate(d["pages"]):
        need(p["file"] == "Character.4096/Atlas_" + str(j).zfill(2) + ".png", "图集名称与随包工具不匹配")
        meta = png_info(confined(folder, "Character/" + p["file"]))
        need(
            meta["width"] == meta["height"] == p["size"] and meta["colorType"] == 6,
            "需要 RGBA 图集，页大小与清单一致",
        )
    for e in d["list"]:
        name = ident(e["id"])
        need(name not in names and e["order"] not in depth, "图层 ID 或显示顺序重复 " + name)
        names[name] = e.get("mask")
        depth.add(e["order"])
        x, y, w, h, i = e["uv"]
        need(
            all(isinstance(k, int) for k in e["uv"]) and 0 <= i < len(d["pages"]), "位置或页号无效 " + name
        )
        p = d["pages"][i]
        b = p["border"]
        l, t, r, bot = x - b, y - b, x + w + b, y + h + b
        need(b >= 0 and w > 0 and h > 0 and min(l, t) >= 0 and max(r, bot) <= p["size"], "区域越界 " + name)
        for pg, u, v, U, V in regions:
            need(pg != i or l >= U or t >= V or r <= u or bot <= v, "图块外缘相交 " + name)
        regions.append((i, l, t, r, bot))
    for k in names:
        here = k
        chain = set()
        while here:
            need(here in names and here not in chain, "遮罩引用成环或缺失 " + k)
            chain.add(here)
            here = names[here]
    return d


def check(folder, rig):
    atlas = layout_info(folder)
    need(
        numseq(rig["canvas"], 3) and min(rig["canvas"]) > 0 and rig["name"].strip(),
        "画布、密度或名称不完整",
    )
    specs = rig["parameters"]
    params = {x["id"]: x for x in specs}
    need(params and len(params) == len(specs), "请先编写本角色的参数，ID 不得重复")
    for p in specs:
        k = ident(p["id"])
        rng = p["range"]
        need(
            k.startswith("Param")
            and len(k) > 5
            and numseq(rng, 3)
            and rng[0] <= rng[1] <= rng[2]
            and rng[0] < rng[2],
            "参数范围应为 [最小,默认,最大] " + k,
        )
        need(p["label"] and p["group"], "参数名称与分组不能为空")
    assigned = {}
    defined = {"Root", *params}
    bound = set()
    tally = 0
    responsive = False

    def curves(spec, count, alpha, label):
        nonlocal tally, responsive
        if spec is None:
            return
        axes = spec["axes"]
        cells = spec["cells"]
        need(isinstance(axes, dict) and bool(axes), "无动画时用 null，不能使用空轴 " + label)
        for k, values in axes.items():
            need(
                k in params
                and type(values) == list
                and len(values) >= 2
                and numseq(values, len(values))
                and values == sorted(set(values)),
                label + " 轴未声明或节点有误 " + k,
            )
            need(
                set(params[k]["range"]) <= set(values)
                and values[0] == params[k]["range"][0]
                and values[-1] == params[k]["range"][-1],
                label + " 要覆盖端点及默认值 " + k,
            )
            bound.add(k)
        n = math.prod(map(len, axes.values()))
        need(n == len(cells), label + " 需要完整的 " + str(n) + " 个关键形")
        tally += n
        base = None
        for idx in axis_coords(axes):
            key = code(idx)
            need(key in cells, label + " 缺关键形 " + key)
            v = cells[key]
            if alpha:
                need(type(v) in (int, float) and 0 <= v <= 1, label + " 透明度越界")
            else:
                need(
                    v == [] or (numseq(v, 2 * count)),
                    label + " 位移列表长度应为 " + str(2 * count) + " 或 []",
                )
            if not alpha and not v:
                v = [0.0] * (2 * count)
            if base is None:
                base = v
            elif v != base:
                responsive = True

    def register(row, mesh):
        k = ident(row["id"])
        need(k not in defined, "ID 冲突 " + k)
        defined.add(k)
        need(
            (not mesh and row.get("parent") in (None, "")) or row.get("parent") in assigned,
            "父级应已定义 " + k,
        )
        grid = row["grid"]
        need(numseq(grid, 2) and all(isinstance(a, int) and a > 0 for a in grid), "请填写有效网格 " + k)
        num = (grid[0] + 1) * (grid[1] + 1)
        need(num <= 65535, "请拆分过密的网格 " + k)
        curves(row.get("shape"), num, False, k)
        if mesh:
            curves(row.get("opacity"), num, True, k)
        else:
            rect = row.get("box")
            need(
                numseq(rect, 4) and rect[0] < rect[2] and rect[1] < rect[3] and row["label"],
                "检查变形器范围 " + k,
            )
            assigned[k] = row

    for warp in rig["warps"]:
        register(warp, False)
    meshes = {e["id"]: e for e in rig["meshes"]}
    need(
        set(meshes) == {l["id"] for l in atlas["list"]} and len(meshes) == len(rig["meshes"]),
        "绑定清单与图集部件不一致",
    )
    for e in atlas["list"]:
        k = e["id"]
        m = meshes[k]
        register(m, True)
        need(
            numseq(e["box"], 4) and e["box"][2] > e["box"][0] and e["box"][3] > e["box"][1],
            "图层边界无效 " + k,
        )
        if e.get("hidden"):
            need(m.get("opacity"), "隐藏层应显式控制透明度 " + k)
        if m.get("opacity"):
            op = m["opacity"]
            key = code([v.index(params[p]["range"][1]) for p, v in op["axes"].items()])
            need((op["cells"][key] > 0) == (not e.get("hidden")), "默认透明度与 hidden 不符 " + k)
    used = set()
    for m in meshes.values():
        p = m["parent"]
        while p:
            used.add(p)
            p = assigned[p].get("parent")
    need(set(assigned) == used, "发现空变形器 " + str(set(assigned) - used))
    need(responsive, "未发现变化的几何或透明度数据，不能把静态工程当成已绑定模型")
    print(
        "绑定检查", len(params), "参数", len(assigned), "变形器", len(meshes), "图层", tally, "显式关键形"
    )
    if set(params) - bound:
        print("未直接绑定的参数，核对是否仅驱动物理", sorted(set(params) - bound))
    return atlas, params, assigned, meshes


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("init")
    a.add_argument("packed")
    a.add_argument("output")
    a.add_argument("--name", required=True)
    a.add_argument("--canvas", nargs=3, type=float, required=True, metavar=("WIDTH", "HEIGHT", "SCALE"))
    b = sub.add_parser("check")
    b.add_argument("packed")
    b.add_argument("rig")
    x = ap.parse_args()
    if x.cmd == "init":
        layout_info(x.packed)
        save(x.output, shell(x.packed, x.name, *x.canvas))
        print("已建图层绑定空表。需独立编写几何、父级和采样。")
    else:
        check(x.packed, load(x.rig))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, IndexError, TypeError, OSError) as e:
        sys.exit("未通过 " + str(e))
