# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""Check grounded poses in fixed design coordinates. No third-party dependencies."""
import argparse, csv, json, math, sys
from pathlib import Path

FIELDS="frame support left_x left_y right_x right_y body_x waist_x wrist_l_x wrist_r_x hem_x seam_gap overlap".split()
def inspect(rows, drift, gap, min_overlap):
    if not all(math.isfinite(x) and x>=0 for x in (drift,gap,min_overlap)) or min_overlap==0:
        raise ValueError("容差需有限非负，最小重叠须为正")
    anchors={}; peaks={}; failures=[]; n=0; prev=None; times=[]
    ranges={k:[] for k in ('body','waist','armL','armR','hem')}
    for row in rows:
        if set(row)!=set(FIELDS):raise ValueError("列数或列名不匹配")
        try:
            i=int(row['frame']); s=row['support']
            d={k:float(row[k]) for k in FIELDS[2:]}
        except (ValueError, TypeError):
            raise ValueError("第 %d 行有空值或非数字"%(n+2))
        if i<0 or (prev is not None and i!=prev+1) or s not in ('L','R','LR'):
            raise ValueError("帧号须连续，支撑须为 L/R/LR")
        if not all(map(math.isfinite,d.values())) or min(d['seam_gap'],d['overlap'])<0:
            raise ValueError("无效坐标、间距或面积")
        n+=1;prev=i;times.append((i,s))
        def check(key,value,bad,minimum=False):
            if key not in peaks or (value<peaks[key][0] if minimum else value>peaks[key][0]):
                peaks[key]=[value,i]
            if bad: failures.append([i,key,value])
        for k,side in [('L','left'),('R','right')]:
            if k not in s:anchors.pop(k,None);continue
            pos=(d[side+'_x'],d[side+'_y'])
            anchor=anchors.setdefault(k,pos)
            dist=math.dist(pos,anchor)
            check('drift'+k,dist,dist>drift)
        check('seam',d['seam_gap'],d['seam_gap']>gap)
        check('overlap',d['overlap'],d['overlap']<min_overlap,True)
        for k,v in zip(ranges,[d['body_x'],d['waist_x'],d['wrist_l_x']-d['body_x'],d['wrist_r_x']-d['body_x'],d['hem_x']-d['waist_x']]):
            ranges[k].append(v)
    if n<2:raise ValueError("至少两帧")
    return dict(frames=n,extremes=peaks,rangeX={k:max(v)-min(v) for k,v in ranges.items()},
                untested=[k for k in 'LR' if 'drift'+k not in peaks],
                failureCount=len(failures),firstFailures=failures[:12]),times

def read(path,args):
    with path.open(encoding='utf-8-sig',newline='') as f:
        data=csv.DictReader(f,strict=True)
        if data.fieldnames!=FIELDS:raise ValueError("表头或顺序与模板不符")
        return inspect(data,args.drift,args.gap,args.min_overlap)

def main():
    p=argparse.ArgumentParser(description="定机位支撑、接缝与相对摆幅检查。未测试的支撑脚单列。")
    p.add_argument('csv',type=Path);p.add_argument('--before',type=Path)
    for k in ('drift','gap','min-overlap'):p.add_argument('--'+k,type=float,required=True)
    a=p.parse_args()
    try:
        out,t=read(a.csv,a)
        if a.before:
            old,t0=read(a.before,a)
            if t!=t0:raise ValueError("前后帧号或支撑相位不一致")
            out['before']=old
            out['changeX']={k:v-old['rangeX'][k] for k,v in out['rangeX'].items()}
        print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))
        return int(bool(out['failureCount']))
    except (OSError,csv.Error,ValueError,OverflowError) as exc:
        print(str(exc),file=sys.stderr);return 2
if __name__=='__main__':sys.exit(main())
