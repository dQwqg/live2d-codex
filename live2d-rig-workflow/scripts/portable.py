# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""Copy a short brief, select chapters or check references in a project handoff. Python 3.9+, standard library."""
import argparse
import json
from pathlib import Path, PurePosixPath
import sys

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return path.read_text(encoding="utf-8-sig")


def asset(name):
    return json.loads(read(ROOT / "assets" / name))


DATA = asset("routes.json")


def brief(task="all", profile="auto", detail=False, compact=False):
    title, work, test, ids = DATA["tasks"][task]
    name, context = DATA["profiles"][profile]
    lines = [
        DATA["opening"],
        "任务方向　" + title + "。范围以本轮要求为准。",
        DATA["capability"],
        "可用环境　" + name + "。 " + context,
        "操作　" + work,
        "复查　" + test,
        DATA["closing"],
        "有完整手册时选读第 " + "、".join("%02d" % i for i in ids) + " 章。未附手册时按上文完成能做的部分。",
    ]
    if compact:
        require(not detail, "精简和全文只能选一个")
        intro, end = DATA["compact"]
        lines = [intro, title + " ｜ " + name, context, work, test,
                 "选读 " + "、".join("%02d" % i for i in ids) + " 章。", end]
    if detail:
        lines.append("以下是配套参考。命令只在有对应文件、依赖和任务授权时使用。")
        for i in ids:
            matches = list((ROOT / "references").glob("%02d-*.md" % i))
            if len(matches) != 1:
                raise ValueError("缺少唯一章节 %02d，请保留完整目录" % i)
            lines.append(read(matches[0]).strip())
    return "\n\n".join(lines)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def handoff(path, folder=None):
    """Check structure. When a project is supplied also verify evidence paths, never run or read evidence."""
    require(path.stat().st_size <= 1048576, "请用精简交接记录")
    data = json.loads(read(path))
    require(isinstance(data, dict) and set(data) == set(asset("handoff.json")), "交接字段不符，参考 assets/handoff.json")
    require(type(data["version"]) is int and data["version"] == 1, "交接格式版本错误")
    def filled(x):
        return isinstance(x, str) and bool(x.strip())
    require(filled(data["task"]) and data["task"] in DATA["tasks"], "task 需填写任务代号")
    for field in ("goal", "baseline", "next"):
        require(filled(data[field]), field + " 不能为空")
    for field in ("keep", "changes", "blocked"):
        require(isinstance(data[field], list) and all(map(filled, data[field])), field + " 应为文字列表")
    require(isinstance(data["checks"], list), "checks 应为列表")
    if folder:
        folder = folder.resolve(strict=True)
        require(folder.is_dir(), "项目根目录不存在")
    count = 0
    for row in data["checks"]:
        require(isinstance(row, dict) and set(row) == {"item", "where", "status", "evidence"}, "每项检查需 item / where / status / evidence")
        require(filled(row["item"]) and filled(row["where"]), "写明检查项和环境")
        require(row["status"] in ("passed", "failed", "untested", "skipped"), "未知检查状态")
        refs = row["evidence"]
        require(isinstance(refs, list) and all(map(filled, refs)), "evidence 应为文件名列表")
        if row["status"] in ("passed", "failed"):
            require(refs, "已测结果缺少证据文件")
        for rel in refs:
            pp = PurePosixPath(rel)
            require(not pp.is_absolute() and not any(c in rel for c in ("\\", ":", "\x00")) and ".." not in pp.parts and pp.parts, "证据只能使用项目内相对路径，使用 / 分隔")
            if folder:
                dest = (folder / pp).resolve()
                require(dest.is_relative_to(folder) and dest.is_file(), "证据文件不存在或越界 " + rel)
            count += 1
    return {"task": data["task"], "checks": len(data["checks"]), "evidence": count, "pathsChecked": bool(folder),
            "notice": "仅检查结构和指定的文件路径，结论须复测"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("list")
    p = sub.add_parser("brief")
    p.add_argument("task", choices=DATA["tasks"])
    p.add_argument("--profile", default="auto", choices=DATA["profiles"])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--chapters", action="store_true")
    mode.add_argument("--short", action="store_true", help="仅保留当前任务、操作、检查、边界和署名")
    p.add_argument("--out", type=Path)
    p = sub.add_parser("check")
    p.add_argument("handoff", type=Path)
    p.add_argument("--project", type=Path)
    opt = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    try:
        if opt.op == "list":
            print(json.dumps({group: {k: v[0] for k, v in DATA[group].items()} for group in ("tasks", "profiles")}, ensure_ascii=False, indent=2))
        elif opt.op == "check":
            print(json.dumps(handoff(opt.handoff, opt.project), ensure_ascii=False))
        else:
            text = brief(opt.task, opt.profile, opt.chapters, opt.short)
            if opt.out:
                require(opt.out.suffix.lower() in (".md", ".txt"), "请选择新建的 .txt 或 .md 文件")
                require(not opt.out.resolve().is_relative_to(ROOT), "请把任务输出写到工作流目录之外")
                with opt.out.open("x", encoding="utf8", newline="\n") as f:
                    f.write(text + "\n")
            else:
                print(text)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
