# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""只读盘点输入，准备可追溯的 PNG 图层。绝不执行来源目录或压缩包里的程序。"""

import argparse
import csv
import json
import math
import os
import re
import shutil
import struct
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

from workspace import folder, fresh, safe_rel, save, sha, unsafe

FIELDS = "id,file,label,group,kind,side,order,left,top,right,bottom,q,mask,hidden,source,origin,repair,review,look".split(
    ","
)
MARKS = "Crown Parting FringeRootL FringeRootR TempleL TempleR EyebrowL EyebrowR EyeInnerL EyeInnerR EyeOuterL EyeOuterR EyeTopL EyeTopR EyeBottomL EyeBottomR PupilL PupilR NoseTip LipCenter LipLeft LipRight Chin JawL JawR NeckL NeckR Buckle Knot ShoulderL ShoulderR WristL WristR HemL HemR ChainStart ChainEnd".split()


def putcsv(f, rows):
    f = fresh(f)
    with f.open("x", newline="", encoding="utf-8-sig") as o:
        csv.writer(o).writerows(rows)


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def png_info(p):
    with p.open("rb") as f:
        s = f.read(33)
    need(s[:16] == b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" and len(s) == 33, "PNG 头不正确 " + str(p))
    w, h = struct.unpack(">II", s[16:24])
    need(w * h > 0, "空图层")
    return dict(width=w, height=h, bits=s[24], colorType=s[25])


def valid_member(s):
    try:
        safe_rel(s)
        return True
    except ValueError:
        return False


def scan_file(p, root, psd):
    r = {"file": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": sha(p)}
    ext = p.suffix.lower()
    if ext == ".png":
        r.update(png_info(p))
    elif ext in (".psd", ".psb"):
        with p.open("rb") as handle:
            h = handle.read(26)
        need(h[:4] == b"8BPS" and len(h) == 26, "PSD 头异常 " + r["file"])
        channels, y, x, depth, mode = struct.unpack(">HIIHH", h[12:])
        r.update(width=x, height=y, bits=depth, channels=channels, mode=mode)
        if psd:
            from psd_tools import PSDImage

            raw = PSDImage.open(p)
            layers = []

            def walk(group, ref=""):
                for i, l in enumerate(group):
                    lid = ref + "/" + str(i)
                    layers.append(
                        dict(
                            path=lid,
                            name=l.name,
                            kind=l.kind,
                            bbox=list(map(int, l.bbox)),
                            ownVisible=bool(l.visible),
                            effectiveVisible=bool(l.is_visible()),
                            opacity=int(l.opacity),
                            clip=bool(l.clipping),
                            mask=bool(l.has_mask()),
                            blend=str(l.blend_mode),
                        )
                    )
                    if l.is_group():
                        walk(l, lid)

            walk(raw)
            r["layers"] = layers
            r["duplicateNames"] = [k for k, v in Counter(l["name"] for l in layers).items() if v > 1]
    elif ext == ".zip":
        with zipfile.ZipFile(p) as z:
            names = [m.filename for m in z.infolist() if not m.is_dir()]
            r.update(
                members=len(names),
                unsafePaths=[n for n in names if not valid_member(n)],
                nonUniquePaths=[k for k, v in Counter(i.casefold() for i in names).items() if v > 1],
                symlinks=[
                    i.filename for i in z.infolist() if (i.external_attr >> 16) & 0o170000 == 0o120000
                ],
                candidates=[
                    n
                    for n in names
                    if n.lower().endswith(
                        (".psd", ".psb", ".cmo3", ".moc3", ".model3.json", ".vtube.json", "/graph.json")
                    )
                ],
                extensions=dict(Counter(PurePosixPath(n).suffix.lower() for n in names)),
            )
    return r


def inventory(path, dst, psd=False):
    a = Path(path).absolute()
    need(a.exists() and not unsafe(a), "来源不存在或是链接")
    a = a.resolve()
    out = fresh(dst)
    root = a if a.is_dir() else a.parent
    need(not (a.is_dir() and out.is_relative_to(a)), "不要把结果写入素材目录内")
    items = []
    if a.is_dir():
        for d, dnames, files in os.walk(a, followlinks=False):
            dnames[:] = [
                k
                for k in sorted(dnames)
                if k not in (".git", "node_modules", "__pycache__", ".venv") and not unsafe(Path(d, k))
            ]
            for k in sorted(files):
                p = Path(d, k)
                if (
                    p.is_file()
                    and not unsafe(p)
                    and p.resolve().is_relative_to(root)
                    and p.suffix.lower()
                    in {
                        ".psd",
                        ".psb",
                        ".png",
                        ".webp",
                        ".jpg",
                        ".jpeg",
                        ".cmo3",
                        ".moc3",
                        ".can3",
                        ".zip",
                        ".json",
                        ".svg",
                        ".cjs",
                        ".py",
                    }
                ):
                    items.append(scan_file(p, root, psd))
    elif a.is_file():
        items = [scan_file(a, root, psd)]
    need(items, "未找到候选素材，请指定某个文件或具体素材目录")
    out.mkdir(parents=True)
    save(
        out / "inventory.json",
        dict(note="来源相对传入目录。压缩包只读取目录。PNG 头不证明素材来源。", files=items),
    )
    putcsv(out / "layer-map.csv", [FIELDS])
    putcsv(
        out / "landmarks.csv",
        [
            ["point", "sideConvention", "x", "y", "pose", "confidence", "source"],
            *[[k, "角色自身左右", "", "", "原画", "", ""] for k in MARKS],
        ],
    )
    putcsv(
        out / "checks.csv",
        [
            ["工序", "基准哈希", "候选哈希", "姿态或输入", "证据文件", "结果", "下一步"],
            *[
                [x, "", "", "", "", "未测", ""]
                for x in (
                    "原画静态",
                    "转头与发旋",
                    "单眼与双眼",
                    "唇角",
                    "表情切换",
                    "衣领与接缝",
                    "惯性与回正",
                    "动作",
                    "编译回读",
                    "Core几何",
                    "VTS隔离实机",
                    "保设置试装",
                    "交付复建",
                )
            ],
        ],
    )
    print("盘点", len(items), "个文件，结果在", out)


def prepare(table, folder, destination):
    from PIL import Image

    src = Path(folder).resolve()
    dst = fresh(destination)
    need(src.is_dir() and not dst.is_relative_to(src), "部件目录无效或目标位于原图目录")
    with Path(table).open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        need(rd.fieldnames == FIELDS, "表头请使用 layer-map.csv 的原始字段和顺序")
        rows = list(rd)
    need(rows, "表内没有图层，请先核对实际部件")
    entries = []
    origins = []
    ids = set()
    files = {}
    orders = set()
    for line, r in enumerate(rows, 2):
        need(None not in r and all(v is not None for v in r.values()), f"第 {line} 行列数不对")
        r = {k: v.strip() for k, v in r.items()}
        k = r["id"]
        need(
            re.fullmatch("[A-Za-z][A-Za-z0-9_]*", k)
            and k.casefold() not in ids
            and k.upper()
            not in {"CON", "PRN", "AUX", "NUL", *[f"{a}{i}" for a in ["COM", "LPT"] for i in range(1, 10)]},
            f"第 {line} 行 ID 重复或无效",
        )
        ids.add(k.casefold())
        need(
            all(r[a] for a in ("file", "label", "group", "kind", "order", "source", "origin", "review")),
            k + " 缺来源、用途或标签。",
        )
        order = int(r["order"])
        need(order not in orders, "顺序冲突 " + k)
        orders.add(order)
        need(
            r["side"] in ("", "R", "L", "null") and r["hidden"] in ("", "0", "1"),
            "side 或 hidden 不正确 " + k,
        )
        p = src / safe_rel(r["file"])
        need(
            p.resolve().is_relative_to(src)
            and not unsafe(p)
            and p.is_file()
            and p.suffix.lower() == ".png",
            "图层文件越界或不存在 " + k,
        )
        inf = png_info(p)
        need(inf["bits"] == 8 and inf["colorType"] == 6, k + " 此打包入口使用 RGBA 8 位 PNG")
        with Image.open(p) as im:
            need(
                im.format == "PNG" and getattr(im, "n_frames", 1) == 1 and im.mode == "RGBA",
                "PNG 必须为单帧 RGBA " + k,
            )
            bbox = im.getchannel("A").getbbox()
            need(bbox is not None, k + " 没有有效像素")
            px = list(im.size)
        box = [float(r[q]) for q in ("left", "top", "right", "bottom")]
        l, t, x, y = box
        need(all(math.isfinite(q) for q in box) and l < x and t < y, "范围不可用 " + k)
        q = float(r["q"]) if r["q"] else (px[0] / (x - l) + px[1] / (y - t)) * 0.5
        need(math.isfinite(q) and q > 0, k + " q 需为正数")
        need(
            max(abs(px[0] - q * (x - l)), abs(px[1] - q * (y - t))) <= 1.1,
            k + " 设计框与像素密度不符，请复查裁切框，勿拉伸五官",
        )
        e = dict(
            id=k,
            label=r["label"],
            group=r["group"],
            kind=r["kind"],
            box=box,
            px=px,
            q=q,
            order=order,
            origin=r["origin"],
        )
        if r["mask"]:
            e["mask"] = r["mask"]
        if r["side"]:
            e["s"] = None if r["side"] == "null" else r["side"]
        if r["hidden"]:
            e["hidden"] = r["hidden"] == "1"
        if r["look"]:
            e["look"] = json.loads(r["look"])
        entries.append(e)
        files[k] = p
        origins.append(
            dict(
                id=k,
                source=r["source"],
                origin=r["origin"],
                repair=r["repair"],
                review=r["review"],
                file=r["file"],
                sha256=sha(p),
                alphaBounds=list(bbox),
            )
        )
    masks = {e["id"]: e.get("mask") for e in entries}
    for k in masks:
        seen = set()
        ref = k
        while ref:
            need(ref in masks and ref not in seen, "遮罩引用丢失或循环 " + k)
            seen.add(ref)
            ref = masks[ref]
    entries.sort(key=lambda e: e["order"])
    dst.mkdir(parents=True)
    (dst / "parts").mkdir()
    for e in origins:
        p = dst / "parts" / (e["id"] + ".png")
        shutil.copyfile(files[e["id"]], p)
        need(sha(p) == e["sha256"], "复制期间输入发生变化 " + e["id"])
    save(dst / "layers.json", entries)
    save(dst / "provenance.json", origins)
    print("已按顺序装入", len(entries), "个原始 PNG，像素未重采样。仍需静态和遮罩目检。")


def single(source, dest):
    p = Path(source).absolute()
    need(p.is_file() and p.suffix.lower() == ".png" and not unsafe(p), "需要单个实际的 PNG 文件")
    info = png_info(p)
    w = info["width"]
    h = info["height"]
    need(w <= 4080 and h <= 4080, "练习件请先按真实边缘裁切")
    root = folder(dest)
    pad = math.ceil(max(w, h) * 0.30)
    row = dict(
        id="Pendant",
        file=p.name,
        label="挂件练习",
        group="挂件",
        kind="pendant",
        order="1",
        left=pad,
        top=pad,
        right=pad + w,
        bottom=pad + h,
        q=1,
        source="读者自备 PNG",
        origin="练习原件",
        review="待核",
    )
    need(not p.name.startswith(("=", "+", "-", "@")), "文件名请使用普通字母、数字或汉字开头")
    path = root / "layer-map.csv"
    putcsv(path, [FIELDS, [row.get(k, "") for k in FIELDS]])
    import tempfile

    # 只取指定文件，防止工作区与源 PNG 在同一个文件夹时连带扫描其他素材。
    with tempfile.TemporaryDirectory(dir=root) as td:
        copy = Path(td) / p.name
        shutil.copyfile(p, copy)
        need(sha(p) == sha(copy), "输入已改变")
        prepare(path, td, root / "ready")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("scan")
    a.add_argument("source")
    a.add_argument("out")
    a.add_argument("--psd", action="store_true")
    b = sub.add_parser("prepare")
    b.add_argument("table")
    b.add_argument("parts")
    b.add_argument("out")
    c = sub.add_parser("single")
    c.add_argument("png")
    c.add_argument("out")
    x = p.parse_args()
    if x.cmd == "single":
        single(x.png, x.out)
    elif x.cmd == "scan":
        inventory(x.source, x.out, x.psd)
    else:
        prepare(x.table, x.parts, x.out)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError, zipfile.BadZipFile) as e:
        raise SystemExit("检查未通过 " + str(e))
