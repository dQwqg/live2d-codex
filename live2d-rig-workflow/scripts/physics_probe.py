# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""列出物理输入与输出，逐条驱动输出，量化各网格的位移和透明度变化。"""
import argparse
import csv
from pathlib import Path

import numpy as np

from audit import get_model
from core_probe import Model
from materials import need
from workspace import confined, folder, load, save, sha


def table(p, rows):
    with p.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def scan(path, m, outputs):
    """按行序记录峰值。实际轨迹须包含本次模型全部物理输出。"""
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        need(len(set(fields)) == len(fields) and set(outputs) <= set(fields), "轨迹列重复或缺少物理输出")
        stats = {}
        for j, row in enumerate(reader):
            need(None not in row and None not in row.values(), f"轨迹第 {j+2} 行列数不符")
            for key in outputs:
                i = m.index[key]
                v = float(row[key])
                need(np.isfinite(v) and m.min[i] - 1e-5 <= v <= m.max[i] + 1e-5, f"轨迹第 {j+2} 行异常 {key}")
                delta = v - float(m.rest[i])
                r = stats.setdefault(key, dict(output=key, first=v, last=v, low=v, high=v,
                                               peakAbsDelta=0, peakRow=0, lastDelta=0, limitRows=0, rows=0))
                if abs(delta) > r["peakAbsDelta"]:
                    r.update(peakAbsDelta=abs(delta), peakRow=j)
                r.update(last=v, low=min(v, r["low"]), high=max(v, r["high"]), lastDelta=delta, rows=j+1)
                if abs(delta) > 1e-5 and min(abs(v-float(m.min[i])), abs(v-float(m.max[i]))) <= 1e-5:
                    r["limitRows"] += 1
        need(stats, "轨迹没有数据")
        return list(stats.values())


def run(opt):
    entry = get_model(opt.model)
    refs = load(entry)["FileReferences"]
    need(refs.get("Physics"), "运行入口未引用物理文件")
    physics = confined(entry.parent, refs["Physics"])
    moc = confined(entry.parent, refs["Moc"])
    m = Model(moc)
    links, outputs = [], []
    for g in load(physics)["PhysicsSettings"]:
        for b in g["Output"]:
            key = b["Destination"]["Id"]
            need(key in m.index, "模型缺少物理输出 " + key)
            if key not in outputs:
                outputs.append(key)
            for a in g["Input"]:
                source = a["Source"]["Id"]
                need(source in m.index, "模型缺少物理输入 " + source)
                links.append(dict(group=g["Id"], source=source, inputType=a["Type"],
                                  inputWeight=a["Weight"], inputReflect=a["Reflect"], output=key,
                                  outputType=b["Type"], outputWeight=b["Weight"], outputReflect=b["Reflect"],
                                  scale=b["Scale"], particle=b["VertexIndex"]))
    need(links, "没有输入与输出配对")
    stats = scan(opt.actual, m, outputs) if opt.actual else None
    neutral = np.vstack(m.coords).astype(float)
    alpha = m.alphas.copy()
    cuts = np.cumsum([len(v) for v in m.coords])[:-1]
    records = []
    for key in outputs:
        i = m.index[key]
        base = float(m.rest[i])
        for side, end in (("low", float(m.min[i])), ("high", float(m.max[i]))):
            if end == base:
                continue
            for fraction in (0.5, 1.0):
                v = base + (end - base) * fraction
                m.set({key: v})
                delta = (np.vstack(m.coords) - neutral) * [m.ppu, -m.ppu]
                need(np.isfinite(delta).all() and np.isfinite(m.alphas).all(), "模型输出非有限值 " + key)
                for j, d in enumerate(np.split(delta, cuts)):
                    distances = np.linalg.norm(d, axis=1)
                    peak = int(distances.argmax())
                    records.append(dict(output=key, side=side, fraction=fraction, value=v,
                                        drawable=m.ids[j], maxPx=float(distances[peak]), vertex=peak,
                                        dx=float(d[peak, 0]), dy=float(d[peak, 1]),
                                        alphaDelta=float(m.alphas[j] - alpha[j])))
    need(records, "物理参数没有可测范围")
    out = folder(opt.out)
    table(out / "links.csv", links)
    table(out / "effects.csv", records)
    if stats:
        table(out / "track.csv", stats)
    save(out / "summary.json", dict(mocSHA256=sha(moc), physicsSHA256=sha(physics),
                                    actualSHA256=sha(Path(opt.actual)) if opt.actual else None,
                                    outputs=outputs, drawables=len(m.ids), measuredRows=len(records)))
    print(len(outputs), "个独立物理输出，", len(m.ids), "个网格。静态单轴位移不代表运行时幅度。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("out", help="工作区内不存在的目录")
    parser.add_argument("--actual", help="可选，原生物理求解或宿主实测的逐帧参数表")
    try:
        run(parser.parse_args())
    except (ValueError, OSError, KeyError) as e:
        parser.error(str(e))
