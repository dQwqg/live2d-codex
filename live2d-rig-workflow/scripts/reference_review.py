# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""从第 20 章的同帧报告复核相对位移、头肩方向和颈部变化，附参考署名。仅需 Python 3.9+。"""
import argparse
import csv
import json
import math
from pathlib import Path
import re
import sys
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
USAGE = "本工作流、脚本和文档禁止商业使用。"
METRICS = ("faceX", "faceY", "eyeRoll", "bodyRoll", "headVsBody", "waistX", "hemX",
           "upperX", "crownVsEyes", "neckLength", "neckWidth", "gapY")
DEG = {"eyeRoll", "bodyRoll", "headVsBody", "crownVsEyes"}
TITLES = ("相对转头", "相对俯仰", "眼眶倾角", "肩线倾角", "头肩角差", "腰部横移", "裙摆横移",
          "上身相对腰移", "头顶相对眼眶", "颈长变化", "颈宽变化", "下巴到领口纵向间隔")
FIELDS = ("version", "title", "maker", "assistance", "illustrator", "terms", "source")


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def unique(pairs):
    d = {}
    for key, value in pairs:
        check(key not in d, "JSON 有重复键")
        d[key] = value
    return d


def payload(p, limit=2**22):
    check(p.is_file() and p.stat().st_size <= limit, "文件不存在或超出读取上限 " + p.name)
    data = json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    check(isinstance(data, dict), "需要 JSON 对象")
    return data


def safe_text(value, n=140):
    check(isinstance(value, str) and value == value.strip() and 0 < len(value) <= n and
          not any(unicodedata.category(c).startswith("C") for c in value) and
          not any(c in value for c in '<>|' + chr(96)) and
          not re.search(r"(?:[A-Za-z]:[\\/]|\\\\|!\[|\]\(|[{}])", value),
          "请使用简短的纯文本，勿填标记、个人路径或空白")
    return value


def read_credit(path):
    data = payload(path, 32768)
    check(set(data) == set(FIELDS) and type(data["version"]) is int and data["version"] == 1,
          "署名表字段或版本不符，请按 reference-credit.json 填写")
    for key in FIELDS[1:]:
        safe_text(data[key], 300 if key in ("terms", "source") else 80)
    check(data["title"] not in ("待确认", "未知") and data["maker"] not in
          ("待确认", "未知", "未填写", "不详", "无", "?", "？"), "模型制作人未确认，先保留待查记录")
    return data


def lines(c):
    artist = c["illustrator"]
    return ["　｜　".join([c["title"], "模型制作 " + c["maker"], c["assistance"],
                       "原画作者" + ("" if artist == "待确认" else " ") + artist]), c["terms"]]


def check_notice(path, credit):
    check(path.suffix.lower() in {".txt", ".md", ".json", ".html", ""}, "署名核对只读文本")
    check(path.is_file() and path.stat().st_size <= 8 * 2**20, "声明文件不存在或超过 8 MiB")
    raw = path.read_text(encoding="utf-8-sig")
    check(all(row in raw for row in lines(credit)), "未找到完整署名或使用声明，请检查转交文字")
    return "已找到完整署名和声明。仅核对文字，作者、适用范围及声明是否在页面可见仍需人工核实。"


def number(v):
    check(type(v) in (int, float, str), "非有效数值")
    x = float(v)
    check(math.isfinite(x), "有非有限数值")
    return x


def equal(a, b):
    return math.isclose(a, b, rel_tol=1e-8, abs_tol=4e-7)


def csv_rows(p, limit):
    check(p.is_file() and p.stat().st_size <= limit, "报告缺失或过大 " + p.name)
    with p.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        head = reader.fieldnames
        check(head and len(set(head)) == len(head) and all(head), "空表头或重复列 " + p.name)
        for r in reader:
            check(None not in r and None not in r.values(), "CSV 行列数不齐")
            yield r


def length(neutral, points, side):
    a, b = (neutral[k][side] for k in points)
    check(len(a) == len(b) == 2, "标记需要两个坐标")
    v = math.dist(list(map(number, a)), list(map(number, b)))
    check(math.isfinite(v) and v > 1e-6, "基准标记重合或无效")
    return v


def heading(eyes, shoulders, first, threshold):
    valid = 0
    opposite = []
    runs = []
    for i, (e, s) in enumerate(zip(eyes, shoulders), first):
        if min(abs(e), abs(s)) <= threshold:
            continue
        valid += 1
        if e * s < 0:
            opposite.append((i, abs(e - s)))
            if not runs or runs[-1][1] != i - 1:
                runs.append([i, i])
            else:
                runs[-1][1] = i
    longest = max(runs, key=lambda pair: pair[1] - pair[0], default=None)
    peak = max(opposite, key=lambda pair: pair[1], default=(None, None))
    return dict(eligible=valid, opposite=len(opposite), longest=longest,
                episodes=len(runs), peakFrame=peak[0], peakAngle=peak[1])


