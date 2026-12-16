# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""用同一轨迹比较两版 MOC。输出逐帧数据、分段范围和可离线查看的对照报告。"""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from audit import get_model, unique
from core_probe import Model
from materials import need
from turn_check import bind_points, positions
from workspace import ROOT, confined, folder, fresh, load, save, sha

PAIRS = (("orbit_a", "orbit_b"), ("shoulder_l", "shoulder_r"),
         ("neck_top", "neck_root"), ("neck_a", "neck_b"))
ANGLES = ("eyeRoll", "bodyRoll", "headVsBody", "crownRoll", "crownVsEyes")
RESERVED = {"face", "gap", "upper"}


def table(file):
    with Path(file).open(encoding="utf-8-sig", newline="") as f:
        records = csv.reader(f, strict=True)
        header = next(records, [])
        need(header and all(header), "缺 CSV 列名")
        unique(header, "CSV 列")
        rows = []
        for n, row in enumerate(records, 2):
            need(len(row) == len(header) and all(k.strip() for k in row), f"CSV 第 {n} 行缺值或列数错误")
            rows.append(dict(zip(header, row)))
    need(rows, "空 CSV")
    return header, rows


def trajectory(file):
    columns, rows = table(file)
    headers = set(columns) - {"frame"}
    need(headers and len(rows) >= 2, "至少需要一个参数和两帧数据")
    for i, row in enumerate(rows):
        if "frame" in row:
            need(row.pop("frame") == str(i), f"frame 必须从 0 连续递增，预期 {i}")
        for k, raw in row.items():
            v = float(raw)
            need(math.isfinite(v), f"第 {i} 帧含非有限数 {k}")
            row[k] = v
    return headers, rows


def check_domain(m, names, rows, full=False):
    missing = names - set(m.names)
    need(not missing, "模型没有轨迹列 " + str(sorted(missing)))
    if full:
        need(names == set(m.names), "双轨模式请给两份完整的逐帧实际参数")
    limits = {k: (float(m.min[m.index[k]]), float(m.max[m.index[k]])) for k in names}
    for f, row in enumerate(rows):
        for k, value in row.items():
            lo, hi = limits[k]
            need(lo <= value <= hi or lo <= float(np.float32(value)) <= hi,
                 f"第 {f} 帧 {k} 超限，拒绝静默截断")


def trajectories(a, b, track, second=None, drivers=None):
    need(bool(second) == bool(drivers), "--after-track 与 --drivers 必须一起提供")
    keys, one = trajectory(track)
    check_domain(a, keys, one, bool(second))
    if not second:
        check_domain(b, keys, one)
        common = set(a.names) & set(b.names)
        different = {k for k in common - keys if a.rest[a.index[k]] != b.rest[b.index[k]]}
        need(not different, "省略参数的默认值不同，需明写同一个输入 " + str(sorted(different)))
        return one, one, dict(
            mode="shared", columns=len(keys), frames=len(one),
            defaultsBefore=sorted(set(a.names) - keys), defaultsAfter=sorted(set(b.names) - keys),
            explanation="两版回放同一份参数表。未提供的参数取各自默认值。未再次求解物理。",
        )
    other, two = trajectory(second)
    name_set, controls = trajectory(drivers)
    check_domain(b, other, two, True)
    need(len(one) == len(two) == len(controls), "两份实际轨迹和原始输入帧数必须相同")
    need(name_set <= keys & other, "某些驱动列无法在两边找到")
    for i, (r1, r2, rc) in enumerate(zip(one, two, controls)):
        for k, value in rc.items():
            need(all(math.isclose(row[k], value, rel_tol=1.e-6, abs_tol=1.e-6) for row in (r1, r2)),
                 f"第 {i} 帧驱动列 {k} 与输入不一致，请检查限幅、预热、采样和写入顺序")
    return one, two, dict(
        mode="paired", drivers=sorted(name_set), frames=len(one),
        explanation="分别回放两份实测参数。仅核对指定驱动列与原输入逐帧一致。未再次求解物理。",
    )


