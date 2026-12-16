# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""按通用项目描述生成和回读 CMO3。无需模板模型和源工程。"""

import hashlib
import math
import time
import uuid
from io import BytesIO

from materials import need
from workspace import sha


def param_map(doc):
    return {
        str(p.getId().getIdstr()): p.getGuid() for p in doc.getRoot().getParameterSourceSet().get_sources()
    }


def install_native(a, doc, native):
    factory = lambda name: a.dom("model.gen.CPhysics" + name)()
    batch = lambda: a.dom("type.CArrayList")()

    def vec(x, y):
        xy = a.dom("model.type.GVector2")()
        xy.setX(float(x))
        xy.setY(float(y))
        return xy

    def stamp(target, kind):
        token = a.dom("model.identity.Guid")(kind)
        token.setUuid(str(uuid.uuid4()))
        target.setGuid(token)

    def attach(parent, group, key):
        entries = batch()
        input_side = key == "Input"
        label = "Source" if input_side else "Destination"
        for e in group[key]:
            n = factory(key)
            item = e[label]["Id"]
            need(item in ids, "原生物理指向不存在的参数 " + item)
            getattr(n, "set" + label)(ids[item])
            stamp(n, "CPhysicsDataGuid")
            need(e["Type"] in types, "该转换器只实现 X 和 Angle，其他类型请在编辑器内处理")
            n.setType(types[e["Type"]])
            n.setReverse(bool(e["Reflect"]))
            n.setWeight(float(e["Weight"]))
            gain = 0 if input_side else float(e["Scale"])
            n.setAngleScale(gain if e["Type"] == "Angle" else 0.0)
            n.setTranslationScale(vec(gain if e["Type"] == "X" else 0, 0))
            if not input_side:
                n.setVertexIndex(int(e["VertexIndex"]))
            entries.add(n)
        getattr(parent, "set" + key + "s")(entries)

    ids = param_map(doc)
    enum = a.dom("model.gen.CPhysicsSourceType")
    types = dict(Angle=enum.SRC_TO_G_ANGLE, X=enum.SRC_TO_X)
    names = {q["Id"]: q["Name"] for q in native["Meta"].get("PhysicsDictionary", [])}
    settings = batch()
    for g in native["PhysicsSettings"]:
        node = factory("SettingsSource")
        gid = a.dom("model.identity.Id")("CPhysicsSettingId")
        gid.setIdstr(g["Id"])
        node.setId(gid)
        node.setName(names.get(g["Id"], g["Id"]))
        stamp(node, "CPhysicsSettingsGuid")
        for axis in ("Position", "Angle"):
            for k, part in zip(("Minimum", "Default", "Maximum"), ("ValueMin", "DefaultValue", "ValueMax")):
                getattr(node, "setNormalized" + axis + part)(float(g["Normalization"][axis][k]))
        attach(node, g, "Input")
        attach(node, g, "Output")
        vertices = batch()
        for p in g["Vertices"]:
            v = factory("Vertex")
            stamp(v, "CPhysicsDataGuid")
            v.setPosition(vec(p["Position"]["X"], p["Position"]["Y"]))
            for attr in ["Delay", "Acceleration", "Mobility", "Radius"]:
                getattr(v, "set" + attr)(float(p[attr]))
            vertices.add(v)
        node.setVertices(vertices)
        settings.add(node)
    group = doc.getRoot().getPhysicsSettingsSourceSet()
    group.set_sourceCubismPhysics(settings)
    if len(settings):
        group.setSelectedCubismPhysics(settings[0].getGuid())
    if "Fps" in native["Meta"]:
        group.setSettingFPS(a.java("java.lang.Integer")(int(native["Meta"]["Fps"])))


