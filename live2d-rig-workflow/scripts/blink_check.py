# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""只读检查 VTube Studio 标准双眼映射。用每侧的闭眼与自然睁眼输入估算稳定输出。"""

import argparse
import json
import math
from pathlib import Path


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("输入、输出及采样值必须是有限数值")
    return value


def inspect_eye(rows, side, samples):
    target = "ParamEye" + side[0] + "Open"
    source = "EyeOpen" + side
    matches = [row for row in rows if row.get("OutputLive2D") == target]
    if len(matches) != 1:
        raise ValueError(f"{target} 有 {len(matches)} 条映射，请先检查缺失或重复驱动")
    row = matches[0]
    if row.get("Input") != source:
        raise ValueError(f"{target} 的输入不是 {source}，请核对自定义绑定和左右眼")
    lo, hi, low, high = [
        number(row[k]) for k in ("InputRangeLower", "InputRangeUpper",
                                 "OutputRangeLower", "OutputRangeUpper")
    ]
    closed, opened = map(number, samples)
    if not lo < hi or (low, high) != (0, 1) or not closed < opened:
        raise ValueError(f"{target} 仅支持递增输入、0 到 1 输出、闭眼值小于睁眼值")
    if not (row.get("ClampInput") is True or row.get("ClampOutput") is True):
        raise ValueError(f"{target} 未确认限幅，需手动检查越界处理")

    def predict(x):
        return round(max(0, min(1, (x - lo) / (hi - lo))), 5)

    points = [closed, (closed + opened) / 2, opened]
    values = list(map(predict, points))
    notes = []
    if values[0] > 0.05:
        notes.append("闭眼仍有开度，核对输入下限")
    if values[2] < 0.95:
        notes.append("自然睁眼不足，核对输入上限")
    if row.get("UseBlinking"):
        notes.append("已启用附加眨眼，可关掉后对照")
    return dict(parameter=target, inputRange=[lo, hi], samples=points,
                predicted=values, smoothing=row.get("Smoothing"),
                useBlinking=row.get("UseBlinking"), review=notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path, help="单个 .vtube.json 文件")
    for side in ("left", "right"):
        parser.add_argument("--" + side, nargs=2, type=float, required=True,
                            metavar=("CLOSED", "OPEN"), help="闭眼与自然睁眼的稳定输入")
    opt = parser.parse_args()
    try:
        if not opt.config.name.endswith(".vtube.json"):
            raise ValueError("请提供 .vtube.json 配置")
        rows = json.loads(opt.config.read_text(encoding="utf-8-sig"))["ParameterSettings"]
        output = [inspect_eye(rows, side, getattr(opt, side.lower()))
                  for side in ("Left", "Right")]
    except (OSError, KeyError, AttributeError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