def clips(file, count, metrics):
    if not file:
        return [dict(clip="全部", first=0, last=count-1, primary=metrics[0])]
    head, rows = table(file)
    need(head in (["clip", "first", "last"], ["clip", "first", "last", "primary"]),
         "分段表头应为 clip,first,last 或增加 primary 列")
    unique((r["clip"] for r in rows), "片段名")
    start = 0
    for row in rows:
        need(row["clip"][0].isalnum() and len(row["clip"]) <= 80 and row["clip"].isprintable(),
             "分段名须简短清晰，以文字或数字开头")
        row["first"], row["last"] = int(row["first"]), int(row["last"])
        need(start == row["first"] < row["last"] < count, "分段应从 0 连续覆盖，含首尾且各至少两帧")
        start = row["last"] + 1
        row.setdefault("primary", metrics[0])
        need(row["primary"] in metrics, "分段首选指标不存在 " + row["primary"])
    need(start == count, "分段应覆盖到最后一帧")
    return rows


class Sample:
    def __init__(self, model, marks):
        entry = get_model(model)
        doc = load(entry)
        path = confined(entry.parent, doc["FileReferences"]["Moc"])
        self.sha = sha(path)
        self.m = Model(path)
        self.bindings = bind_points(self.m, marks, required=(), groups=PAIRS)
        self.neutral = positions(self.m, self.bindings)
        need(not RESERVED.intersection(self.neutral), "标记名不能使用 face、gap 或 focus")
        for a, b in PAIRS[:2]:
            if a in self.neutral:
                need(self.neutral[a][0] < self.neutral[b][0], "眼眶和肩点按画面左至右标记 " + a + ", " + b)

    def replay(self, track, reference):
        data = {name: [] for name in self.neutral}
        hidden = set()
        for row in track:
            self.m.set(row)
            pose = positions(self.m, self.bindings)
            for name, v in pose.items():
                data[name].append(v)
                if self.m.alphas[self.bindings[name][0]] <= 1.e-4:
                    hidden.add(name)
        points = {name: np.vstack([self.neutral[name], *vec]) for name, vec in data.items()}
        values = metrics(points, reference)
        need(all(np.isfinite(v).all() for v in values.values()), "结果含非有限数")
        return values, sorted(hidden)


def metrics(p, reference):
    """Prepend the rest pose so the first *measured* frame need not be neutral."""
    def delta(x):
        return x[1:] - x[0]

    def length(v):
        r = np.linalg.norm(v, axis=1)
        need(np.min(r) > 1.e-6, "方向或长度的两个标记重合")
        return r

    def roll(v):
        length(v)
        return delta(np.degrees(np.unwrap(np.arctan2(v[:, 1], v[:, 0]))))

    out = {}
    if reference:
        need(reference in p and reference != "nose" and "nose" in p, "相对位移需要鼻尖和另一个有效参考点")
        out["faceX"], out["faceY"] = delta(p["nose"] - p[reference]).T
    if "orbit_a" in p:
        out["eyeRoll"] = roll(p["orbit_b"] - p["orbit_a"])
        center = (p["orbit_a"] + p["orbit_b"]) * 0.5
        if "crown" in p:
            out["crownRoll"] = roll(p["crown"] - center)
            out["crownVsEyes"] = out["crownRoll"] - out["eyeRoll"]
    if "shoulder_l" in p:
        out["bodyRoll"] = roll(p["shoulder_r"] - p["shoulder_l"])
        if "orbit_a" in p:
            out["headVsBody"] = out["eyeRoll"] - out["bodyRoll"]
    if "waist" in p and reference:
        out["upperX"], out["upperY"] = delta(p[reference] - p["waist"]).T
    if "neck_top" in p:
        out["neckLength"] = delta(length(p["neck_root"] - p["neck_top"]))
    if "neck_a" in p:
        out["neckWidth"] = delta(length(p["neck_a"] - p["neck_b"]))
    if "collar" in p and "chin" in p:
        out["gapY"] = delta((p["collar"] - p["chin"])[:, 1])
    for name, v in p.items():
        need(name + "X" not in out and name + "Y" not in out, "与统计字段同名 " + name)
        out[name + "X"], out[name + "Y"] = delta(v).T
    return out


