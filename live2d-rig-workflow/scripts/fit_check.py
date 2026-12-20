# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""在随躯干转动的截面上，用贴图 Alpha 测量多套服装的比例。"""
import argparse
import csv
import math
from pathlib import Path


def need(ok, message):
    if not ok:
        raise ValueError(message)


def finite(v):
    return type(v) in (int, float) and math.isfinite(v)


def name(v):
    return isinstance(v, str) and bool(v) and v == v.strip()


def validate(data, ids):
    need(isinstance(data, dict) and set(data) == {"parameter", "axis", "levels", "halfWidth", "looks"},
         "请以 fit.json 为模板")
    need(name(data["parameter"]), "换装参数名无效")
    need(finite(data["halfWidth"]) and data["halfWidth"] > 0, "半宽必须是正数")
    axis = data["axis"]
    need(isinstance(axis, list) and len(axis) == 2, "需要两个从上至下的躯干标记")
    for point in axis:
        need(isinstance(point, dict) and set(point) == {"layer", "xy"} and name(point["layer"])
             and point["layer"] in ids, "检查定位图层")
        xy = point["xy"]
        need(isinstance(xy, list) and len(xy) == 2 and all(map(finite, xy)), "标记须为两个文档坐标")
    need(axis[0]["xy"][1] < axis[1]["xy"][1], "纵轴标记须按上、下排列")
    levels = data["levels"]
    need(isinstance(levels, dict) and len(levels) >= 2 and all(name(k) and finite(v) and 0 <= v <= 1
         for k, v in levels.items()) and len(set(levels.values())) == len(levels), "至少两个不同截面，位置在 0 到 1 内")
    looks = data["looks"]
    need(isinstance(looks, list) and len(looks) >= 2, "第一套是参考造型，还需要至少一套待测造型")
    used, values = set(), []
    for i, look in enumerate(looks):
        need(isinstance(look, dict) and {"name", "value", "layers"} <= set(look)
             and set(look) <= {"name", "value", "layers", "limits"}, "造型字段错误")
        v, key, group = look["value"], look["name"], look["layers"]
        need(name(key) and key not in used and finite(v) and all(abs(v - x) > 2.e-6 for x in values),
             "造型名或选择值无效、重复")
        used.add(key)
        values.append(v)
        need(isinstance(group, list) and group and all(name(n) and n in ids for n in group)
             and len(set(group)) == len(group), "检查拼合图层，可能漏填、重复或 ID 不存在 " + key)
        limits = look.get("limits", {})
        need(isinstance(limits, dict) and (i or not limits), "第一套无需设置相对门限")
        for k, band in limits.items():
            need(k in levels and isinstance(band, list) and len(band) == 2 and all(map(finite, band))
                 and 0 < band[0] <= band[1], "比例门限应为该截面的正数区间")
    need(all(p["layer"] in looks[0]["layers"] for p in axis), "纵轴必须取自参考造型已列出的网格")


def section(row):
    """Only the run connected to the torso axis counts. Never measure across an empty centre."""
    c = len(row) // 2
    if not row[c]:
        return None, "open-centre"
    a, b = c, c
    while a > 0 and row[a - 1]:
        a -= 1
    while b + 1 < len(row) and row[b + 1]:
        b += 1
    if a == 0 or b == len(row) - 1:
        return None, "clipped"
    return (a - c - .5, b - c + .5), ""


def compare(edges, ref, limits):
    if edges is None or ref is None:
        return None, "unmeasured"
    ratio = (edges[1] - edges[0]) / (ref[1] - ref[0])
    if limits and not limits[0] <= ratio <= limits[1]:
        return ratio, "width-ratio"
    return ratio, ""


