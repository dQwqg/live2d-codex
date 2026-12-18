# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""离线审计模型目录或 model3.json。--compare 比较更新，--verify 复验。只读模型，--core 使用本机 Core。"""

import argparse
import itertools
import json
import math
from collections import Counter
from pathlib import Path

from materials import need, png_info
from workspace import load as read
from workspace import confined, safe_rel, save, sha, unsafe


def unique(seq, label):
    seq = list(seq)
    d = [s for s, n in Counter(seq).items() if n > 1]
    need(not d, "重复 " + label + " " + str(d[:6]))
    return set(seq)


def get_model(arg):
    p = Path(arg).resolve()
    if p.is_dir():
        files = sorted(p.glob("*.model3.json"))
        need(len(files) == 1, "请明确指定唯一的 .model3.json")
        p = files[0]
    need(p.is_file() and p.name.endswith(".model3.json"), "找不到 .model3.json")
    return p


def validate_motion(m):
    meta = m["Meta"]
    need(
        len(m["Curves"]) == meta["CurveCount"] and math.isfinite(meta["Duration"]) and meta["Duration"] > 0,
        "动作时长或曲线数量不符",
    )
    count = 0
    points = 0
    for c in m["Curves"]:
        seg = c["Segments"]
        need(len(seg) >= 2 and all(math.isfinite(x) for x in seg), "动作出现空曲线或非有限数")
        t = seg[0]
        i = 2
        points += 1
        need(0 <= t <= meta["Duration"] + 1.0e-5, "起始时间超出动作")
        while i < len(seg):
            kind = seg[i]
            need(kind in (0, 1, 2, 3), "动作曲线类型未知 " + c["Id"])
            size = 7 if kind == 1 else 3
            need(i + size <= len(seg), "动作曲线不完整 " + c["Id"])
            end = seg[i + size - 2]
            need(t < end <= meta["Duration"] + 1.0e-5, "动作时间未递增或超过时长 " + c["Id"])
            if kind == 1:
                need(t <= seg[i + 1] <= seg[i + 3] <= end, "贝塞尔控制点时间错误 " + c["Id"])
            i += size
            count += 1
            points += 3 if kind == 1 else 1
            t = end
    for tag, total in (("TotalSegmentCount", count), ("TotalPointCount", points)):
        if tag in meta:
            need(meta[tag] == total, "动作点数或段数不符 " + tag)


def validate_physics(doc):
    groups = doc["PhysicsSettings"]
    meta = doc["Meta"]
    for tag, total in [
        ("PhysicsSettingCount", len(groups)),
        ("TotalInputCount", sum(len(g["Input"]) for g in groups)),
        ("TotalOutputCount", sum(len(g["Output"]) for g in groups)),
        ("VertexCount", sum(len(g["Vertices"]) for g in groups)),
    ]:
        if tag in meta:
            need(meta[tag] == total, "物理清单计数有误 " + tag)
    for g in groups:
        need(
            g["Input"] and g["Output"] and len(g["Vertices"]) >= 2, "物理组缺输入、输出或有效段 " + g["Id"]
        )
        for side in ("Input", "Output"):
            for row in g[side]:
                need(
                    0 <= row["Weight"] <= 100 and row["Type"] in ("X", "Y", "Angle"),
                    "物理权重或类型错误 " + g["Id"],
                )
        for row in g["Output"]:
            need(
                type(row["VertexIndex"]) is int
                and 0 < row["VertexIndex"] < len(g["Vertices"])
                and math.isfinite(row["Scale"]),
                "物理输出错误 " + g["Id"],
            )
        for v in g["Vertices"]:
            need(
                all(math.isfinite(v[k]) for k in ("Delay", "Mobility", "Acceleration", "Radius"))
                and all(math.isfinite(v["Position"][k]) for k in ("X", "Y"))
                and v["Radius"] >= 0,
                "物理粒子数值异常 " + g["Id"],
            )
        for key in ("Position", "Angle"):
            a = g["Normalization"][key]
            need(a["Minimum"] <= a["Default"] <= a["Maximum"], "物理归一化范围错误 " + g["Id"])