def summarize(before, after, spans, floors):
    out = []
    for s in spans:
        start, end = s["first"], s["last"]
        for name in before:
            unit = "deg" if name in ANGLES else "px"
            a, b = [values[name][start:end+1] for values in (before, after)]
            x, y = float(np.ptp(a)), float(np.ptp(b))
            floor = floors[unit]
            coeff = None
            if min(x, y) > floor:
                coeff = float(np.corrcoef(a, b)[0, 1])
            out.append(dict(
                clip=s["clip"], first=start, last=end, metric=name, unit=unit,
                before=x, after=y, change=y-x, gain=y/x if x > floor else None,
                correlation=coeff, largestDeltaFrame=start + int(np.argmax(abs(b-a))),
                beforeMinFrame=start + int(a.argmin()), beforeMaxFrame=start + int(a.argmax()),
                afterMinFrame=start + int(b.argmin()), afterMaxFrame=start + int(b.argmax()),
            ))
    return out


def write_csv(path, rows):
    with path.open("x", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: round(v, 7) if isinstance(v, float) else v for k, v in r.items()})


def render_report(report, before, after, spans):
    payload = dict(
        **{k: report[k] for k in ("fps", "clips", "labels", "reference", "floors", "hidden", "track")},
        video=bool(report["video"]),
        series={k: [np.round(v[k], 5).tolist() for v in (before, after)] for k in before},
        ranges=spans,
    )
    template = (ROOT / "assets/motion-report.html").read_text("utf-8-sig")
    key = "@@MOTION_DATA@@"
    need(template.count(key) == 1, "缺少完整报告模板")
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return template.replace(key, text.replace("<", r"\u003c").replace("&", r"\u0026"))


def probe_video(file, fps, count):
    """Match every presented frame to a fixed-rate zero-based timeline before copying."""
    import os
    import shutil
    import subprocess

    video = Path(file).resolve()
    need(video.is_file() and video.suffix.lower() == ".mp4", "--video 需要本地 MP4")
    tool = os.getenv("FFPROBE")
    if not tool:
        ff = Path(os.getenv("FFMPEG", ""))
        if ff.is_absolute() and ff.is_file():
            sibling = ff.with_name("ffprobe" + ff.suffix)
            if sibling.is_file():
                tool = str(sibling)
    if not tool:
        tool = shutil.which("ffprobe")
    need(tool and Path(tool).is_absolute() and Path(tool).is_file(), "请指定可信的 FFPROBE 绝对路径")
    fingerprint = sha(video)
    q = subprocess.run([
        tool, "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
        "-select_streams", "v:0", "-show_entries",
        "stream=duration,codec_name:frame=best_effort_timestamp_time",
        "-of", "json", "-i", str(video),
    ], capture_output=True, timeout=300)
    need(q.returncode == 0 and not q.stderr.strip(), "ffprobe 无法完整读取视频")
    meta = json.loads(q.stdout)
    frames = meta.get("frames", [])
    need(len(frames) == count, "视频帧数与轨迹不一致，请用同一条无片头、无变速的等帧率对比片")
    dt = [abs(float(v["best_effort_timestamp_time"]) * fps - i) for i, v in enumerate(frames)]
    need(all(error <= 0.05 for error in dt), "视频时间戳偏差超过 0.05 帧，请检查起点、帧率和抽帧")
    stream = meta["streams"][0]
    need(abs(float(stream["duration"]) * fps - count) < 0.5, "视频流时长不匹配")
    return dict(file="comparison.mp4", sha256=fingerprint, frames=count, codec=stream["codec_name"],
                maxTimingErrorFrames=max(dt))