def make_clips(summary, n):
    done = 0
    names = set()
    check(0 < len(summary["clips"]) <= 2000, "缺少分段或分段过多")
    for part in summary["clips"]:
        a, b = part["first"], part["last"]
        name = safe_text(part["clip"])
        check(type(a) is type(b) is int and done == a < b < n and name not in names, "分段缺帧、重叠、同名或越界")
        check(part["primary"] in summary["metrics"], "分段主指标缺失")
        done = b + 1
        names.add(name)
    check(n == done, "分段没有覆盖全部帧")
    return summary["clips"]


def load_spans(p):
    out = {}
    for item in csv_rows(p, 32 * 2**20):
        key = (item["clip"], item["metric"])
        check(key not in out, "分段指标重复")
        out[key] = item
    return out

def measure(directory, scale=None, deadband=.1):
    s = payload(directory / "summary.json")
    n = s["track"]["frames"]
    fps = number(s["fps"])
    check(0 < fps <= 1000 and type(n) is int and 2 <= n <= 300000, "帧数或帧率无效")
    check(math.isfinite(deadband) and deadband >= 0, "忽略范围应为非负有限角度")
    clips = make_clips(s, n)
    spans = load_spans(directory / "spans.csv")
    metrics = [m for m in METRICS if m in s["metrics"]]
    check(metrics, "请至少按第 20 章添加一组头部、躯干、颈部或裙摆标记")
    check(len(set(s["metrics"])) == len(s["metrics"]), "指标列表重复")
    check(set(spans) == {(c["clip"], k) for c in clips for k in s["metrics"]},
          "spans.csv 与 summary.json 的分段和指标不一致")
    points = s["neutral"]
    if scale:
        check(all(k in points for k in scale), "指定的尺度标记缺失")
        check(len(scale) == 2 and all(safe_text(k) for k in scale), "请给两个尺度标记")
        check(all(not set(scale).intersection(h) for h in s["hidden"]),
              "尺度点曾随网格隐藏，改用稳定标记")
        sizes = [length(points, scale, side) for side in (0, 1)]
    else:
        sizes = [None, None]
    prefixes = ("before_", "after_")
    columns = [p + k for p in prefixes for k in metrics]
    dims = {}
    for key, pair in [("neckLength", ("neck_top", "neck_root")), ("neckWidth", ("neck_a", "neck_b"))]:
        if key in metrics:
            dims[key] = [length(points, pair, side) for side in (0, 1)]
    data = csv_rows(directory / "frames.csv", 512 * 2**20)
    out = []
    try:
        for part in clips:
            first, last = part["first"], part["last"]
            vals = {k: [] for k in columns}
            for i in range(first, last + 1):
                row = next(data, None)
                check(row is not None and int(row["frame"]) == i and equal(number(row["time"]), i/fps),
                      "逐帧表缺帧、乱序或时间不匹配，检查帧 " + str(i))
                for name in columns:
                    vals[name].append(number(row[name]))
                for prefix in prefixes:
                    if all(k in metrics for k in ("eyeRoll", "bodyRoll", "headVsBody")):
                        check(equal(vals[prefix+"eyeRoll"][-1]-vals[prefix+"bodyRoll"][-1],
                                    vals[prefix+"headVsBody"][-1]), "头肩角差与逐帧角度不一致")
            record = dict(clip=part["clip"], first=first, last=last, primary=safe_text(part["primary"]),
                          metrics={}, directions=[])
            for k in metrics:
                item = spans[(part["clip"], k)]
                unit = "deg" if k in DEG else "px"
                check(int(item["first"]) == first and int(item["last"]) == last and item["unit"] == unit,
                      "分段区间或单位不一致")
                seq = [vals[p+k] for p in prefixes]
                summary = dict(unit=unit, span=[], maxAbs=[])
                if scale and unit == "px":
                    summary["percentOfScale"] = []
                if k in dims:
                    summary["maxPercentOfRest"] = []
                for j, v in enumerate(seq):
                    span = max(v)-min(v)
                    peak = max(map(abs, v))
                    check(equal(span, number(item[prefixes[j][:-1]])), "汇总行程与逐帧表不符 " + k)
                    summary["span"].append(span)
                    summary["maxAbs"].append(peak)
                    if scale and unit == "px":
                        summary["percentOfScale"].append(span * 100/sizes[j])
                    if k in dims:
                        summary["maxPercentOfRest"].append(peak * 100/dims[k][j])
                frame = int(item["largestDeltaFrame"])
                delta = [abs(x-y) for x,y in zip(*seq)]
                check(first <= frame <= last and equal(delta[frame-first], max(delta)), "最大差异帧与逐帧表不符")
                summary["largestDeltaFrame"] = frame
                record["metrics"][k] = summary
            if "eyeRoll" in metrics and "bodyRoll" in metrics:
                record["directions"] = [heading(vals[p+"eyeRoll"], vals[p+"bodyRoll"], first, deadband)
                                        for p in prefixes]
            out.append(record)
        check(next(data, None) is None, "逐帧表存在额外帧")
    finally:
        data.close()
    return dict(fps=fps, frames=n, deadband=deadband, scale=scale, scaleLengths=sizes,
                hiddenCounts=[len(side) for side in s["hidden"]], relativeTo=safe_text(s["reference"])
                if s.get("reference") else None, clips=out, scope="同帧几何复核。未核验作者身份、画面遮挡、物理成因或真人面捕。")