def audit(arg, graph=None, core=False, *, snapshot=None):
    model = get_model(arg)
    folder = model.parent
    files = {model.name: sha(model)}
    warnings = []

    def local(name):
        p = folder / safe_rel(name)
        need(
            p.is_file() and not unsafe(p) and p.resolve().is_relative_to(folder) and p.stat().st_size,
            "引用缺失或越界 " + name,
        )
        files.setdefault(name, sha(p))
        return p

    doc_model = read(model)
    ref = doc_model["FileReferences"]
    moc = local(ref["Moc"])
    with moc.open("rb") as f:
        need(f.read(4) == b"MOC3", "MOC3 签名错误")
    pages = ref["Textures"]
    unique(pages, "图集路径")
    need(pages, "没有图集")
    pngs = [png_info(local(x)) for x in pages]
    if any(x["colorType"] != 6 for x in pngs):
        warnings.append("图集含非 RGBA 纹理，请确认透明通道")
    for tag in ["Pose", "UserData"]:
        if ref.get(tag):
            local(ref[tag])
    ids = None
    if ref.get("DisplayInfo"):
        display = read(local(ref["DisplayInfo"]))
        if "Parameters" in display:
            ids = unique([i["Id"] for i in display["Parameters"]], "CDI 参数")
        if "Drawables" in display:
            unique([i["Id"] for i in display["Drawables"]], "CDI 图层")
    else:
        warnings.append("缺 DisplayInfo，单靠清单无法查实参数全集")
    graph = read(Path(graph)) if graph else None
    if graph is not None:
        need(not graph.get("violations"), "存在变形器越界记录")
        gset = {"Param" + k for k in graph["params"]}
        if ids is not None:
            need(ids == gset, "CDI 与 graph 参数不一致")
        ids = gset
        layers = graph["layers"]
        names = unique([e["id"] for e in layers], "ArtMesh")
        warps = {b["id"]: b.get("parent") for b in graph["warps"]}
        need(len(warps) == len(graph["warps"]), "变形器重名")
        rects = []
        mask = {}
        for e in layers:
            key = e["id"]
            parent = e["parent"]
            seen = set()
            while parent:
                need(parent in warps and parent not in seen, "父级缺失或成环 " + key)
                seen.add(parent)
                parent = warps[parent]
            mask[key] = e.get("mask")
            need(not mask[key] or mask[key] in names, "遮罩缺失 " + key)
            need(set(e.get("parameters", [])) <= ids, "未声明图层参数 " + key)
            x, y, w, h, idx = e["uv"]
            need(0 <= idx < len(pngs), "图集下标无效 " + key)
            page = graph["pages"][idx]
            need(page["file"] == pages[idx], "图集页次错位")
            b = page.get("border", 0)
            need(
                w > 0
                and h > 0
                and b <= x
                and b <= y
                and x + w + b <= pngs[idx]["width"]
                and y + h + b <= pngs[idx]["height"],
                "纹理超界 " + key,
            )
            for u, v, U, V, index, other in rects:
                if index == idx:
                    need(
                        x + w + b <= u or u + U <= x - b or y + h + b <= v or v + V <= y - b,
                        "纹理相交 " + key + " " + other,
                    )
            rects.append((x - b, y - b, w + 2 * b, h + 2 * b, idx, key))
        for key in names:
            cur = key
            visited = set()
            while cur:
                need(cur not in visited, "遮罩成环 " + key)
                visited.add(cur)
                cur = mask[cur]
    used = set()
    destinations = []
    groups = []
    exp = set()
    anims = set()
    for group in doc_model.get("Groups", []):
        if group.get("Target") == "Parameter":
            used.update(group["Ids"])
    for row in ref.get("Expressions", []):
        exp.add(Path(row["File"]).name)
        doc = read(local(row["File"]))
        values = doc["Parameters"]
        used.update(unique([k["Id"] for k in values], "表情参数"))
        for e in values:
            need(math.isfinite(e["Value"]), "表情出现非有限数")
    for rows in ref.get("Motions", {}).values():
        for row in rows:
            if row.get("Sound"):
                local(row["Sound"])
            anims.add(Path(row["File"]).name)
            m = read(local(row["File"]))
            validate_motion(m)
            for c in m["Curves"]:
                if c["Target"] == "Parameter":
                    used.add(c["Id"])
    if ref.get("Physics"):
        ph = read(local(ref["Physics"]))
        groups = ph["PhysicsSettings"]
        validate_physics(ph)
        unique([g["Id"] for g in groups], "物理组")
        for g in groups:
            if not math.isclose(sum(x["Weight"] for x in g["Input"]), 100, abs_tol=0.001):
                warnings.append(g["Id"] + " 输入权重之和与本流程的 100 不同，请核对设计")
            used.update(i["Source"]["Id"] for i in g["Input"])
            for o in g["Output"]:
                destinations.append(o["Destination"]["Id"])
        used.update(destinations)
        if len(destinations) != len(set(destinations)):
            warnings.append("多组物理共写同一参数，请检查叠加")
    runtime = dict(files)
    tracking = []
    keys = []
    vt = model.with_name(model.name.removesuffix(".model3.json") + ".vtube.json")
    if vt.is_file():
        v = read(local(vt.name))
        vr = v["FileReferences"]
        need(vr["Model"] == model.name, "VTS 入口与工程名不符")
        if vr.get("Icon"):
            local(vr["Icon"])
        tracking = [q.get("OutputLive2D") for q in v.get("ParameterSettings", []) if q.get("OutputLive2D")]
        used.update(tracking)
        keys = v.get("Hotkeys", [])
        combos = []
        for k in keys:
            if k["Action"] == "ToggleExpression" and k.get("File") not in exp:
                warnings.append("VTS 表情键未在模型表找到 " + str(k.get("File")))
            if k["Action"] == "TriggerAnimation" and k.get("File") not in anims:
                warnings.append("VTS 动作键未在模型表找到 " + str(k.get("File")))
            tr = k.get("Triggers", {})
            combo = tuple(tr.get("Trigger" + str(i)) for i in (1, 2, 3))
            if any(x not in (None, "", "None", "Unset") for x in combo):
                combos.append(combo)
        if len(combos) != len(set(combos)):
            warnings.append("发现相同的按键组合")
        overlap = set(tracking) & set(destinations)
        if overlap:
            warnings.append("物理与追踪共写 " + ", ".join(sorted(overlap)))
    else:
        warnings.append("未发现同名 vtube.json，未核对 VTS 映射")
    if ids is not None:
        need(used <= ids, "发现未声明的参数 " + str(sorted(used - ids)))
    result = dict(
        model=model.name,
        moc3=files[ref["Moc"]],
        files=files,
        parameters=len(ids) if ids is not None else None,
        textures=len(pngs),
        expressions=len(exp),
        motions=len(anims),
        mappings=len(tracking),
        hotkeys=len(keys),
        physicsGroups=len(groups),
        warnings=warnings,
        core=None,
        liveTest=False,
    )
    if core:
        if not __debug__:
            raise RuntimeError("停用 Python 优化后再做 Core 核验")
        import numpy as np
        from core_probe import Model

        m = Model(moc)
        need(used <= set(m.names), "Core 缺被引用参数")
        if ids is not None:
            need(set(m.names) == ids, "Core 与 CDI 或工程参数不一致")
        pages_in_use = m.arrays["TextureIndices"]
        need(np.all((pages_in_use >= 0) & (pages_in_use < len(pages))), "Core 引用无效图集页")
        if graph is not None:
            m.matches(graph)
        total = 0
        worst = 1.0
        least = None

        def probe(p):
            nonlocal total, worst, least
            m.set(p)
            a = m.area()
            need(
                np.all(np.isfinite(a)) and np.all(a * m.refarea > 0),
                "三角形翻转或坍缩 " + str(p) + " " + str(m.inverted()),
            )
            i = int(np.argmin(a / m.refarea))
            r = float(a[i] / m.refarea[i])
            if r < worst:
                least = [m.ids[m.owner[i]], p]
                worst = r
            total += 1

        probe({})
        for k, i in m.index.items():
            for v in [m.min[i], m.max[i]]:
                probe({k: float(v)})
        corners = [k for k in ("ParamAngleX", "ParamAngleY", "ParamAngleZ") if k in m.index]
        if corners:
            for vals in itertools.product(
                *[[float(v[m.index[k]]) for v in (m.min, m.rest, m.max)] for k in corners]
            ):
                for blink, op in ((0, 0.08), (0.35, 0.16), (1.0, 0.0), (1.0, 0.42)):
                    d = dict(zip(corners, vals))
                    d.update(
                        {
                            k: v
                            for k, v in [
                                ("ParamEyeLOpen", blink),
                                ("ParamEyeROpen", blink),
                                ("ParamMouthOpenY", op),
                            ]
                            if k in m.index
                        }
                    )
                    probe(d)
        result["core"] = dict(
            consistent=m.consistent,
            parameters=m.np,
            drawables=m.nd,
            triangles=len(m.owner),
            vertices=m.total_v,
            poses=total,
            minAreaRatio=worst,
            where=least,
        )
    if snapshot is not None:
        snapshot.update(
            runtime=runtime,
            tracking=set(tracking),
            ids=set(m.names) if core else ids,
            core=m if core else None,
            keys={k["Action"] + "/" + str(k.get("File")) for k in keys},
            actions={"ToggleExpression/" + k for k in exp} | {"TriggerAnimation/" + k for k in anims},
        )
    return result


