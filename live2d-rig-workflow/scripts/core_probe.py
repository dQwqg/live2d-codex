"""通用 Cubism Core 网格检查。只读调用本机已安装且用户信任的 DLL。"""

import ctypes as ct
import os
from collections import Counter
from pathlib import Path

import numpy as np


class Model:
    def __init__(self, model_file):
        core = Path(os.getenv("CSM_CORE", ""))
        if not core.is_absolute() or not core.is_file():
            raise ValueError("CSM_CORE 需要可信的本机 Core 库绝对路径")
        self.lib = ct.CDLL(str(core))
        self.owned = []
        void = ct.c_void_p
        integer = ct.c_int
        size = ct.c_uint

        def alloc(length):
            block = ct.create_string_buffer(length + 63)
            self.owned.append(block)
            addr = ct.addressof(block)
            return void(addr + (-addr) % 64)

        def call(key, kind, signature, *a):
            f = getattr(self.lib, "csm" + key)
            f.argtypes = list(signature)
            f.restype = kind
            return f(*a)

        blob = Path(model_file).read_bytes()
        mem = alloc(len(blob))
        ct.memmove(mem, blob, len(blob))
        self.consistent = call("HasMocConsistency", integer, [void, size], mem, len(blob))
        if self.consistent != 1:
            raise ValueError("Core 一致性未通过")
        moc = call("ReviveMocInPlace", void, [void, size], mem, len(blob))
        if not moc:
            raise ValueError("Core 无法打开模型")
        sz = call("GetSizeofModel", size, [void], moc)
        self.ref = call("InitializeModelInPlace", void, [void, void, size], moc, alloc(sz), sz)
        if not self.ref:
            raise ValueError("Core 初始化失败")
        self.step = lambda key: call(key, None, [void], self.ref)
        get = lambda field, typ: call("Get" + field, typ, [void], self.ref)

        def vector(field, typ, count):
            ptr = get(field, ct.POINTER(typ))
            return np.ctypeslib.as_array(ptr, shape=(count,))

        self.np = int(get("ParameterCount", integer))
        self.nd = int(get("DrawableCount", integer))

        def names(key, n):
            return [v.decode("utf8") for v in get(key, ct.POINTER(ct.c_char_p))[:n]]

        self.names = names("ParameterIds", self.np)
        self.ids = names("DrawableIds", self.nd)
        self.index = {v: i for i, v in enumerate(self.names)}
        for prop, field in [
            ("rest", "DefaultValues"),
            ("min", "MinimumValues"),
            ("max", "MaximumValues"),
            ("active", "Values"),
        ]:
            setattr(self, prop, vector("Parameter" + field, ct.c_float, self.np))
        arrays = {
            k: vector("Drawable" + k, integer, self.nd).copy()
            for k in ("VertexCounts", "IndexCounts", "TextureIndices", "MaskCounts")
        }
        self.arrays = arrays
        ptrs = lambda key, typ: get("Drawable" + key, ct.POINTER(ct.POINTER(typ)))
        coords = ptrs("VertexPositions", ct.c_float)
        uv = ptrs("VertexUvs", ct.c_float)
        size2 = (ct.c_float * 2)()
        origin = (ct.c_float * 2)()
        ppu = ct.c_float()
        call(
            "ReadCanvasInfo",
            None,
            [void, *[ct.POINTER(ct.c_float)] * 3],
            self.ref,
            size2,
            origin,
            ct.byref(ppu),
        )
        self.canvas = tuple(size2)
        self.origin = tuple(origin)
        self.ppu = float(ppu.value)
        self.uv = []
        self.indices = []
        self.flags = vector("DrawableConstantFlags", ct.c_ubyte, self.nd).copy()
        ids = ptrs("Indices", ct.c_ushort)
        masks = ptrs("Masks", integer)
        self.coords = []
        self.maskmap = {}
        tris = []
        owned = []
        self.total_v = 0
        for i, name in enumerate(self.ids):
            n = int(arrays["VertexCounts"][i])
            count = int(arrays["IndexCounts"][i])
            if n < 3 or count < 3 or count % 3:
                raise ValueError("空网格或索引数无效 " + name)
            self.uv.append(np.ctypeslib.as_array(uv[i], shape=(2 * n,)).reshape(n, 2).copy())
            self.coords.append(np.ctypeslib.as_array(coords[i], shape=(2 * n,)).reshape(n, 2))
            local = np.array(ids[i][:count], dtype=np.int64).reshape(-1, 3)
            if local.max() >= n:
                raise ValueError("三角形索引越界 " + name)
            self.indices.append(local)
            self.maskmap[name] = [self.ids[masks[i][j]] for j in range(arrays["MaskCounts"][i])]
            tris.append(local + self.total_v)
            owned.extend([i] * len(local))
            self.total_v += n
        self.tri = np.vstack(tris)
        self.owner = np.asarray(owned)
        self.alphas = vector("DrawableOpacities", ct.c_float, self.nd)
        self.orders = {
            k: vector("Drawable" + k, integer, self.nd)
            for k in ("DrawOrders", "RenderOrders")
            if hasattr(self.lib, "csmGetDrawable" + k)
        }
        self.set({})
        self.refarea = self.area()
        if np.any(~np.isfinite(self.refarea)) or np.any(self.refarea == 0):
            raise ValueError("静止帧有无效或零面积三角形，请人工定位")

    def set(self, d):
        self.step("ResetDrawableDynamicFlags")
        self.active[:] = self.rest
        for key, value in d.items():
            i = self.index[key]
            self.active[i] = np.clip(value, self.min[i], self.max[i])
        self.step("UpdateModel")

    def area(self):
        P = np.vstack(self.coords).astype("float64")[self.tri]
        v = P[:, 1:] - P[:, 0:1]
        return v[:, 0, 0] * v[:, 1, 1] - v[:, 1, 0] * v[:, 0, 1]

    def inverted(self):
        r = self.area() / self.refarea
        return Counter(self.ids[i] for i in self.owner[(r <= 0) | ~np.isfinite(r)])

    def matches(self, g):
        if set(self.ids) != {k["id"] for k in g["layers"]}:
            raise ValueError("Core 图层与图谱不同")
        for k, a in g["params"].items():
            i = self.index["Param" + k]
            if not np.allclose(a[:3], [self.min[i], self.rest[i], self.max[i]], atol=1e-6):
                raise ValueError("参数上下限或默认值不同 " + k)
        for layer in g["layers"]:
            k = layer["id"]
            i = self.ids.index(k)
            wanted = [layer["mask"]] if layer.get("mask") else []
            actual = (
                int(self.arrays["VertexCounts"][i]),
                int(self.arrays["IndexCounts"][i] // 3),
                int(self.arrays["TextureIndices"][i]),
                self.maskmap[k],
            )
            if actual != (layer["vertices"], layer["triangles"], layer["uv"][-1], wanted):
                raise ValueError("网格、纹理页、遮罩或索引有误 " + k)