def direction_text(item):
    if not item["eligible"]:
        return "没有可判断帧"
    answer = str(item["opposite"]) + "/" + str(item["eligible"]) + " 帧相反"
    if item["longest"]:
        a, b = item["longest"]
        answer += f"，最长连续 {b-a+1} 帧（{a}–{b}），反向角差最大在第 {item['peakFrame']} 帧"
    return answer


def pair_txt(v, suffix, digits):
    return " → ".join(f"{n:.{digits}f}" + suffix for n in v)


def report(data, notice):
    text = ["# 同帧复核记录", *notice, data["scope"],
            f"基准 → 候选，{data['frames']} 帧，{data['fps']:g} fps。帧号从 0 开始，含首尾。",
            f"眼眶与肩线相对中性角的绝对值都大于 {data['deadband']:g}° 时才比较方向。"
            "取位姿角符号，不表示角速度、迟滞或优劣。"]
    if data["relativeTo"]:
        text.append("鼻尖相对位移参照点为 " + data["relativeTo"] + "。")
    if data["scale"]:
        text.append("尺度取 " + " 到 ".join(data["scale"]) + " 的中性距离，分别为 " +
                    pair_txt(data["scaleLengths"], " px", 3) + "。归一行程以各自中性长度为分母。")
    if any(data["hiddenCounts"]):
        text.append("有标记所在网格曾隐藏。先在原报告核对 hidden 和实际画面，避免采用不可见点下结论。")
    for clip in data["clips"]:
        text.append(f"## {clip['clip']}　{clip['first']}–{clip['last']} 帧")
        if clip["directions"]:
            text += [key + "　" + direction_text(value)
                     for key, value in zip(["基准", "候选"], clip["directions"])]
        else:
            text.append("眼眶或肩线缺少成对标记，方向未测。")
        rows = ["| 指标 | 峰峰行程 | 行程占中性尺度 | 最大差异帧 |", "|---|---|---|---|"]
        extra = []
        for label, k in zip(TITLES, METRICS):
            if k not in clip["metrics"]:
                continue
            m = clip["metrics"][k]
            span = pair_txt(m["span"], "°" if k in DEG else " px", 4)
            normalized = pair_txt(m["percentOfScale"], "%", 2) if "percentOfScale" in m else "—"
            rows.append(f"| {label} | {span} | {normalized} | {m['largestDeltaFrame']} |")
            if "maxPercentOfRest" in m:
                extra.append(label[:2]+"相对中性值最大偏离为 " + pair_txt(m["maxAbs"], " px", 5) +
                             "，占自身长度 " + pair_txt(m["maxPercentOfRest"], "%", 4) + "。")
        text += ["\n".join(rows), *extra]
    return "\n\n".join(text)


def main():
    p = argparse.ArgumentParser(description=__doc__, epilog=USAGE)
    sub = p.add_subparsers(dest="op", required=True)
    for op, help_text in [("credit", "输出署名与使用范围"), ("check", "核对文档中的署名与声明"),
                          ("review", "读取 motion_compare.py 的报告目录")]:
        cmd = sub.add_parser(op, help=help_text)
        group = cmd.add_mutually_exclusive_group(required=op != "review")
        group.add_argument("--example", action="store_true", help="引用第 22 章的案例说明和署名")
        group.add_argument("--credit", type=Path, help="当前参考对象的署名表，按空白模板填写")
        if op == "review":
            cmd.add_argument("folder", type=Path)
            cmd.add_argument("--scale", nargs=2, metavar=("A", "B"), help="各版中性姿态的两个稳定尺度点")
            cmd.add_argument("--deadband", type=float, default=.1, help="忽略绝对值不超过此值的角度，单位度")
            cmd.add_argument("--json", action="store_true", help="输出 JSON，默认 Markdown")
        if op == "check":
            cmd.add_argument("file", type=Path)
        else:
            cmd.add_argument("--out", type=Path, help="使用工作流以外的新文件，省略则在终端显示")
    opt = p.parse_args()
    src = ROOT / "assets" / "case-credit.json" if opt.example else opt.credit
    c = read_credit(src) if src else None
    notice = lines(c) if c else []
    if not opt.example:
        notice.append(USAGE)
    if opt.op == "check":
        print(check_notice(opt.file, c))
        return
    if opt.op == "credit":
        out = "\n".join(notice)
        formats = {".txt", ".md"}
    else:
        data = measure(opt.folder, opt.scale, opt.deadband)
        if opt.json:
            out = json.dumps(dict(notice=notice, **data), ensure_ascii=False, indent=2, allow_nan=False)
            formats = {".json"}
        else:
            out = report(data, notice)
            formats = {".md", ".txt"}
    if opt.out:
        check(not opt.out.resolve().is_relative_to(ROOT), "请选择工作流目录外的输出")
        check(opt.out.suffix.lower() in formats, "扩展名与输出格式不匹配")
        with opt.out.open("x", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
    else:
        print(out)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, OSError, RuntimeError, csv.Error) as err:
        raise SystemExit("未通过 " + str(err))