def digest(record):
    import hashlib

    data = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def protected_files(entry):
    """Only named profiles, their local icon and pinned items. Never serialize their contents."""
    root = entry.parent
    paths = {p.name for p in root.glob("*.vtube.json")}
    pinned = "items_pinned_to_model.json"
    if (root / pinned).exists():
        paths.add(pinned)
    vt = entry.with_name(entry.name.removesuffix(".model3.json") + ".vtube.json")
    if vt.is_file():
        icon = read(confined(root, vt.name))["FileReferences"].get("Icon")
        if icon:
            paths.add(safe_rel(icon).as_posix())
    return {k: sha(confined(root, k)) for k in sorted(paths)}


def core_diff(a, b):
    """Match by ID, preserving information about order, UV and local mesh topology."""
    import numpy as np

    def limits(m, name):
        i = m.index[name]
        return [float(v[i]) for v in (m.min, m.rest, m.max)]

    def diff(m, i, n, j):
        reasons = []
        if not np.array_equal(m.indices[i], n.indices[j]) or len(m.uv[i]) != len(n.uv[j]):
            reasons.append("topology")
        if not np.array_equal(m.uv[i], n.uv[j]):
            reasons.append("uv")
        if m.arrays["TextureIndices"][i] != n.arrays["TextureIndices"][j]:
            reasons.append("texture")
        if m.maskmap[m.ids[i]] != n.maskmap[n.ids[j]] or m.flags[i] != n.flags[j]:
            reasons.append("masksOrFlags")
        for k in sorted(m.orders.keys() & n.orders.keys()):
            if m.orders[k][i] != n.orders[k][j]:
                reasons.append("neutral" + k)
        if m.alphas[i] != n.alphas[j]:
            reasons.append("neutralOpacity")
        if not np.array_equal(m.coords[i], n.coords[j]):
            reasons.append("neutralPosition")
        return reasons

    a.set({})
    b.set({})
    pa, pb = set(a.names), set(b.names)
    da, db = set(a.ids), set(b.ids)
    ai, bi = ({name: i for i, name in enumerate(m.ids)} for m in (a, b))
    limits_changed = {}
    for k in sorted(pa & pb):
        x, y = limits(a, k), limits(b, k)
        if x != y:
            limits_changed[k] = {"before": x, "after": y}
    changes = {}
    for k in sorted(da & db):
        detail = diff(a, ai[k], b, bi[k])
        if detail:
            changes[k] = detail
    return dict(
        parametersRemoved=sorted(pa - pb),
        parametersAdded=sorted(pb - pa),
        limitsChanged=limits_changed,
        parameterOrderSame=a.names == b.names,
        drawablesRemoved=sorted(da - db),
        drawablesAdded=sorted(db - da),
        drawableIdOrderSame=a.ids == b.ids,
        neutralOrderChecks=sorted(a.orders.keys() & b.orders.keys()),
        canvasSame=(a.canvas, a.origin, a.ppu) == (b.canvas, b.origin, b.ppu),
        meshChanges=changes,
    )


