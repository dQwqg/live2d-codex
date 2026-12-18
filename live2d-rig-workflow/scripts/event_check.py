# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""从 preview.py 的实际参数表验证重复动作。按触发分段，识别未起动、第二次失效和未回中。"""
import argparse
import csv
import math
from pathlib import Path

from evidence import actual, report
from materials import need
from workspace import save


def analyze(run, values, target, param, base, peak, count, tail, tolerance, minimum_ratio=0, direction="either", max_delay_ms=None):
    """报告实际运动。若混合驱动同一参数，需再做不触发动作的对照实验。"""
    fps = run["fps"]
    need(type(fps) is int and fps > 0, "需要动态采样帧率")
    need(all(math.isfinite(x) for x in [base, peak, tolerance, minimum_ratio])
         and peak > 0 and count > 0 and 0 <= tolerance < peak and tail >= 1
         and 0 <= minimum_ratio <= 1, "请检查幅度、比例、尾段长度和容差")
    need(len(values) == run["frames"] and values, "实测信号长度有误")
    need(direction in ("up", "down", "either"), "方向无效")
    need(max_delay_ms is None or (math.isfinite(max_delay_ms) and max_delay_ms >= 0), "响应上限应为非负有限数")
    need(param in values[0], "实测表不存在参数 " + param)
    need(param not in run.get("variableInputs", []), "输入轨迹也在改变目标参数，请去掉该列后单测")
    if run.get("allFrames") and run.get("samples"):
        requested = [s["requested"].get(param) for s in run["samples"]]
        need(len(set(requested)) <= 1, "输入轨迹也在改变目标参数，请去掉该列后单测")
    need(not any(e["action"] == "expression" and param in e.get("parameters", [])
                 for e in run["events"]), "同一实测参数还受表情驱动，请另取无冲突片段")
    events = [e for e in run["events"] if e["action"] in ("motion", "stop")]
    frames = [e["frame"] for e in events]
    need(all(type(i) is int and 0 <= i < len(values) for i in frames)
         and frames == sorted(set(frames)), "动作帧号重复、无序或越界")
    sig = [v[param] for v in values]
    result, failures = [], []
    for idx, e in enumerate(events):
        if e["action"] != "motion" or e["target"] != target:
            continue
        need(param in e["parameters"], "选择的动作没有直接驱动 " + param)
        start = e["frame"]
        n = idx+1
        end = frames[n] if n < len(frames) else len(values)
        need(math.isfinite(e["duration"]) and e["duration"] > 0, "标称时长有误")
        stop = min(end, start+math.ceil(e["duration"]*fps)+1)
        at = sig[start-1] if start else base
        # 距基准够远且确实相对触发前状态产生变化。常量高平台不能充当第二次峰值。
        active = [i for i in range(start, stop)
                  if ((direction != "down" and sig[i]-max(at, base) >= peak)
                      or (direction != "up" and min(at, base)-sig[i] >= peak))]
        best = max(active or range(start, stop), key=lambda i: abs(sig[i]-base))
        if not active:
            failures.append(dict(frame=start, issue="noDistinctResponse"))
        elif max_delay_ms is not None and (active[0]-start)*1000/fps > max_delay_ms:
            failures.append(dict(frame=start, issue="lateResponse"))
        result.append(dict(trigger=start, firstResponse=active[0] if active else None,
                           thresholdDelayMs=round((active[0]-start)*1000/fps, 3) if active else None,
                           endExclusive=stop, interrupted=end < start+e["duration"]*fps,
                           preTrigger=at, peakFrame=best, peakValue=sig[best], amplitude=abs(sig[best]-base),
                           responded=bool(active)))
    need(result, "事件表没有目标动作，请用 model3.json 中的相对文件名")
    if len(result) < count:
        failures.append(dict(issue="tooFewStarts"))
    amps = [x["amplitude"] for x in result]
    ratio = min(amps)/max(amps) if max(amps) else 0.
    if ratio < minimum_ratio:
        failures.append(dict(issue="weakRepeat"))
    after = result[-1]["trigger"]
    need(not any(i > after for i in frames), "目标最后一次触发后另有动作或停止事件，请截到独立回中段")
    tail_max = max(abs(x-base) for x in sig[-tail:])
    if len(sig)-tail <= result[-1]["peakFrame"] or result[-1]["interrupted"]:
        failures.append(dict(issue="recordLonger"))
    if tail_max > tolerance:
        failures.append(dict(issue="notSettled"))
    return dict(source=run["source"], actualSHA=run["actualSHA"], fps=fps, target=target,
                parameter=param, base=base, minPeak=peak, minCount=count, minRatio=minimum_ratio,
                ratio=ratio, direction=direction, maxDelayMs=max_delay_ms, events=result, tailFrames=tail, tailTolerance=tolerance,
                tailMaxDeviation=tail_max, failures=failures, passed=not failures, liveTest=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("target", help="model3.json 内动作的完整相对路径")
    p.add_argument("parameter", help="动作直接写入的参数 ID")
    p.add_argument("out", type=Path)
    p.add_argument("--base", type=float, required=True)
    p.add_argument("--min-peak", type=float, required=True)
    p.add_argument("--count", type=int, default=2, help="至少触发次数")
    p.add_argument("--tail", type=int, default=5)
    p.add_argument("--tolerance", type=float, required=True)
    p.add_argument("--min-ratio", type=float, default=0., help="最小峰值与最大峰值之比。不同强度的动作保留默认")
    p.add_argument("--direction", choices=["up", "down", "either"], default="either", help="参数相对基准及触发前值的目标变化方向")
    p.add_argument("--max-delay-ms", type=float, help="触发到首次达到 min-peak 的容许毫秒数")
    a = p.parse_args()
    try:
        need(not a.out.resolve().is_relative_to(a.run.resolve()), "报告不能保存在原取样目录")
        r = report(a.run)
        data = analyze(r, actual(a.run, r), a.target, a.parameter, a.base, a.min_peak,
                       a.count, a.tail, a.tolerance, a.min_ratio, a.direction, a.max_delay_ms)
        save(a.out, data)
    except (OSError, csv.Error, ValueError, TypeError, KeyError, OverflowError, AttributeError) as e:
        p.error(str(e))
    print("触发", len(data["events"]), "峰值", [round(r["amplitude"],5) for r in data["events"]],
          "尾段最大偏差", round(data["tailMaxDeviation"], 6), "通过", data["passed"])
    if not data["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
