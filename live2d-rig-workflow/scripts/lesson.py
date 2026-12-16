# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""第 17 章练习。把读者自己的单挂件练习扩展为惯性、透明度开关和测试轨迹，所有输出都在新目录。"""

import argparse

from materials import need, putcsv
from rigdata import check
from workspace import folder, load, save


def run(opt):
    rig = load(opt.base)
    check(opt.packed, rig)
    need(
        len(rig["meshes"]) == 1 and [p["id"] for p in rig["parameters"]] == ["ParamPendant"],
        "仅用于第 05 章单挂件练习",
    )
    need(
        rig["meshes"][0].get("opacity") is None and rig["parameters"][0]["range"] == [-1, 0, 1],
        "请使用未加入透明度的初级练习",
    )
    d = folder(opt.out)
    ctl = d / "controls"
    ex = ctl / "Expressions"
    ex.mkdir(parents=True)
    rig["parameters"].extend(
        [
            dict(id="ParamDrive", label="摆动输入", group="练习", range=[-1, 0, 1]),
            dict(id="ParamDim", label="淡化", group="练习", range=[0, 0, 1]),
        ]
    )
    rig["meshes"][0]["opacity"] = dict(axes={"ParamDim": [0, 1]}, cells={"0": 1, "1": 0.55})
    check(opt.packed, rig)
    save(d / "authored.json", rig)
    save(
        ctl / "index.json",
        dict(Expressions=[dict(Name="Dim", File="Expressions/Dim.exp3.json")], Motions={}),
    )
    save(
        ex / "Dim.exp3.json",
        dict(
            Type="Live2D Expression",
            FadeInTime=0.2,
            FadeOutTime=0.28,
            Parameters=[dict(Id="ParamDim", Value=1, Blend="Overwrite")],
        ),
    )

    def xy(x, y):
        return dict(X=x, Y=y)

    def par(k):
        return dict(Target="Parameter", Id=k)

    def norm(n):
        return dict(Minimum=-n, Default=0, Maximum=n)

    group = dict(
        Id="PhysicsSetting1",
        Input=[dict(Source=par("ParamDrive"), Weight=100, Type="X", Reflect=False)],
        Output=[
            dict(
                Destination=par("ParamPendant"),
                VertexIndex=1,
                Scale=3.1,
                Weight=100,
                Type="Angle",
                Reflect=False,
            )
        ],
        Vertices=[
            dict(Position=xy(0, 0), Mobility=1, Delay=1, Acceleration=1, Radius=0),
            dict(Position=xy(0, 6), Mobility=0.7, Delay=0.27, Acceleration=8, Radius=6),
        ],
        Normalization=dict(Position=norm(2), Angle=norm(12)),
    )
    meta = dict(
        PhysicsSettingCount=1,
        TotalInputCount=1,
        TotalOutputCount=1,
        VertexCount=2,
        Fps=60,
        PhysicsDictionary=[dict(Id="PhysicsSetting1", Name="挂件练习")],
        EffectiveForces=dict(Gravity=xy(0, -1), Wind=xy(0, 0)),
    )
    save(ctl / "native.physics3.json", dict(Version=3, Meta=meta, PhysicsSettings=[group]))
    putcsv(
        d / "keys.csv",
        [
            ["seconds", "ParamDrive", "ParamDim"],
            [0, 0, 0],
            [0.25, 0, 0],
            [0.65, 0.46, 0],
            [1.2, 0.46, 0],
            [1.5, -0.45, 1],
            [1.85, -0.45, 1],
            [2.35, 0, 0],
            [4, 0, 0],
        ],
    )
    print("已写入练习目录。ParamDrive 为输入，ParamPendant 只由物理驱动。")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("packed")
    p.add_argument("base")
    p.add_argument("out")
    run(p.parse_args())