def supplemental(folder, runtime, protected, incoming):
    """仅在本地取附加文件摘要，不写出文件名或内容。"""
    root = folder.resolve()
    skip = {safe_rel(p).as_posix().casefold() for p in set(runtime) | set(protected)}
    assigned = {safe_rel(p).as_posix().casefold() for p in incoming}
    ancestors = {d.as_posix().casefold() for p in incoming for d in safe_rel(p).parents}
    stack, seen, extra, conflicts = [root], set(), {}, 0
    while stack:
        for p in stack.pop().iterdir():
            need(not unsafe(p) and p.resolve().is_relative_to(root), "附件目录包含链接或越界路径，停止核对")
            rel = p.relative_to(root).as_posix()
            key = rel.casefold()
            need(key not in seen, "附件目录的路径存在大小写冲突")
            seen.add(key)
            if p.is_dir():
                stack.append(p)
                conflicts += int(key in assigned)
            elif key not in skip:
                need(p.is_file(), "附件目录中存在非常规文件，无法核对")
                extra[rel] = sha(p)
                conflicts += int(key in assigned or key in ancestors)
    return digest(extra), len(extra), conflicts


def compare(current, incoming, *, core=False, graph=None, verify=None, protect_all=False):
    import os

    old, new = get_model(current), get_model(incoming)
    left, right = {}, {}
    a = audit(old, core=core, snapshot=left)
    b = audit(new, graph, core=core, snapshot=right)
    src, dst = left["runtime"], right["runtime"]
    protected = protected_files(old)
    other = protected_files(new)
    changed = {k for k in src.keys() & dst.keys() if src[k] != dst[k]}
    conflicts = {k for k in protected.keys() & other.keys() if protected[k] != other[k]}
    reserved = {k.casefold() for k in protected}
    collisions = sorted(k for k in dst if k.casefold() in reserved and dst[k] != protected.get(k))
    changes = sorted(changed - set(collisions))
    warnings = list(a["warnings"] + b["warnings"])
    if old.name != new.name:
        warnings.append("入口名变化，先确认现用配置引用，不能按同名更新")
    if collisions:
        warnings.append("候选运行资源与现用保护文件冲突，请先解决文件命名")
    ids = right["ids"]
    missing = sorted(left["tracking"] - ids) if ids is not None else None
    lost = sorted((left["keys"] & left["actions"]) - right["actions"])
    if missing:
        warnings.append("现用面捕输出在候选中缺失")
    if lost:
        warnings.append("现用热键的表情或动作引用在候选中缺失")
    if ids is None:
        warnings.append("未取得候选参数清单，无法核对现用输出")
    if not core:
        warnings.append("未检查 Core 参数范围、网格和姿态")
    pair = core_diff(left["core"], right["core"]) if core else None
    if pair:
        if pair["limitsChanged"] or pair["parametersRemoved"]:
            warnings.append("参数范围、默认值或集合有变化，复核现用映射和表情")
        if not pair["drawableIdOrderSame"] or not pair["canvasSame"] or pair["meshChanges"]:
            warnings.append("画布、图层序列或网格有变化，检查道具附着点和遮罩")
    stamp = dict(
        schema=1,
        targetPath=digest(os.path.normcase(str(old))),
        currentRuntime=digest(src),
        incomingRuntime=digest(dst),
        protected=digest(protected),
    )
    checks = None
    prior = read(Path(verify))["fingerprints"] if verify else {}
    extra_count, extra_conflicts = None, None
    if protect_all or "supplemental" in prior:
        need(not verify or "supplemental" in prior, "之前没有附件摘要，请在更新前重新建立基准")
        stamp["supplemental"], extra_count, extra_conflicts = supplemental(old.parent, src, protected, dst)
        if extra_conflicts:
            warnings.append("候选运行路径可能覆盖个人附件或目录，暂停换版，先核对独立副本")
    if verify:
        need(prior.get("schema") == 1, "复验需要同格式的换版前差异报告")
        checks = dict(
            sameTarget=stamp["targetPath"] == prior["targetPath"],
            sameCandidate=stamp["incomingRuntime"] == prior["incomingRuntime"],
            installedMatchesCandidate=stamp["currentRuntime"] == prior["incomingRuntime"],
            protectedUnchanged=stamp["protected"] == prior["protected"],
        )
        if "supplemental" in prior:
            checks["supplementalUnchanged"] = stamp["supplemental"] == prior["supplemental"]
    return dict(
        extraFileCount=extra_count,
        extraConflictCount=extra_conflicts,
        mode="只读核对运行引用和保护文件。未写入模型，未启动宿主。",
        current=a["moc3"],
        incoming=b["moc3"],
        sameEntryName=old.name == new.name,
        reviewBeforeReplacing=changes,
        newReferences=sorted(dst.keys() - src.keys() - set(collisions)),
        notReferencedByCandidate=sorted(src.keys() - dst.keys()),
        keep=sorted(protected),
        conflictingProfile=sorted(conflicts),
        protectedCollisions=collisions,
        currentMappings=a["mappings"],
        currentHotkeys=a["hotkeys"],
        missingCurrentOutputs=missing,
        missingCurrentActions=lost,
        coreDifference=pair,
        testedPoses=[a["core"]["poses"], b["core"]["poses"]] if core else None,
        fingerprints=stamp,
        verification=checks,
        warnings=warnings,
        liveTest=False,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("--graph", help="核对工程图谱。比较时用于候选版本")
    p.add_argument("--core", action="store_true")
    p.add_argument("--compare", help="候选模型，可与 --core 合用")
    p.add_argument("--verify", help="配合 --compare 复查替换前生成的本机差异报告")
    p.add_argument("--protect-all", action="store_true", help="配合 --compare 校验现用目录全部附加文件，复验沿用基准")
    p.add_argument("--out", help="写入一个不存在的 JSON，默认打印概要")
    a = p.parse_args()
    if a.protect_all and not a.compare:
        p.error("--protect-all 需要 --compare 候选模型")
    if a.verify and not a.compare:
        p.error("--verify 需要 --compare 候选模型")
    if a.compare:
        r = compare(a.model, a.compare, core=a.core, graph=a.graph, verify=a.verify, protect_all=a.protect_all)
    else:
        r = audit(a.model, a.graph, a.core)
    if a.out:
        out = Path(a.out).resolve()
        for root in (a.model, a.compare):
            if root and out.is_relative_to(get_model(root).parent):
                raise ValueError("报告请写入独立工作区，避开两个模型目录")
        save(a.out, r)
    print(
        json.dumps({k: (len(v) if k == "files" else v) for k, v in r.items()}, ensure_ascii=False, indent=2)
    )
    if a.compare and (r["extraConflictCount"] or r["protectedCollisions"]):
        raise SystemExit("候选运行文件与现用受保护路径冲突，停止换版")
    if a.verify and not all(r["verification"].values()):
        raise SystemExit("复验不一致，请核对目标、候选和保护文件，勿继续覆盖")


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        KeyError,
        OSError,
        AssertionError,
        TypeError,
        IndexError,
        ImportError,
        RuntimeError,
    ) as e:
        raise SystemExit("未通过 " + type(e).__name__ + " " + str(e))
