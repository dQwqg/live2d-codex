# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""用 Core 重放指定服装与姿势，查漏层、串衣和应持续可见的替换组。"""
import argparse
import csv
import math
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(value, name):
    require(type(value) in (float, int) and math.isfinite(value), name + " 须为有限数字")
    return float(value)


def id_list(items, ids, label, allow_empty=False):
    require(isinstance(items, list) and (allow_empty or items), label + " 应为 ID 列表")
    require(all(isinstance(s, str) and s in ids for s in items), label + " 有未知图层 ID")
    require(len(items) == len(set(items)), label + " 有重复 ID")
    return set(items)


def parse(data, ids):
    require(isinstance(data, dict) and set(data) == {"parameter", "on", "off", "looks"},
            "请使用 wardrobe.json 的顶层字段")
    name = data["parameter"]
    require(isinstance(name, str) and name.strip() == name and name, "选择参数名无效")
    hi, lo = number(data["on"], "on"), number(data["off"], "off")
    require(0 <= lo < hi <= 1, "阈值应满足 0 ≤ off < on ≤ 1")
    require(isinstance(data["looks"], list) and len(data["looks"]) >= 2, "至少需要两套服装")
    names, values, pool, out = set(), set(), set(), []
    for item in data["looks"]:
        require(isinstance(item, dict) and {"name", "value", "show"} <= set(item)
                and set(item) <= {"name", "value", "show", "hide", "any"}, "检查每套造型字段")
        k, v = item["name"], number(item["value"], "value")
        require(isinstance(k, str) and k and k.strip() == k and k not in names and v not in values,
                "造型名和选择值均应唯一")
        require(all(abs(v - old) > 2.e-6 for old in values), "选择值间距过小")
        names.add(k)
        values.add(v)
        on = id_list(item["show"], ids, k + " show")
        off = id_list(item.get("hide", []), ids, k + " hide", True)
        groups = item.get("any", [])
        require(isinstance(groups, list), k + " any 应为多组列表")
        groups = [id_list(g, ids, k + " any") for g in groups]
        tagged = on | off
        require(on.isdisjoint(off), k + " 图层同时要求开关")
        for g in groups:
            require(len(g) > 1 and g.isdisjoint(tagged), k + " 替换组不足两层或重复归组")
            tagged.update(g)
        pool.update(tagged)
        out.append((k, v, on, groups))
    # An ID is permitted in shared looks only when listed in each of them.
    # An optional group never implies that every one of its members must be visible.
    return name, hi, lo, [(k, v, on, pool.difference(on, *groups), groups)
                          for k, v, on, groups in out], sorted(pool)


def evaluate(look, alpha, hi, lo):
    _, _, on, off, groups = look
    for k in sorted(on | off | set().union(*groups)):
        a = number(alpha[k], k)
        require(-1.e-6 <= a <= 1.000001, "透明度超界 " + k)
        if k in on and a + 1.e-6 < hi:
            yield "missing", k, a
        if k in off and a - 1.e-6 > lo:
            yield "leak", k, a
    for g in groups:
        a = max(alpha[k] for k in g)
        if a + 1.e-6 < hi:
            yield "handoff", "|".join(sorted(g)), a


def select(looks, value):
    hits = [g for g in looks if abs(value - g[1]) <= 1.e-6]
    return hits[0] if len(hits) == 1 else None


def run(opt):
    from audit import get_model, audit
    from core_probe import Model
    from pose_input import checked, pose_rows, baseline
    from workspace import confined, folder, load, save, sha
    model = get_model(opt.model)
    audit(model)
    ref = load(model)["FileReferences"]
    moc = confined(model.parent, ref["Moc"])
    m = Model(moc)
    base = baseline(m, opt)
    key, hi, lo, looks, pool = parse(load(opt.plan), set(m.ids))
    require(key in m.index and key not in base, "选择参数必须存在，不能再被 --base 固定")
    for k, v, *_ in looks:
        checked(m, key, v, k)
    path = opt.timeline or opt.csv
    rows = [p for p, row in pose_rows(m, path, base, continuous=bool(opt.timeline))] if path else []
    require(all((key in p) == bool(opt.timeline) for p in rows),
            "--csv 应去掉服装选择列。若需保留原始切换，用 --timeline 并包含选择列")
    if opt.timeline:
        tasks = ((i, select(looks, p[key]), p) for i, p in enumerate(rows, 1))
    else:
        tasks = ((i, look, dict(p, **{key: look[1]})) for look in looks
                 for i, p in enumerate([base, *rows]))
    out = folder(opt.out)
    at = {k: m.ids.index(k) for k in pool}
    counts = {k: 0 for k, *_ in looks}
    failures = {}
    n = 0
    with (out / "opacity.csv").open("x", newline="", encoding="utf-8-sig") as tab, \
            (out / "issues.csv").open("x", newline="", encoding="utf-8-sig") as issue:
        log, err = csv.writer(tab), csv.writer(issue)
        log.writerow(["sample", "look", key, *pool])
        err.writerow(["sample", "look", "issue", "drawable", "value"])
        for i, group, pose in tasks:
            n += 1
            m.set(pose)
            alpha = {k: float(m.alphas[index]) for k, index in at.items()}
            name = group[0] if group else ""
            log.writerow([i, name, pose[key], *alpha.values()])
            if group:
                counts[name] += 1
                problems = evaluate(group, alpha, hi, lo)
            else:
                problems = [("unclassified", key, pose[key])]
            for kind, part, value in problems:
                failures[kind] = failures.get(kind, 0) + 1
                err.writerow([i, name, kind, part, value])
        for name, count in counts.items():
            if count == 0:
                failures["untested"] = failures.get("untested", 0) + 1
                err.writerow(["", name, "untested", "", 0])
    save(out / "summary.json", dict(moc3=sha(moc), model=sha(model), plan=sha(opt.plan),
         input=sha(path) if path else None, reference=base, selector=key, on=hi, off=lo,
         mode="timeline" if opt.timeline else ("matrix" if opt.csv else "neutral-only"),
         poses=n, samples=counts, failures=failures, monitored=pool,
         outsidePlan=sorted(set(m.ids).difference(pool)), measuredPass=not failures,
         note="仅检查列入计划的网格透明度。矩阵第 0 项是该服装基准，时间线从 1 开始。"
              "中间选择值须查实际渲染，未归类不予放行。替换组取最大透明度，重影、接缝和画风需另查。"))
    print("姿势", n, "受测图层", len(pool), "异常", failures)
    if failures:
        raise SystemExit("服装可见性检查未通过，详见 issues.csv")


if __name__ == "__main__":
    from pose_input import add_base
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("plan", type=Path)
    parser.add_argument("out")
    add_base(parser)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--csv", help="不含选择参数的动作表，每套服装重放相同输入")
    group.add_argument("--timeline", help="含选择列，按实测顺序重放")
    run(parser.parse_args())
