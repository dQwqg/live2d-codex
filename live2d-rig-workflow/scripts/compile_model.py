# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""通用数据驱动装配工具。只解析图集和当前项目编写的关键形数据，绝不导入用户项目的脚本。"""

import argparse
import math
import os
import shutil
from pathlib import Path

from materials import need
from rigdata import axis_coords, check, code
from workspace import confined, folder, libs, load, save, sha


class Authoring:
    def __init__(self, project):
        libs()
        import jpype

        self.vm = jpype
        app = Path(os.getenv("AUTO_VTB", ""))
        home = app / "runtime/bin"
        libraries = sorted((app / "app").glob("*.jar"))
        need(
            os.name == "nt" and app.is_absolute() and libraries and (home / "server/jvm.dll").is_file(),
            "请检查 AUTO_VTB 以及 app 与 runtime 子目录",
        )
        self.guard = os.add_dll_directory(str(home))
        temp = project / "cache"
        temp.mkdir()
        jpype.startJVM(
            str(home / "server/jvm.dll"),
            "-Xmx4800m",
            "-Djava.awt.headless=true",
            "-Djava.io.tmpdir=.",
            classpath=[str(f) for f in libraries],
            convertStrings=True,
        )
        self.java = jpype.JClass
        self.java("java.lang.System").setProperty("java.io.tmpdir", str(temp.resolve()))
        self.box = self.java("java.util.HashMap")
        self.list_class = self.java("java.util.ArrayList")
        self.ints = jpype.JArray(jpype.JInt)
        self.floats = jpype.JArray(jpype.JFloat)
        self.identity = self.kind("ColorRgb")(1.0, 1.0, 1.0)
        self.offset = self.kind("ColorRgb")(0.0, 0.0, 0.0)
        self.unbound = self.kind("ChannelGrids")(self.box())

    def seq(self, values=()):
        seq = self.list_class()
        for entry in values:
            seq.add(entry)
        return seq

    def kind(self, key):
        return self.java("org.umamo.runtime.model." + key)

    def dom(self, key):
        return self.java("org.umamo.format.cmo3." + key)

    def array(self, a):
        return self.floats(a.ravel().tolist())

    def file(self, fp):
        return self.java("java.io.File")(str(Path(fp).resolve()))

    def values(self, track, builder):
        axs = {} if track is None else track["axes"]
        dims = self.seq(self.kind("KeyformAxis")(n, self.floats(v), None) for n, v in axs.items())
        entries = self.list_class()
        for pos in axis_coords(axs):
            raw = [] if track is None else track["cells"][code(pos)]
            entries.add(self.kind("KeyformCell")(self.ints(pos), builder(raw)))
        return self.kind("KeyformGrid")(dims, entries)


def neutral(track, parameters):
    if not track:
        return []
    offset = code([knots.index(parameters[key]["range"][1]) for key, knots in track["axes"].items()])
    return track["cells"][offset]


def lattice(counts):
    import numpy as np

    cols, rows = counts
    t = np.indices((rows + 1, cols + 1)).reshape(2, -1).T[:, ::-1] / [cols, rows]
    tris = []
    for y in range(rows):
        for x in range(cols):
            k = y * (cols + 1) + x
            tris += [k, k + 1, k + cols + 2, k, k + cols + 2, k + cols + 1]
    return t, tris


def evaluator(row, rect, parents, scale):
    import numpy as np

    uv, tri = lattice(row["grid"])
    l, t, r, b = rect
    rest = uv * [r - l, b - t] + [l, t]

    def to_parent(offsets):
        pts = rest + np.asarray(offsets).reshape(-1, 2) if offsets else rest.copy()
        if not np.isfinite(pts).all():
            raise ValueError("非有限坐标 " + row["id"])
        A, B, C = pts[np.array(tri).reshape(-1, 3)].transpose(1, 0, 2)
        edge = B - A
        other = C - A
        need(
            ((edge[:, 0] * other[:, 1] - edge[:, 1] * other[:, 0]) > 0).all(),
            row["id"] + " 关键形局部三角形翻转或坍缩",
        )
        parent = row.get("parent")
        if not parent:
            return pts * scale
        x0, y0, x1, y1 = parents[parent]["box"]
        loc = (pts - [x0, y0]) / [x1 - x0, y1 - y0]
        need(
            loc.min() >= -1.0e-5 and loc.max() <= 1.00001,
            "父框未包住 "
            + row["id"]
            + " → "
            + parent
            + " 范围 "
            + str((float(loc.min()), float(loc.max()))),
        )
        return loc

    return uv, tri, to_parent


