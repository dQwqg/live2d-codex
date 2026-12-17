# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""对照两次 preview.py --all-frames 的逐帧无损画面。"""
import argparse
from pathlib import Path
from PIL import Image
import numpy as np
from workspace import confined, load, save, sha
from materials import need


def frames(root):
    r = load(confined(root, "report.json"))
    need(r.get("schema")==2 and r["allFrames"] and len(r["samples"])==r["frames"]>0, "请重新导出完整无损序列")
    need(sha(confined(root,"actual.csv"))==r["actualSHA"], "实际参数文件已更改")
    return r


def pixels(root, row, i, size):
    name = f"frame-{i:05d}.png"
    need(row["frame"]==i and row["file"]==name, "帧号或文件错位")
    f = confined(root,name)
    need(sha(f)==row["sha256"], "无损帧指纹已改变 " + name)
    with Image.open(f) as im:
        need(im.mode=="RGBA" and im.format=="PNG" and list(im.size)==size, "尺寸或通道不匹配")
        return np.asarray(im,dtype=np.int16)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("before",type=Path)
    p.add_argument("after",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    need(a.before.resolve()!=a.after.resolve(),"请用两份独立导出")
    need(not any(a.out.resolve().is_relative_to(x.resolve()) for x in (a.before,a.after)), "报告写在对照目录外")
    l,r = frames(a.before),frames(a.after)
    for k in ("frames","resolution","inputSHA","fps","warmup","view","zoom","offset","background","renderer","events","physicsSHA"):
        need(l[k]==r[k],"对照条件不同 "+k)
    diffs=[]
    for i,(u,v) in enumerate(zip(l["samples"],r["samples"])):
        need(u["requested"]==v["requested"],"输入不一致")
        x,y = [pixels(root,row,i,l["resolution"]) for root,row in ((a.before,u),(a.after,v))]
        d=np.abs(x-y)
        if d.any():
            yy,xx=np.where(np.any(d!=0,axis=2))
            box=[int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)]
            diffs.append(dict(frame=i,boxXYXY=box,changedPixels=len(xx),maxChannel=int(d.max())))
    out=dict(before=l["source"],after=r["source"],frames=l["frames"],differentFrames=len(diffs),
             actualFilesIdentical=l["actualSHA"]==r["actualSHA"],differences=diffs,
             worst=max(diffs,key=lambda v:(v["maxChannel"],v["changedPixels"]),default=None),
             pixelMatch=not diffs,liveTest=False)
    save(a.out,out)
    print("对照帧数",l["frames"],"差异帧数",len(diffs))
    if diffs:
        raise SystemExit(1)


if __name__=="__main__":
    main()
