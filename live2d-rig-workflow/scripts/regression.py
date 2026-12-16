# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""检查同组表情的覆盖关系，生成不写物理输出的测试轨迹。只在本地读写。"""
import argparse
import csv
import itertools
import math

from audit import get_model
from materials import need
from workspace import confined, folder, load, save

DRIVERS = {"ParamEyeLOpen", "ParamEyeROpen", "ParamMouthOpenY", "ParamMouthForm"}


def render_plan(model, excluded):
    path = get_model(model)
    ref = load(path)["FileReferences"]
    blocked = set(DRIVERS)
    vt = path.with_name(path.name.removesuffix(".model3.json") + ".vtube.json")
    if vt.exists():
        config = load(confined(path.parent, vt.name))
        blocked.update(q.get("OutputLive2D") for q in config.get("ParameterSettings", []))
    if ref.get("Physics"):
        physics = load(confined(path.parent, ref["Physics"]))
        for group in physics["PhysicsSettings"]:
            blocked.update(q["Destination"]["Id"] for q in group["Output"])
    states = {}
    problems = []
    seen = set()
    for desc in ref.get("Expressions", []):
        name = desc["Name"]
        need(name and name not in seen, "表情名为空或重复")
        seen.add(name)
        if name in excluded:
            continue
        result = {}
        for p in load(confined(path.parent, desc["File"]))["Parameters"]:
            key, value = p["Id"], p["Value"]
            need(key not in result and type(value) in (float, int) and math.isfinite(value), "重复或无效的参数")
            if key in blocked or p.get("Blend", "Add") != "Overwrite":
                problems.append([name, key, "占用跟踪或物理通道，或没有使用覆盖模式"])
            result[key] = value
        need(result, "空表情 " + name)
        states[name] = result
    need(not excluded - seen, "未找到排除项 " + str(sorted(excluded - seen)))
    need(states, "没有要检查的表情")
    keys = sorted(set().union(*(set(row) for row in states.values())))
    for name, state in states.items():
        missing = sorted(set(keys) - set(state))
        if missing:
            problems.append([name, missing, "同组控制量缺失"])
    return states, problems


def run(opt):
    states, problems = render_plan(opt.model, set(opt.exclude))
    dest = folder(opt.out)
    save(dest / "conflicts.json", problems)
    need(not problems, "先查看 conflicts.json，确认覆盖组与输入归属")
    cases = [(1, 1, 0, 0), (0, 0, 0, 0), (0.1, 1, 0.08, -0.35), (1, 0.43, 0.66, 0.5)]
    driver_names = ["ParamEyeLOpen", "ParamEyeROpen", "ParamMouthOpenY", "ParamMouthForm"]
    fields = driver_names + sorted(next(iter(states.values())))
    n = 0
    with (dest / "pairs.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["from", "to", "case", *fields])
        writer.writeheader()
        for a, b in itertools.product(states, repeat=2):
            for i, values in enumerate(cases):
                drivers = dict(zip(driver_names, values))
                current = {**drivers, **states[a], **states[b]}
                need(current == {**drivers, **states[b]}, "状态残留")
                writer.writerow({"from": a, "to": b, "case": i, **current})
                n += 1
    with (dest / "face.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(driver_names)
        for value in (1, 0.65, 0.32, 0.10, 0, 0.10, 0.35, 0.70, 1):
            writer.writerow([value, value, 0, 0])
        for shape in (0, -0.8, 0.8):
            for value in (0, 0.045, 0.12, 0.25, 0.48, 0.75, 1):
                writer.writerow([1, 1, value, shape])
    save(dest / "counts.json", dict(expressions=len(states), stableStates=n, facePoses=30))
    print("已检查覆盖规则并写入稳定状态", n, "组。未播放宿主淡入淡出。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("out")
    parser.add_argument("--exclude", nargs="*", default=[], help="独立开关的 Name，区分大小写")
    run(parser.parse_args())