def assemble(a, reg, atlas, params, parents, meshes):
    api = a.kind
    seq = a.seq
    name = reg["name"]
    w, h, scale = reg["canvas"]
    white = a.identity
    black = a.offset
    pdefs = []
    pgroups = {}
    param_names = []
    for i, p in enumerate(params.values()):
        lo, d, hi = p["range"]
        family = p["group"]
        group = pgroups.setdefault(family, "ParamGroup" + str(len(pgroups) + 1))
        pdefs.append(
            api("Parameter")(
                p["id"],
                p["label"],
                float(lo),
                float(hi),
                float(d),
                api("ParameterKind").NORMAL,
                False,
                None,
            )
        )
        param_names.append(dict(Id=p["id"], Name=p["label"], GroupId=group))
    grids = []
    for key, b in parents.items():
        _, _, fn = evaluator(b, b["box"], parents, scale)
        forms = a.values(b.get("shape"), lambda v: api("WarpLatticeForm")(a.array(fn(v))))
        nx, ny = b["grid"]
        grids.append(
            api("Deformer$Warp")(
                key,
                b["label"],
                b.get("parent") or None,
                "Root",
                ny,
                nx,
                True,
                forms,
                a.unbound,
                1.0,
                white,
                black,
                True,
                True,
                True,
                seq(),
                None,
            )
        )
    shown = []
    draws = []
    part_map = {}
    meshdata = []
    for i, e in enumerate(sorted(atlas["list"], key=lambda t: t["order"])):
        k = e["id"]
        r = meshes[k]
        u, I, fn = evaluator(r, e["box"], parents, scale)
        base = fn(neutral(r.get("shape"), params))
        shift = a.values(r.get("shape"), lambda v: api("MeshDeltaForm")(a.array(fn(v) - base)))
        chan = a.box()
        if r.get("opacity"):
            opacity = a.values(r["opacity"], lambda q: api("ChannelValue$Scalar")(float(q)))
            chan.put(api("FormChannel").OPACITY, opacity)
        x, y, W, H, j = e["uv"]
        texture = (u * [W, H] + [x, y]) / atlas["pages"][j]["size"]
        shape = api("DrawableMesh")(a.array(base), a.array(texture), a.ints(I))
        clip = seq()
        if e.get("mask"):
            clip.add(getattr(api("DrawableId"), "box-impl")(e["mask"]))
        obj = api("Drawable")(
            k,
            e["label"],
            r["parent"],
            api("BlendMode").Normal,
            clip,
            shape,
            shift,
            api("ChannelGrids")(chan),
            float(i + 100),
            1.0,
            white,
            black,
            False,
            api("AlphaBlendMode").Over,
            False,
            True,
            True,
            None,
            j,
            seq(),
            None,
        )
        part_map.setdefault(e["group"], []).append(k)
        draws.append(obj)
        shown.append(dict(Id=k, Name=e["label"]))
        meshdata.append(
            dict(
                id=k,
                parent=r["parent"],
                uv=e["uv"],
                mask=e.get("mask"),
                triangles=len(I) // 3,
                vertices=len(u),
            )
        )
    blend = api("PartComposite")()

    def part(k, label, kids):
        return api("Part")(
            k,
            label,
            seq(kids),
            True,
            False,
            True,
            api("PartGroupMode$PassThrough").INSTANCE,
            500,
            a.unbound,
            blend,
            seq(),
            None,
        )

    groupdefs = []
    partinfo = [dict(Id="Root", Name=name)]
    for j, (title, group) in enumerate(part_map.items()):
        pid = "Part" + str(j + 1)
        need(pid not in parents and pid not in meshes, "部件与图层 ID 冲突 " + pid)
        groupdefs.append(part(pid, title, [api("OrgChild$Drawable")(s, None) for s in group]))
        partinfo.append(dict(Id=pid, Name=title))
    main = part("Root", name, [api("OrgChild$Part")(r["Id"], None) for r in partinfo[1:]])
    render = api("RenderGroup")(
        None, 500, seq(api("RenderDrawable")(q["Id"], None) for q in shown), a.unbound, blend, None
    )
    cw = float(w * scale)
    ch = float(h * scale)
    model = api("PuppetModel")(
        seq(pdefs),
        seq([main, *groupdefs]),
        seq(grids),
        seq(draws),
        seq([api("OrgChild$Part")("Root", None)]),
        None,
        seq(),
        render,
        seq(),
        seq(),
        cw,
        ch,
        cw / 2,
        -ch / 2,
        a.vm.JFloat(cw),
        api("RuntimeTarget").Cubism50,
        False,
        None,
    )
    info = dict(
        Version=3,
        Parameters=param_names,
        ParameterGroups=[dict(Id=v, Name=k, GroupId="") for k, v in pgroups.items()],
        Parts=partinfo,
        Drawables=shown,
    )
    report = dict(
        params={k[5:]: [*v["range"], v["label"], v["group"]] for k, v in params.items()},
        warps=[dict(id=k, parent=b.get("parent") or None) for k, b in parents.items()],
        layers=meshdata,
        pages=atlas["pages"],
        violations=[],
    )
    return model, info, report


