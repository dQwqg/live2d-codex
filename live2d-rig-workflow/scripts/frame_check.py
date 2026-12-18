# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""比较两组完整离屏帧的取景、实测参数与无损 RGBA。只写独立报告。"""
import argparse
import csv
import math
from pathlib import Path

import numpy as np
from PIL import Image

from evidence import actual, report
from materials import need
from workspace import confined, save, sha


def pixels(root, row, i, size):
    name = f"frame-{i:05d}.png"
    need(row["frame"] == i and row["file"] == name, f"取样帧 {i} 的帧号或文件名不符")
    f = confined(root, name)
    need(sha(f) == row["sha256"], "无损帧指纹已改变 " + name)
    with Image.open(f) as im:
        need(im.mode == "RGBA" and im.format == "PNG" and list(im.size) == size, "尺寸或通道不匹配")
        return np.asarray(im, dtype=np.int16)


def measure(a):
    roots = (a.before.resolve(), a.after.resolve())
    need(roots[0] != roots[1], "请用两份独立导出")
    need(not any(a.out.resolve().is_relative_to(x) for x in roots), "报告写在对照目录外")
    need(math.isfinite(a.epsilon) and a.epsilon >= 0, "参数容差需要非负有限数")
    l, r = (report(x, full=True) for x in roots)
    for k in ("frames", "resolution", "inputSHA", "fps", "warmup", "view", "zoom", "offset",
              "background", "renderer", "events", "nativePhysics", "physicsSHA"):
        need(l[k] == r[k], "对照条件不同 " + k)
    left, right = actual(roots[0], l), actual(roots[1], r)
    first, last = set(left[0]), set(right[0])
    ignored = set(a.ignore_param)
    need(ignored <= first | last, "忽略清单里有两边都不存在的参数")
    shared = sorted((first & last) - ignored)
    need(shared, "至少保留一个可比参数")
    unmatched = sorted((first ^ last) - ignored)
    hidden = {}
    for key, raw in a.require_value:
        need(key in first | last and key not in hidden, "所查参数不存在或重复 " + key)
        hidden[key] = float(raw)
        need(math.isfinite(hidden[key]), "期望值须为有限数")
    spans = {}
    for key, raw in a.min_span:
        need(key in first & last and key not in spans, "行程参数须两版都有且不能重复 " + key)
        minimum = float(raw)
        need(math.isfinite(minimum) and minimum > 0, "最小行程应为有限正数")
        def travel(rows):
            signal = [r[key] for r in rows]
            return max(signal)-min(signal)
        xspan, yspan = travel(left), travel(right)
        spans[key] = dict(before=xspan, after=yspan, required=minimum,
                          passed=min(xspan, yspan) >= minimum)
    span_ok = all(d["passed"] for d in spans.values())
    changed_pixels = {"before": False, "after": False}
    first_image = {}
    param_diff, diffs, empty = [], [], []
    for i, (u, v, x1, x2) in enumerate(zip(l["samples"], r["samples"], left, right)):
        need(u["requested"] == v["requested"], f"帧 {i} 输入不一致")
        outside = [k for k in shared if abs(x1[k] - x2[k]) > a.epsilon]
        wrong = [(tag, k) for tag, row in (("before", x1), ("after", x2)) for k, val in hidden.items()
                 if k in row and abs(row[k] - val) > a.epsilon]
        if outside or wrong:
            param_diff.append(dict(frame=i, mismatches={k: [x1[k], x2[k]] for k in outside}, failedValues=wrong))
        x, y = [pixels(root, row, i, l["resolution"]) for root, row in zip(roots, (u, v))]
        for tag, im in (("before", x), ("after", y)):
            if i == 0:
                first_image[tag] = im
            elif not changed_pixels[tag] and not np.array_equal(first_image[tag], im):
                changed_pixels[tag] = True
            if not im[:, :, 3].any() or np.all(im == im[0, 0]):
                empty.append(dict(frame=i, side=tag))
        d = np.abs(x - y)
        if d.any():
            yy, xx = np.where(np.any(d != 0, axis=2))
            box = [int(xx.min()), int(yy.min()), int(xx.max()+1), int(yy.max()+1)]
            diffs.append(dict(frame=i, boxXYXY=box, changedPixels=len(xx), maxChannel=int(d.max())))
    movement_ok = not a.expect_motion or all(changed_pixels.values())
    valid = movement_ok and span_ok and not (diffs or unmatched or param_diff or (empty and not a.allow_blank))
    return dict(before=l["source"], after=r["source"], frames=l["frames"], differentFrames=len(diffs),
                expectMotion=a.expect_motion, imageChangedFromFirst=changed_pixels, motionOK=movement_ok,
                spans=spans, spansOK=span_ok,
                actualFilesIdentical=l["actualSHA"] == r["actualSHA"], parameterMatch=not (unmatched or param_diff),
                unpairedIDs=unmatched, comparedIDs=len(shared), ignoredIDs=sorted(ignored), epsilon=a.epsilon,
                requiredValues=hidden, parameterDifferences=param_diff, blankFrames=empty, allowBlank=a.allow_blank,
                firstPixelFrame=diffs[0]["frame"] if diffs else None,
                worst=max(diffs, key=lambda v:(v["maxChannel"],v["changedPixels"]), default=None),
                differences=diffs, pixelMatch=not diffs, passed=valid, liveTest=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--ignore-param", action="append", default=[], metavar="ID", help="仅排除指定参数，可重复")
    p.add_argument("--require-value", nargs=2, action="append", default=[], metavar=("ID", "VALUE"),
                   help="逐帧核对指定值，在含该参数的每个模型上生效")
    p.add_argument("--epsilon", type=float, default=0., help="仅适用于参数，像素始终逐通道精确比较")
    p.add_argument("--expect-motion", action="store_true", help="两组都必须至少有一帧的像素与各自首帧不同")
    p.add_argument("--min-span", nargs=2, action="append", default=[], metavar=("ID","DELTA"),
                   help="要求指定参数的两组实测极差各达到下限，可重复")
    p.add_argument("--allow-blank", action="store_true", help="仅在预期出现空帧时使用")
    try:
        opt = p.parse_args()
        data = measure(opt)
        save(opt.out, data)
    except (ValueError, OSError, KeyError, TypeError, csv.Error, OverflowError) as e:
        p.error(str(e))
    print("对照", data["frames"], "帧，像素差异", data["differentFrames"],
          "帧，参数异常", len(data["parameterDifferences"]), "帧，未配对参数", len(data["unpairedIDs"]),
          "，画面变化", data["imageChangedFromFirst"], "，指定行程达标", data["spansOK"],
          "，均匀或空白画面", len(data["blankFrames"]), "，通过", data["passed"])
    if not data["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
