# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""只读检查动作事件表。被 preview.py 调用时仅向离屏副本写入独立的播放条目。"""
import argparse
import csv
import math
from pathlib import Path
import shutil

from audit import get_model, validate_motion
from materials import need
from workspace import confined, load, save, sha


def schedule(entry, file, frames, fps):
    need(isinstance(frames, int) and frames > 0 and 1 <= fps <= 240, "请填写有效帧数和每秒帧数")
    refs = load(entry)["FileReferences"]
    motions = {}
    for group in refs.get("Motions", {}).values():
        for row in group:
            ref = {k: row[k] for k in ("File", "FadeInTime", "FadeOutTime") if k in row}
            motions.setdefault(row["File"], []).append(ref)
    expressions = {}
    for row in refs.get("Expressions", []):
        expressions.setdefault(row["Name"], []).append(row["File"])
    result = []
    last = {}
    channels = set()
    with Path(file).open(encoding="utf-8-sig", newline="") as f:
        data = csv.DictReader(f, strict=True)
        need(data.fieldnames == ["frame", "action", "target"], "需要 frame,action,target 三列")
        for i, row in enumerate(data, 2):
            need(None not in row and None not in row.values(), f"事件表第 {i} 行字段数有误")
            n, op, name = (v.strip() for v in row.values())
            frame = int(n)
            need(n == str(frame) and 0 <= frame < frames, f"事件表第 {i} 行帧号越界或格式错误")
            need(not result or frame >= result[-1]["frame"], "请按触发帧升序排列")
            need(op in ("motion", "stop", "expression", "reset"), f"未知操作 {op}")
            channel = (frame, op in ("motion", "stop"))
            need(channel not in channels, "同帧同一通道只能发一个命令")
            channels.add(channel)
            item = dict(frame=frame, action=op, target=name)
            if op == "motion":
                need(name, "缺少动作路径")
                choices = motions.get(name, [])
                need(choices and all(x == choices[0] for x in choices), "动作引用缺失或淡化设置有歧义 " + name)
                ref = choices[0]
                path = confined(entry.parent, name)
                clip = load(path)
                validate_motion(clip)
                duration = float(clip["Meta"]["Duration"])
                need(all(math.isfinite(ref[k]) for k in ref if k != "File"), "淡入淡出必须是有限数")
                item.update(ref=ref, duration=duration, sha256=sha(path),
                            parameters=sorted({c["Id"] for c in clip["Curves"] if c["Target"] == "Parameter"}))
                if name in last:
                    delta = (frame - last[name]) / fps
                    item.update(intervalSeconds=delta, insidePreviousDuration=delta < duration)
                last[name] = frame
            elif op == "expression":
                need(name, "缺少表情名称")
                options = expressions.get(name, [])
                need(len(options) == 1, "表情名称缺失或不唯一 " + name)
                path = confined(entry.parent, options[0])
                values = load(path)["Parameters"]
                need(all(math.isfinite(q["Value"]) for q in values), "表情含非有限数")
                item.update(ref={"File": options[0]}, sha256=sha(path),
                            parameters=sorted({q["Id"] for q in values}))
            else:
                need(not name, "stop 和 reset 的 target 留空")
                if op == "stop":
                    last.clear()
            result.append(item)
    need(result, "空事件表不能验证动作")
    return result


def stage(entry, base, ref, events):
    """每次触发使用独立的缓存项。保留声明的淡化时间，去掉声音和其他无关资源。"""
    need(not ("Motions" in ref or "Expressions" in ref), "只对新建的离屏副本准备事件")
    clips, expressions = [], []
    for i, event in enumerate(events):
        op = event["action"]
        if op not in ("motion", "expression"):
            continue
        src = event["ref"]
        original = confined(entry.parent, src["File"])
        suffix = ".motion3.json" if op == "motion" else ".exp3.json"
        name = f"instance-{i:05d}" + suffix
        with original.open("rb") as inp, (base / name).open("xb") as out:
            shutil.copyfileobj(inp, out)
        need(sha(base / name) == event["sha256"], "事件文件在检查后有变更，请重新采集")
        if op == "motion":
            event["instance"] = len(clips)
            clips.append(dict(src, File=name))
        else:
            event["instance"] = f"Face{i}"
            expressions.append(dict(Name=event["instance"], File=name))
    if clips:
        ref["Motions"] = {"Review": clips}
    if expressions:
        ref["Expressions"] = expressions


def trigger(m, event):
    key = event["action"]
    if key == "motion":
        m.StartMotion("Review", event["instance"], 3)
    elif key == "stop":
        m.StopAllMotions()
    elif key == "expression":
        m.SetExpression(event["instance"])
    elif key == "reset":
        m.ResetExpression()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("events")
    p.add_argument("--frames", type=int, required=True)
    p.add_argument("--fps", type=int, required=True)
    p.add_argument("--out", required=True)
    opt = p.parse_args()
    entry = get_model(opt.model)
    events = schedule(entry, opt.events, opt.frames, opt.fps)
    quick = [e["frame"] for e in events if e.get("insidePreviousDuration")]
    output = Path(opt.out).resolve()
    need(not output.is_relative_to(entry.parent.resolve()), "事件计划请写在模型目录外")
    save(opt.out, dict(mode="事件计划检查，未播放", fps=opt.fps, frames=opt.frames, events=events,
                       repeatedWithinDuration=quick, actuallyPlayed=False))
    print(len(events), "个事件。短于上次同名动作标称时长的重复帧", quick, "。未播放。")


if __name__ == "__main__":
    main()
