# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""用 stress.py 的连续采样检查一侧手臂。仅标准库，阈值由具体项目提供。"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

ROLES = ("shoulder", "elbow", "wrist", "palm")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def angle(v):
    return math.degrees(math.atan2(v[1], v[0]))


def wrap(deg):
    return (deg + 180.) % 360. - 180.


def delta(a, b):
    return (a[0] - b[0], a[1] - b[1])


def choose_anchor(found, visible, prior, orders):
    """相近透明度优先沿用上一帧。提供逐帧顺序时，按重叠处的可见贡献估计。"""
    epsilon = 1.e-6
    ranked = [(min(1., max(0., a)), key, xy) for a, key, xy in found]
    if orders is not None:
        ranked.sort(key=lambda row: orders[row[1]], reverse=True)
        layers = [orders[k] for a, k, _ in ranked if a > 0]
        require(len(layers) == len(set(layers)), "同组多个可见标记使用相同渲染顺序，请确认每个替换层只设一个标记")
    scored = []
    through = 1.
    for a, key, xy in ranked:
        if a > 0 and a + epsilon >= visible:
            scored.append((a * through, key, xy))
        if orders is not None:
            through *= 1. - a
    if not scored:
        return None
    peak = max(q[0] for q in scored)
    tied = [q for q in scored if peak - q[0] <= epsilon]
    _, key, xy = min(tied, key=lambda q: (q[1] != prior, q[1]))
    return key, xy, len(scored) > 1


def inspect(rows, fps, visible, prefix="", *, max_step=None, max_turn=None, max_return=None,
            min_travel=None, min_forearm=None, max_upper_error=None, min_palm=None, max_switch=None):
    require(math.isfinite(fps) and fps > 0 and 0 < visible <= 1, "帧率须为正，可见阈值须在 (0,1] 内")
    limits = dict(step=max_step, turn=max_turn, returnError=max_return, travel=min_travel,
                  forearmRatio=min_forearm, upperError=max_upper_error, palmRatio=min_palm, handoff=max_switch)
    for name, v in limits.items():
        require(v is None or (math.isfinite(v) and v >= 0), "门限非法 " + name)
    require(max_turn is None or max_turn <= 180, "角度门限不能超过 180°")
    peaks, failures, trace, switches = {}, [], [], []
    prev = first = None
    initial = []

    def check(j, key, value, minimum=False):
        require(math.isfinite(value), "计算结果不是有限数 " + key)
        if key not in peaks or ((value < peaks[key]["value"]) if minimum else (value > peaks[key]["value"])):
            peaks[key] = {"sample": j, "value": value}
        bound = limits.get(key)
        if bound is not None and ((value < bound) if minimum else (value > bound)):
            failures.append([j, key, value])

    for i, row in enumerate(rows):
        require(None not in row and None not in row.values(), "列数错误")
        if i == 0:
            fields = set(row)
            require({"sample", "test"} <= fields, "缺少 sample 或 test")
            groups = {}
            for role in ROLES:
                stem = prefix + role
                ids = sorted({s.rsplit(".", 1)[0] for s in fields
                              if s.rsplit(".", 1)[0] == stem or s.rsplit(".", 1)[0].startswith(stem + "_")})
                require(ids and all({k+".x", k+".y", k+".opacity"} <= fields for k in ids),
                        "缺少完整锚点 " + stem)
                groups[role] = ids
            order_cols = {k+".order" for ids in groups.values() for k in ids}
            ordered = bool(order_cols & fields)
            require(not ordered or order_cols <= fields, "渲染顺序列缺失，请重新采样")
        require(set(row) == fields and int(row["sample"]) == i, "样本必须从 0 起连续")
        require(row["test"] in (("default", "reference") if i == 0 else ("csv",)),
                "第 0 项应为基准，之后只接受同一次连续动作的 CSV 数据")
        if "invalidTriangles" in fields:
            require(int(row["invalidTriangles"]) == 0, "先修复几何异常，样本 " + str(i))
        points, active, overlap = [], [], []
        for role in ROLES:
            found = []
            for key in groups[role]:
                x, y, a = (float(row[key+"."+s]) for s in ("x", "y", "opacity"))
                require(math.isfinite(x) and math.isfinite(y) and -1.e-6 <= a <= 1.000001,
                        "坐标或透明度异常 " + str(i) + " " + key)
                found.append((a, key, (x, y)))
            orders = None
            if ordered:
                orders = {}
                for key in groups[role]:
                    value = str(row[key+".order"])
                    require(value.isascii() and value.isdigit(), "渲染顺序须为非负整数 " + key)
                    orders[key] = int(value)
            prior = (prev[3] if prev else initial)[len(active)] if i else None
            picked = choose_anchor(found, visible, prior, orders)
            require(picked is not None, "没有可见锚点，样本 %d %s" % (i, role))
            name, xy, multiple = picked
            if multiple:
                overlap.append(role)
            points.append(xy)
            active.append(name)
        s, e, w, p = points
        u, v, h = delta(e, s), delta(w, e), delta(p, w)
        lengths = [math.hypot(*x) for x in (u, v, h)]
        require(min(lengths) > 0 and all(math.isfinite(q) for q in lengths),
                "关节重合，投影角度不可测，样本 " + str(i))
        if not i:
            upper, fore, palm = lengths
            rest = [delta(q, s) for q in points[1:]]
            initial = active
            continue
        local = [delta(q, s) for q in points[1:]]
        if first is None:
            first = local
        elbow = wrap(angle(v) - angle(u))
        wrist = wrap(angle(h) - angle(v))
        step = turn = 0.
        separation = None
        if prev:
            step = max(math.dist(a, b) for a, b in zip(local, prev[0])) / upper
            turn = abs(wrap(wrist - prev[1]))
            check(i, "step", step)
            check(i, "turn", turn)
            check(i, "elbowTurn", abs(wrap(elbow - prev[2])))
            if prev[3] != active:
                # Compare old and new anchors transformed at the exact same input.
                # Hidden-layer geometry exists but may be deliberately parked by the rig.
                distances = {}
                for role, old, new, now in zip(ROLES, prev[3], active, points):
                    if old != new:
                        old_xy = (float(row[old+".x"]), float(row[old+".y"]))
                        distances[role] = math.dist(old_xy, now)/upper
                separation = max(distances.values())
                check(i, "handoff", separation)
                switches.append(dict(sample=i, before=prev[3], after=active, step=step, turn=turn,
                                     samePoseOffset=distances))
        prev = local, wrist, elbow, active
        change = abs(lengths[0] / upper - 1.)
        fore_ratio = lengths[1] / fore
        check(i, "palmRatio", lengths[2]/palm, True)
        check(i, "upperError", change)
        check(i, "forearmRatio", fore_ratio, True)
        check(i, "maxForearmRatio", fore_ratio)
        check(i, "travelPeak", math.dist(local[1], first[1]) / upper)
        trace.append([i, (i-1)/fps, *active, "|".join(overlap), change, fore_ratio, elbow, wrist, step, turn, lengths[2]/palm, separation])
    require(len(trace) >= 3, "至少需要基准和连续三帧。不要把不同动作拼成一段")
    if max_switch is not None and not switches:
        failures.append([i, "handoffNotObserved", 0])
    check(i, "returnError", max(math.dist(a, b) for a, b in zip(local, rest)) / upper)
    check(peaks["travelPeak"]["sample"], "travel", peaks.pop("travelPeak")["value"], True)
    return dict(frames=len(trace), selection="layer-contribution" if ordered else "opacity", fps=fps, prefix=prefix, visible=visible, limits=limits,
                initial=initial, final=active, switches=switches, peaks=peaks, failures=failures,
                simultaneous=[r[0] for r in trace if r[6]], tested=[k for k,v in limits.items() if v is not None],
                status="review" if failures else ("measured" if all(v is None for v in limits.values()) else "within-selected-limits"),
                note="第 0 项只作比例和回位基准。位移先减肩点，再除以基准上臂长。角度为二维投影，逐帧最短差。手掌投影过短或换图标点不一致时先复核，隐藏网格可能停放在画外。"
                     "同组多层可见不一定重影，需复看切换前后实画。每段采用同一帧率，不能据此判定美术或直播通过。"), trace