def add_controls(d, location, refs):
    c = Path(d).resolve()
    if not c.is_dir():
        raise ValueError("缺少 controls 目录")
    index = load(confined(c, "index.json"))

    def emit(name, prefix, ext):
        need(name.startswith(prefix + "/") and name.endswith(ext), "控制文件路径错误 " + name)
        dest = location / name
        need(dest.resolve().is_relative_to(location.resolve()), "路径越界")
        source = confined(c, name)
        dest.parent.mkdir(exist_ok=True, parents=True)
        save(dest, load(source))

    if index.get("Expressions"):
        refs["Expressions"] = index["Expressions"]
        for r in refs["Expressions"]:
            emit(r["File"], "Expressions", ".exp3.json")
    if index.get("Motions"):
        refs["Motions"] = index["Motions"]
        for rows in refs["Motions"].values():
            for r in rows:
                need("Sound" not in r, "声音文件请通过有对应资源的工程配置")
                emit(r["File"], "Motions", ".motion3.json")
    if (c / "native.physics3.json").is_file():
        n = load(confined(c, "native.physics3.json"))
        key = "Character.physics3.json"
        v = load(confined(c, "runtime.physics3.json")) if (c / "runtime.physics3.json").is_file() else n
        from audit import validate_physics

        validate_physics(n)
        validate_physics(v)
        if n != v:
            from copy import deepcopy

            def stripped(doc):
                clone = deepcopy(doc)
                for group in clone["PhysicsSettings"]:
                    for output in group["Output"]:
                        output.pop("Scale")
                return clone

            need(
                stripped(n) == stripped(v),
                "本流程仅支持在运行物理中校正输出 Scale，源参数、分组和粒子须保持一致",
            )
        refs["Physics"] = key
        save(location.parent / "Editor" / key, n)
        save(location / key, v)
        return n
    need(not (c / "runtime.physics3.json").is_file(), "单独的运行物理不能替代原生物理")
    return None


def compile_job(args):
    src = Path(args.packed).resolve()
    recipe = load(args.rig)
    atlas, params, parents, meshes = check(src, recipe)
    if args.editor:
        w, h, scale = recipe["canvas"]
        need(
            all(math.isclose(u * scale, round(u * scale), abs_tol=1e-6, rel_tol=0.0) for u in (w, h)),
            "生成 CMO 时，文档像素宽高需要为整数。请调整统一画布或倍率。",
        )
    d = folder(args.out)
    rt = d / "Character"
    ed = d / "Editor"
    ed.mkdir()
    rt.mkdir()
    a = Authoring(d)
    m, info, g = assemble(a, recipe, atlas, params, parents, meshes)
    exporter = a.java("org.umamo.interop.moc3.export.Moc3Export").INSTANCE
    version = a.java("org.umamo.format.moc3.moc.MocVersion").V50
    binout = getattr(exporter, "write$default")(exporter, m, version, None, None, 12, None)
    notes = str(binout.getSecond())
    print("导出报告", notes[:500])
    data = bytes(binout.getFirst())
    need(data.startswith(b"MOC3"), "导出失败")
    moc = rt / "Character.moc3"
    moc.write_bytes(data)
    tex = []
    for page in atlas["pages"]:
        name = page["file"]
        dest = rt / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        original = confined(src, "Character/" + name)
        shutil.copyfile(original, dest)
        need(sha(original) == sha(dest), "复制纹理时文件发生变化")
        tex.append(name)
    refs = {"Moc": moc.name, "Textures": tex, "DisplayInfo": "Character.cdi3.json"}
    native = add_controls(args.controls, rt, refs) if args.controls else None
    groups = []
    for title, ids in (("EyeBlink", ["ParamEyeLOpen", "ParamEyeROpen"]), ("LipSync", ["ParamMouthOpenY"])):
        active = [k for k in ids if k in params]
        if active:
            groups.append(dict(Name=title, Target="Parameter", Ids=active))
    save(rt / refs["DisplayInfo"], info)
    save(rt / "Character.model3.json", dict(Version=3, FileReferences=refs, Groups=groups))
    save(d / "graph.json", g)
    from audit import audit

    report = audit(rt, d / "graph.json", args.core)
    if args.editor:
        from editable import emit_document

        report["editable"] = emit_document(a, m, recipe, atlas, ed, rt, native)
        edinfo = report["editable"]
        edinfo["cmoSHA256"] = sha(ed/"Character.cmo3")
        edinfo["sourceArtWarning"] = "MissingSourceArt" in edinfo.get("notice","")
        if (src/"parts").is_dir() and (src/"layers.json").is_file():
            from source_check import source_index
            edinfo.update(source_index(src, [r["id"] for r in g["layers"]]))
        if edinfo["sourceArtWarning"]:
            report["warnings"].append("MissingSourceArt 仍存在。保留原始拆件，在解压后的工程执行第 28 章源层复排和编辑器重载检查。")
    report["exportNotices"] = notes
    save(d / "check.json", report)
    print("已写入", d, "引用文件", len(report["files"]), "提示", report["warnings"])
    print("未自动创建或改动 VTS 个人配置。目检与实机验收需另行执行。")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("packed")
    ap.add_argument("rig")
    ap.add_argument("out")
    ap.add_argument("--controls")
    ap.add_argument("--core", action="store_true")
    ap.add_argument("--editor", action="store_true")
    if not __debug__:
        raise SystemExit("禁用 -O，保留校验")
    compile_job(ap.parse_args())