def run(opt):
    import numpy as np
    from arm_check import locate
    from audit import audit, get_model
    from contact import Coverage
    from core_probe import Model
    from pose_input import baseline, checked, pose_rows
    from turn_check import positions
    from workspace import confined, folder, load, save, sha

    class CrossSection(Coverage):
        def xy(self, i):
            return (super().xy(i) - self.pivot) @ self.rotation + .5

    need(0 < opt.threshold <= 1 and 0 < opt.scale < 100000 and 1 <= opt.samples <= 8, "检查阈值、采样与缩放")
    path = get_model(opt.model)
    audit(path)
    refs = load(path)["FileReferences"]
    moc = confined(path.parent, refs["Moc"])
    m = Model(moc)
    plan = load(opt.plan)
    validate(plan, set(m.ids))
    key, looks = plan["parameter"], plan["looks"]
    base = baseline(m, opt)
    need(key not in base, "计划已指定换装参数，请从 --base 移除它")
    for look in looks:
        checked(m, key, look["value"], look["name"])
    poses = [base]
    if opt.csv:
        poses.extend(p for p, _ in pose_rows(m, opt.csv, base))
    need(not any(key in p for p in poses), "姿势表请去掉换装选择列")
    m.set({**base, key: looks[0]["value"]})
    cov = CrossSection(m, path.parent, refs, opt)
    anchors = {str(j): locate(m, cov.ids[p["layer"]], np.array(p["xy"], float)) for j, p in enumerate(plan["axis"])}
    radius = math.ceil(plan["halfWidth"] * cov.mult)
    need(3 <= radius <= 16384, "截面半宽不合适，请调整 scale 与半宽")
    out = folder(opt.out)
    issues, summary, enabled = [], {}, []
    for look in looks:
        enabled.extend([look["name"], k] for k in look.get("limits", {}))
    with (out / "widths.csv").open("x", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["sample", "look", "section", "axisX", "axisY", "left", "right", "width",
                    "referenceWidth", "ratio", "offset", "problem"])
        for sample, pose in enumerate(poses):
            m.set({**pose, key: looks[0]["value"]})
            need(all(m.alphas[idx] >= opt.threshold for idx, _, _ in anchors.values()), "参考纵轴网格已经隐藏")
            points = positions(m, anchors)
            a, b = points["0"], points["1"]
            length = float(np.linalg.norm(b - a))
            need(length * cov.mult > 4, "纵轴投影过短")
            unit = (b - a) / length
            cov.pivot = a * cov.mult
            cov.rotation = np.column_stack(([unit[1], -unit[0]], unit))
            levels = {k: round(v * length * cov.mult) for k, v in plan["levels"].items()}
            need(len(set(levels.values())) == len(levels), "两个截面落在同一行，请增加采样精度")
            lo, hi = min(levels.values()), max(levels.values()) + 1
            rect = (-radius, lo, radius + 1, hi)
            need((hi - lo) * (2 * radius + 1) <= 8000000, "测量范围过大，请增加 scale 或减少采样")
            reference = {}
            for i, look in enumerate(looks):
                label = look["name"]
                m.set({**pose, key: look["value"]})
                need(not m.inverted(), "网格翻面，请先用 stress.py 定位")
                mat = np.zeros((hi - lo, 2 * radius + 1), np.float32)
                for layer in look["layers"]:
                    index = cov.ids[layer]
                    if m.alphas[index] >= opt.threshold:
                        np.maximum(mat, cov.raster(index, rect, set()), out=mat)
                for k, y in levels.items():
                    edges, why = section(mat[y - lo] >= opt.threshold)
                    if edges:
                        edges = tuple(v / cov.mult for v in edges)
                    if not i:
                        reference[k] = edges
                    ref = reference[k]
                    limits = look.get("limits", {}).get(k)
                    ratio, problem = compare(edges, ref, limits)
                    problem = why or problem
                    x0, y0 = a + unit * (y / cov.mult)
                    values = [*edges, edges[1] - edges[0]] if edges else [None] * 3
                    w.writerow([sample, label, k, x0, y0, *values, ref[1] - ref[0] if ref else None,
                                ratio, sum(edges) / 2 if edges else None, problem])
                    if problem:
                        issues.append(dict(sample=sample, look=label, section=k, issue=problem, ratio=ratio, limits=limits))
                    if ratio is not None:
                        record = summary.setdefault(label, {}).setdefault(k, dict(min=ratio, max=ratio, n=0))
                        record.update(min=min(record["min"], ratio), max=max(record["max"], ratio), n=record["n"] + 1)
    status = "review" if issues else ("within-selected-limits" if enabled else "measurements-only")
    textures = {k: sha(confined(path.parent, k)) for k in refs["Textures"]}
    save(out / "summary.json", dict(status=status, moc3=sha(moc), plan=sha(opt.plan), textures=textures,
         input=sha(opt.csv) if opt.csv else None, reference=base, poses=len(poses), axisLook=looks[0]["name"],
         measuredRatios=summary, issues=issues, limitedSections=enabled, stepPx=1. / cov.mult, threshold=opt.threshold,
         note="横坐标相对参考纵轴，单位为文档像素。只量指定层的 Alpha 联集与中轴相连的区段。"
              "未检查透视、外层遮挡、纹理重影与接缝。第 0 项是所选基准。"))
    print(status, len(poses), "组姿势", len(looks), "套造型", len(levels), "个截面", len(issues), "项待复核")
    if issues:
        raise SystemExit("需复核截面，详见 widths.csv 和 summary.json")


if __name__ == "__main__":
    from pose_input import add_base
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("plan", type=Path)
    p.add_argument("out")
    p.add_argument("--csv")
    p.add_argument("--threshold", type=float, default=.5)
    p.add_argument("--scale", type=float, default=1., help="每个格子对应的文档像素数")
    p.add_argument("--samples", type=int, default=1, help="每格单轴采样数")
    add_base(p)
    run(p.parse_args())