def run(args):
    with args.csv.open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        headers = rd.fieldnames or []
        require(headers and all(headers) and len(headers) == len(set(headers)), "CSV 表头缺失或重复")
        report, trace = inspect(rd, args.fps, args.visible, args.prefix, max_step=args.max_step,
            max_turn=args.max_turn, max_return=args.max_return, min_travel=args.min_travel,
            min_forearm=args.min_forearm, max_upper_error=args.max_upper_error,
            min_palm=args.min_palm, max_switch=args.max_switch)
    report["sourceSha256"] = hashlib.sha256(args.csv.read_bytes()).hexdigest()
    companion = args.csv.with_name("stress.json")
    if args.csv.name == "samples.csv" and companion.is_file():
        meta = json.loads(companion.read_text(encoding="utf-8-sig"))
        if "sampleSha256" in meta:
            require(meta["sampleSha256"] == report["sourceSha256"], "samples.csv 与 stress.json 不匹配")
            require(meta.get("total") == report["frames"] + 1, "与几何采样帧数不符")
            if "renderOrder" in meta:
                require(meta["renderOrder"] == (report["selection"] == "layer-contribution"), "渲染顺序与采样记录不符")
            report["capture"] = {k:meta[k] for k in ("moc3", "reference", "csvSha256", "pointsSha256")}
    from workspace import folder, save
    out = folder(args.out)
    with (out / "joints.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["sample","seconds",*ROLES,"overlap","upperError","forearmRatio",
                         "elbowDeg","wristDeg","step","turnDeg","palmRatio","samePoseOffset"])
        writer.writerows(trace)
    save(out / "summary.json", report)
    print(report["status"], len(trace), "帧，换层", len(report["switches"]), "次，超限", len(report["failures"]), "项")
    if report["failures"]:
        raise SystemExit("存在超限帧，详见 summary.json 与 joints.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--fps", type=float, required=True)
    parser.add_argument("--visible", type=float, required=True, help="每组至少一个锚点达到该透明度")
    parser.add_argument("--prefix", default="", help="如 l_ 或 r_。一段只测一侧")
    for key in ("max-step", "max-turn", "max-return", "min-travel", "min-forearm", "max-upper-error", "min-palm", "max-switch"):
        parser.add_argument("--" + key, type=float)
    run(parser.parse_args())
