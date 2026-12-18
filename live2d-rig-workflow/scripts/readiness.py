# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""第 28 章。只查申报的制作范围与证据文件，绝不代替人工目检或实机。"""
import argparse
import json
from pathlib import Path
from workspace import load, confined, save, sha, ROOT
from materials import need


def assess(plan, project, target="preview", source=None):
    project=Path(project)
    template=load(ROOT/"assets/limits.json")
    need(set(plan)==set(template) and plan["schema"]==1, "请用配套 limits.json")
    need(set(plan["checks"])==set(template["checks"]), "检查项不全")
    turn,grip,coverage=(plan[k] for k in ("turn","grip","coverage"))
    need(turn in ("small","wide") and grip in ("free","held","release")
         and coverage in ("unknown","shared","complete"), "范围字段错误")
    issues, notices, required, records=[],[],["neutral","corners","edges","blink"],{}
    want_editor=target in ("editable","full")
    want_live=target in ("live","full")
    width,display=plan["sourceFacePx"],plan["displayFacePx"]
    if width is None or display is None:
        issues.append("缺少原画和展示脸宽")
    else:
        need(all(type(v) is int and v>0 for v in (width,display)), "脸宽应为正整数像素")
        if display>width:
            notices.append("展示比原画放大 %.2f 倍，需检查原生分辨率下的眼睑、手腕和发缘" % (display/width))
    if turn=="wide":
        required.append("sideRefs")
    else:
        notices.append("只验证小幅转动，不能据此承诺大侧脸")
    if grip!="free":
        required.append("gripContact")
    if grip=="release":
        required.append("releaseFrames")
    if grip=="held":
        notices.append("握持只验接触，不涵盖松手或换姿势")
    if coverage=="unknown":
        issues.append("未核对被遮挡区域")
    elif coverage=="shared":
        required.append("limitedMotion")
        notices.append("共用变形只适于实测范围，保留未补齐的区域清单")
        if turn=="wide" or grip=="release":
            issues.append("要求大转面或松手但底层未补齐，先补绘再测")
    else:
        required.append("underlay")
    if want_editor:
        required.append("editorReload")
        if not source:
            issues.append("缺少独立分层复排报告")
    if source:
        need(source.get("schema")==1 and source.get("count",0)>0
             and len(source.get("sourcePNGs",{}))==source["count"], "源层报告格式错误")
        if not source.get("matchesAtlas"):
            issues.append("源层未通过复排")
        if source.get("sourceArtWarning"):
            notices.append("MissingSourceArt 警告保留，不能承诺原始 PSD 可还原")
        if want_editor and not source.get("editorSHA"):
            issues.append("未核对 CMO3")
        if not source.get("sourceDigestChecked") or not source.get("editorDigestChecked"):
            notices.append("早期构建缺少完整原件摘要，仅核对现有可验证内容")
    if want_live:
        required.extend(["hostLoad","tracking","hostReload"])
    for key,row in plan["checks"].items():
        need(isinstance(row,list) and len(row)==2, "检查项格式错误 "+key)
        state,refs=row
        need(state in ("untested","passed","failed","skipped") and isinstance(refs,list), "检查状态无效 "+key)
        hashes=[]
        for rel in refs:
            need(isinstance(rel,str), "证据须使用项目内相对路径")
            path=confined(project,rel)
            need(path.stat().st_size>0, "证据为空 "+key)
            hashes.append(sha(path))
        need(state not in ("passed","failed") or hashes, "已测项缺证据 "+key)
        records[key]=dict(reported=state,files=hashes)
        if key in required and state!="passed":
            issues.append(key+" 未通过或未测")
    return dict(schema=1,target=target,required=required,issues=issues,limitations=notices,
                records=records,evidenceComplete=not issues,automaticVisualTest=False,
                automaticLiveTest=False,sourceMoc=source.get("compiledMocSHA") if source else None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("project",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--target",choices=("preview","editable","live","full"),default="preview")
    p.add_argument("--source-report",type=Path)
    a=p.parse_args()
    try:
        need(a.project.is_dir(), "缺项目目录")
        result=assess(load(a.plan),a.project,a.target,load(a.source_report) if a.source_report else None)
        save(a.out,result)
    except (ValueError,OSError,KeyError,AttributeError,TypeError) as exc:
        p.error(str(exc))
    print("证据清单完整",result["evidenceComplete"],"缺项",result["issues"],"限制",result["limitations"])
    if not result["evidenceComplete"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