def run(opt):
    need(math.isfinite(opt.fps) and 0 < opt.fps <= 240, "请填写与采样一致的 fps")
    floors = dict(px=opt.floor_px, deg=opt.floor_deg)
    need(all(math.isfinite(v) and v >= 0 for v in floors.values()), "倍率分母下限需为非负有限数")
    out = fresh(opt.out)
    for model in (opt.current, opt.candidate):
        need(not out.is_relative_to(get_model(model).parent), "输出应位于模型目录外")
    before = Sample(opt.current, opt.points)
    after = Sample(opt.candidate, opt.after_points or opt.points)
    need(before.neutral.keys() == after.neutral.keys(), "两份标记表的有效标记名应一致")
    need(before.m.canvas == after.m.canvas, "画布尺寸不同。先核对尺度和取景，不直接比较像素")
    ref = opt.reference
    if ref is None and {"collar", "nose"} <= before.neutral.keys():
        ref = "collar"
    one, two, info = trajectories(before.m, after.m, opt.track, opt.after_track, opt.drivers)
    video = probe_video(opt.video, opt.fps, len(one)) if opt.video else None
    a, hidden_a = before.replay(one, ref)
    b, hidden_b = after.replay(two, ref)
    spans = clips(opt.segments, len(one), list(a))
    rows = summarize(a, b, spans, floors)
    digests = {k: sha(v) for k, v in vars(opt).items()
               if k in ("points", "track", "segments", "after_points", "after_track", "drivers") and v}
    neutral = {k: [m.neutral[k].tolist() for m in (before, after)] for k in before.neutral}
    report = dict(
        labels=opt.labels, fps=opt.fps, track=info, clips=spans, reference=ref, floors=floors,
        modelHashes=[before.sha, after.sha], inputs=digests, neutral=neutral,
        hidden=[hidden_a, hidden_b], canvas=before.m.canvas, metrics=list(a), liveTest=False, video=video,
        scope="中性姿态起算，画布向右和向下为正，正角为顺时针。列出峰峰值与最大差异帧。"
              "跟踪几何，未处理遮挡与最终渲染。hidden 仅提示本层透明度曾接近零。",
    )
    html = render_report(report, a, b, rows)
    frames = []
    for i in range(len(one)):
        row = dict(frame=i, time=i/opt.fps)
        for name in a:
            row["before_" + name] = float(a[name][i])
            row["after_" + name] = float(b[name][i])
        frames.append(row)
    folder(out)
    if video:
        import shutil
        target = out / video["file"]
        with Path(opt.video).open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        need(sha(target) == video["sha256"], "视频复制前后不一致，请换新目录重试")
    save(out / "summary.json", report)
    write_csv(out / "spans.csv", rows)
    write_csv(out / "frames.csv", frames)
    with (out / "report.html").open("x", encoding="utf-8") as f:
        f.write(html)
    print(json.dumps(dict(clips=len(spans), metrics=len(a), frames=len(one),
                          mode=info["mode"], hidden=report["hidden"]), ensure_ascii=False))
    print(info["explanation"])
    print(report["scope"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("current", help="基准模型入口或目录")
    p.add_argument("candidate", help="候选模型入口或目录")
    p.add_argument("points", help="中性标记表，例见 assets/motion-points.csv")
    p.add_argument("track", help="共享参数表，双轨时为基准实测表")
    p.add_argument("out", help="新建的独立输出目录")
    p.add_argument("--fps", required=True, type=float, help="实际采样帧率，不能用此项变速")
    p.add_argument("--segments", help="clip,first,last[,primary]，从零开始，包含首尾")
    p.add_argument("--reference", help="鼻尖相对位移参考点。默认有鼻尖和领口时取 collar")
    p.add_argument("--after-points", help="候选需另行布点时使用同名标记")
    p.add_argument("--after-track", help="候选模型实测全参数表。配合 --drivers 使用")
    p.add_argument("--drivers", help="双轨时逐帧核对的共同输入 CSV")
    p.add_argument("--video", help="可选的同帧 MP4。用本机 ffprobe 校验并复制到本地报告目录")
    p.add_argument("--labels", nargs=2, default=["基准", "候选"], help="只在本地报告中标注两版")
    p.add_argument("--floor-px", type=float, default=0.5, help="旧幅度不超过此像素数时省略倍率")
    p.add_argument("--floor-deg", type=float, default=0.1, help="旧角度幅度不超过此值时省略倍率")
    run(p.parse_args())


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, IndexError, ImportError, RuntimeError, csv.Error) as e:
        raise SystemExit("未通过 " + type(e).__name__ + " " + str(e))