def check_native(doc, native):
    expected = native["PhysicsSettings"] if native else []
    nodes = doc.getRoot().getPhysicsSettingsSourceSet().get_sourceCubismPhysics()
    need(len(nodes) == len(expected), "物理组数回读不一致")
    ids = {str(v.getUuid()): k for k, v in param_map(doc).items()}

    def close(x, y):
        need(
            math.isclose(float(x), float(y), abs_tol=0.00003, rel_tol=1e-6),
            "物理标量回读不符 " + str((x, y)),
        )

    for n, g in zip(nodes, expected):
        need(str(n.getId().getIdstr()) == g["Id"], "物理顺序改变")
        for axis in ("Angle", "Position"):
            for k, q in zip(("Minimum", "Default", "Maximum"), ("ValueMin", "DefaultValue", "ValueMax")):
                close(getattr(n, "getNormalized" + axis + q)(), g["Normalization"][axis][k])
        for side, key in [("Input", "Source"), ("Output", "Destination")]:
            at = getattr(n, "get" + side + "s")()
            need(len(at) == len(g[side]), "物理输入输出数量变化")
            for z, ref in zip(at, g[side]):
                need(ids[str(getattr(z, "get" + key)().getUuid())] == ref[key]["Id"], "物理连接错误")
                need(
                    str(z.getType().name()) == ("SRC_TO_X" if ref["Type"] == "X" else "SRC_TO_G_ANGLE"),
                    "物理类型变化",
                )
                close(z.getWeight(), ref["Weight"])
                need(bool(z.isReverse()) == ref["Reflect"], "反向设置改变")
                if side == "Output":
                    close(z.getVertexIndex(), ref["VertexIndex"])
                    close(
                        z.getTranslationScale().getX() if ref["Type"] == "X" else z.getAngleScale(),
                        ref["Scale"],
                    )
        need(len(n.getVertices()) == len(g["Vertices"]), "粒子数变化")
        for pt, b in zip(n.getVertices(), g["Vertices"]):
            for key in ("Mobility", "Delay", "Radius", "Acceleration"):
                close(getattr(pt, "get" + key)(), b[key])
            close(pt.getPosition().getX(), b["Position"]["X"])
            close(pt.getPosition().getY(), b["Position"]["Y"])
    return len(nodes)


def emit_document(a, model, recipe, atlas, ed, rt, native):
    from PIL import Image

    page_class = a.java("org.umamo.interop.cmo3.Cmo3Conversion$AtlasPage")
    layers = a.box()
    for item in atlas["list"]:
        layers.put(item["id"], a.vm.JInt(item["uv"][4]))
    pages = a.list_class()
    for page in atlas["pages"]:
        source = a.file(rt / page["file"]).toPath()
        raw = a.java("java.nio.file.Files").readAllBytes(source)
        dim = a.vm.JInt(page["size"])
        pages.add(page_class(raw, dim, dim))
    factory = a.java("org.umamo.interop.cmo3.Cmo3Conversion").INSTANCE
    state = factory.freshCmo3(
        model, pages, layers, recipe["name"], a.vm.JLong(time.time_ns() // 1000000), a.vm.JInt(0)
    )
    status = str(state.getReport())
    print("编辑器转换报告", status[:400])
    doc = state.getModel()
    if native:
        install_native(a, doc, native)
    codec = a.dom("Cmo3").INSTANCE
    temp = ed / "qa.cmo3"
    codec.write(doc, a.file(temp))
    d = codec.read(a.file(temp))
    root = d.getRoot()
    need(set(param_map(d)) == {n["id"] for n in recipe["parameters"]}, "参数未完整回读")
    warps = {
        str(n.getGuid().getUuid()): str(n.getId().getIdstr())
        for n in root.getDeformerSourceSet().get_sources()
    }
    for rows, entries in [
        (recipe["warps"], root.getDeformerSourceSet().get_sources()),
        (recipe["meshes"], root.getDrawableSourceSet().get_sources()),
    ]:
        actual = {}
        for item in entries:
            p = item.getTargetDeformerGuid()
            actual[str(item.getId().getIdstr())] = warps.get(str(p.getUuid())) if p else None
        need(actual == {row["id"]: row.get("parent") or None for row in rows}, "层级与绑定清单不同")
    resources = {str(x.getPath()): x for x in d.getArchive().getEntries()}

    def rawimg(r):
        return bytes(resources[str(r.getImageFileBuf().getArchivePath())].getContent())

    tm = root.getTextureManager()
    need(len(tm.get_textureAtlases()) == len(atlas["pages"]), "内嵌图集缺失")
    for x, y in zip(tm.get_textureAtlases(), atlas["pages"]):
        need(
            hashlib.sha256(rawimg(x.getCachedAtlasImage())).hexdigest() == sha(rt / y["file"]),
            "内嵌图集与来源文件不同",
        )
    names = []
    for group in tm.get_rawImages():
        for layer in group.getImage().get_rootLayer().get_children():
            names.append(str(layer.getName()))
            with Image.open(BytesIO(rawimg(layer.getImageResource()))) as pic:
                need(pic.mode == "RGBA" and pic.getchannel("A").getbbox(), "编辑器部件为空 " + names[-1])
    need(sorted(names) == sorted(e["id"] for e in atlas["list"]), "内嵌可编辑图层不匹配")
    count = check_native(d, native)
    temp.rename(ed / "Character.cmo3")
    return dict(
        layers=len(names),
        warps=len(warps),
        physics=count,
        atlasPages=len(pages),
        notice=status,
        editorUI=False,
    )
