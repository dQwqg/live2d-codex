# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""按 V10 锁定布局重排独立拆件，核对交付图集。只读输入，不修改工程。"""
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from materials import need
from workspace import confined, load, safe_rel, save, sha, unsafe


def source_index(folder, expected):
    from PIL import Image
    folder = Path(folder)
    need(folder.is_dir() and not unsafe(folder) and not unsafe(folder / "parts"), "拆件目录无效或为链接")
    rows = load(confined(folder, "layers.json"))
    need(isinstance(rows, list) and rows, "需要非空 layers.json")
    ids = [r["id"] for r in rows]
    need(all(isinstance(k, str) and k.strip() and len(safe_rel(k).parts) == 1
             and safe_rel(k).as_posix() == k for k in ids), "图层 ID 必须是单个安全文件名")
    need(len(set(k.casefold() for k in ids)) == len(ids), "图层 ID 重复")
    need(set(ids) == set(expected) and len(ids) == len(expected), "源层与网格 ID 或数量不一致")
    records = {}
    for row in rows:
        key = row["id"]
        path = confined(folder,"parts/" + key + ".png")
        with Image.open(path) as tile:
            need(tile.format == "PNG" and tile.mode == "RGBA", "需要 RGBA PNG " + key)
            need(list(tile.size) == row["px"], "拆件尺寸与清单不同 " + key)
            need(tile.getchannel("A").getbbox(), "源层为空 " + key)
        records[key] = sha(path)
    # 图集工具会重新序列化 JSON。忽略缩进、键顺序和 1 与 1.0 的差别，保留行序和字段值。
    def normal(v):
        if isinstance(v, list):
            return [normal(x) for x in v]
        if isinstance(v, dict):
            return {k:normal(x) for k,x in v.items()}
        return int(v) if type(v) is float and v.is_integer() else v
    body = json.dumps(normal(rows), sort_keys=True, separators=(",",":"), allow_nan=False)
    return dict(sourceManifestSHA=hashlib.sha256(body.encode("utf8")).hexdigest(), sourcePNGs=records)


def inspect(build, layers, output, entry=None, cmo=None):
    build, layers = Path(build), Path(layers)
    need(not any(output.resolve().is_relative_to(d.resolve()) for d in (build,layers)), "报告应位于输入目录外")
    entry = entry or confined(build,"Character/Character.model3.json")
    need(entry.name.endswith(".model3.json") and not unsafe(entry), "需要实际运行入口")
    need(not output.resolve().is_relative_to(entry.parent.resolve()), "报告不能写入模型目录")
    report = load(confined(build,"check.json"))
    graph = load(confined(build,"graph.json"))
    ed = report.get("editable") or {}
    notice = ed.get("notice","")
    records = source_index(layers, [g["id"] for g in graph["layers"]])
    recorded = "sourcePNGs" in ed and "sourceManifestSHA" in ed
    if recorded:
        need(all(ed[k] == v for k,v in records.items()), "编译后清单或拆件原文件有变化，请确认版本")
    summary = dict(schema=1, count=len(records["sourcePNGs"]), conversionNotice=notice,
                   sourceArtWarning="MissingSourceArt" in notice, compiledMocSHA=report["moc3"],
                   sourceDigestChecked=recorded, editorDigestChecked=False,
                   matchesAtlas=False, verifiesPSD=False, editorUI=False,**records)
    if ed:
        cmo = cmo or confined(build,"Editor/Character.cmo3")
        need(cmo.is_file() and cmo.suffix.lower()==".cmo3" and cmo.stat().st_size and not unsafe(cmo), "缺编辑文档")
        summary["editorSHA"] = sha(cmo)
        if ed.get("cmoSHA256"):
            need(summary["editorSHA"] == ed["cmoSHA256"], "编辑工程与原编译文件不同，请另做另存重载复核")
            summary["editorDigestChecked"] = True
        need(ed["layers"] == summary["count"], "回读的图层数不符")
    ref = load(entry)["FileReferences"]
    need(sha(confined(entry.parent,ref["Moc"])) == report["moc3"], "MOC 与构建不配套")
    need(len(graph["pages"]) == len(ref["Textures"]) > 0, "图集页数不符")
    node = shutil.which("node")
    need(node, "需要本机 Node 与第 03 章的图集依赖")
    with tempfile.TemporaryDirectory(prefix="atlas-",dir=output.resolve().parent) as td:
        work = Path(td)
        frozen = work/"layout.json"
        frozen.write_text(json.dumps(dict(list=graph["layers"],pages=graph["pages"])),encoding="utf8")
        for i,(png,page) in enumerate(zip(ref["Textures"],graph["pages"])):
            expected = "Character.4096/Atlas_" + str(i).zfill(2) + ".png"
            need(page["file"] == expected, "不是 V10 图集路径")
            original = confined(entry.parent,png)
            need(sha(original)==report["files"][expected], "运行图集与构建版本不一致")
            dst = work/"reference"/expected
            dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(original,dst)
        cmd = [node,str(Path(__file__).resolve().with_name("atlas.cjs")),str(layers.resolve()),
               str(work/"test"),"--locked",str(frozen),"--check",str(work/"reference")]
        process = subprocess.run(cmd,capture_output=True,timeout=240,cwd=work)
        if process.returncode:
            error = process.stderr.decode("utf8","replace").strip()
            need("RGBA mismatch" in error, "无法完成锁定复排，检查 Node 依赖、布局与磁盘。" + error[-360:])
            summary["failure"] = error[:420]
        else:
            result = load(work/"test/atlas-report.json")
            need(result["locked"] and result["referenceCompared"], "未实际执行图集对照")
            summary["matchesAtlas"] = True
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("build","layers","out"):
        p.add_argument(name,type=Path)
    p.add_argument("--entry",type=Path,help="最终解压的 model3.json，默认使用构建目录的 Character")
    p.add_argument("--cmo",type=Path,help="另存路径下的原编译 CMO3，默认使用构建目录的 Editor")
    a=p.parse_args()
    try:
        data=inspect(a.build,a.layers,a.out,a.entry,a.cmo)
        save(a.out,data)
    except (ValueError,KeyError,TypeError,IndexError,OSError,ImportError,subprocess.TimeoutExpired) as e:
        p.error(str(e))
    print("独立分层",data["count"],"锁定复排一致",data["matchesAtlas"],"源画警告",data["sourceArtWarning"],
          "不证明原始 PSD 或编辑器界面已通过")
    if not data["matchesAtlas"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
