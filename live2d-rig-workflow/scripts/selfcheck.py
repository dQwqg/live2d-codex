# 本工作流、脚本和文档禁止商业使用。详见 NOTICE.txt。
"""离线快速自检。只用标准库、合成数字和临时目录，不接触模型或宿主。"""
import csv
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from audit import supplemental
from event_check import analyze
from evidence import actual
from portable import DATA, ROOT, brief
from usage_estimate import estimate


class QuickCheck(unittest.TestCase):
    def test_fit(self):
        from copy import deepcopy
        from fit_check import compare, section, validate
        from workspace import load
        plan = load(ROOT/"assets/fit.json")
        ids = {n for look in plan["looks"] for n in look["layers"]}
        validate(plan, ids)
        for k, v in (("levels", {"a": .3, "b": .3}), ("halfWidth", float("nan")),
                     ("axis", plan["axis"][::-1]), ("parameter", " bad ")):
            with self.assertRaises(ValueError):
                validate({**plan, k:v}, ids)
        for k, v in (("limits", {"waist":[1., .4]}), ("value", 0), ("layers", ["not-a-layer"])):
            bad = deepcopy(plan)
            bad["looks"][1][k] = v
            with self.assertRaises(ValueError):
                validate(bad, ids)
        # Outer islands are excluded. A hole on the centreline or a crop fails closed.
        self.assertEqual(section([1,0,1,1,1,0,1]), ((-1.5, 1.5), ""))
        self.assertEqual(section([0,1,0,1,0])[1], "open-centre")
        self.assertEqual(section([0,1,1,1,1])[1], "clipped")
        self.assertEqual(compare((-2.5, 2.5), (-5., 5.), None), (.5, ""))
        self.assertEqual(compare((-2.5, 2.5), (-5., 5.), [.8, 1.1]), (.5, "width-ratio"))
        self.assertEqual(compare(None, (-5., 5.), [.8, 1.1]), (None, "unmeasured"))

    def test_outfit_reference(self):
        from pose_input import baseline, pose_rows
        from types import SimpleNamespace
        model = SimpleNamespace(index={"ParamMode":0, "ParamBend":1}, names=["ParamMode","ParamBend"],
                                min=[0,-1], max=[3,1])
        def base(*pairs):
            return baseline(model, SimpleNamespace(base=pairs))
        locked = base("ParamMode=2")
        self.assertEqual(locked, {"ParamMode":2.})
        for args in [("Bad=1",), ("ParamMode=4",), ("ParamMode=nan",), ("ParamMode",),
                     ("ParamBend=inf",), ("ParamMode=1","ParamMode=1")]:
            with self.assertRaises(ValueError):
                base(*args)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"test.csv"
            def run(text):
                p.write_text(text, encoding="utf8")
                return list(pose_rows(model,p,locked,continuous=text.startswith('frame,')))
            self.assertEqual(run("ParamBend\n.9\n")[0][0], {"ParamBend":.9,"ParamMode":2.})
            self.assertEqual(run("frame,ParamMode,ParamBend\n7,2,.2\n8,2,.6\n")[-1][0]["ParamBend"],.6)
            for raw in ["ParamMode,ParamBend\n1,.4", "ParamBend,ParamBend\n0,0", "ParamBend\n",
                        "ParamBend\nnan", "ParamBend\n0,1", "frame,ParamBend\n0,0\n2,1"]:
                with self.assertRaises(ValueError):
                    run(raw)

    def test_anchor_order(self):
        from arm_motion import choose_anchor, inspect
        with (ROOT/"assets/arm-samples.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        rows[2]["palm_open.opacity"] = "1.00000035"
        rows[2]["palm_rest.opacity"] = "1.00000023"
        report, trace = inspect(rows,60,.55)
        self.assertEqual(trace[1][5], "palm_rest")
        self.assertEqual(report["selection"],"opacity")
        for row in rows:
            for i, name in enumerate(["shoulder","elbow","wrist","palm_rest","palm_open"]):
                row[name+".order"] = str(i)
        rows[2]["palm_open.opacity"] = ".72"
        report, trace = inspect(rows,60,.55)
        self.assertEqual(trace[1][5], "palm_open")
        self.assertEqual(report["selection"],"layer-contribution")
        rows[2]["palm_open.order"] = "3"
        with self.assertRaises(ValueError):
            inspect(rows,60,.55)
        del rows[0]["elbow.order"]
        with self.assertRaises(ValueError):
            inspect(rows,60,.55)
        self.assertIsNone(choose_anchor([(0., "off", (0,0))],1.e-7,None,None))

    def test_arm_sequence(self):
        from arm_motion import inspect, wrap
        with (ROOT/"assets/arm-samples.csv").open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        def run(r):
            return inspect(r,60,.7,max_step=.25,max_turn=30,max_return=.03,min_travel=.2)[0]
        good = run(rows)
        self.assertEqual(good["failures"],[])
        self.assertEqual(good["frames"],7)
        self.assertEqual(len(good["switches"]),2)
        self.assertEqual(good["peaks"]["handoff"]["value"],0.)
        self.assertEqual(good["peaks"]["palmRatio"]["value"],1.)
        self.assertEqual(inspect(rows,30,.65,max_switch=.05)[0]["failures"],[])
        self.assertEqual(wrap(-358),2.)
        self.assertEqual(wrap(358),-2.)
        def changed(i, **fields):
            return [dict(row, **fields) if j==i else row for j,row in enumerate(rows)]
        diff = changed(3,**{"palm_open.x":"9"})
        self.assertEqual(inspect(diff,60,.7,max_switch=.1)[0]["failures"][0][1],"handoff")
        for i, change, kind in [(4,{"wrist.x":"17"},"step"),(4,{"palm_open.x":"22"},"turn"),
                                (7,{"wrist.y":"18"},"returnError")]:
            self.assertIn(kind,[r[1] for r in run(changed(i, **change))["failures"]])
        for case in [rows[:3],rows[:4]+rows[5:],changed(2,**{"palm_rest.opacity":"0"}),
                     changed(3,**{"shoulder.x":"nan"}),changed(4,test="boundary")]:
            with self.assertRaises(ValueError):
                run(case)
        still = [dict(rows[1], sample=str(i)) if i else rows[0] for i in range(len(rows))]
        self.assertIn("travel",[r[1] for r in run(still)["failures"]])

    def test_wardrobe(self):
        from wardrobe_check import parse, select, evaluate
        from workspace import load
        data = load(ROOT/"assets/wardrobe.json")
        alpha = dict(Coat=1.,Cuff=1.,Skirt=1.,Blouse=0.,Bracelet=0.,RestHand=1.,OpenHand=0.,OldPatch=0.)
        _, hi, lo, looks, pool = parse(data,set(alpha))
        self.assertEqual(set(pool),set(alpha))
        def run(value, **updates):
            return [x[0] for x in evaluate(select(looks,value),dict(alpha,**updates),hi,lo)]
        self.assertEqual(run(0), [])
        self.assertEqual(run(1,Coat=0., Cuff=0., Blouse=1., Bracelet=1.), [])
        self.assertIsNone(select(looks,.5))
        self.assertEqual(run(0,RestHand=.3,OpenHand=.2),["handoff"])
        self.assertEqual(run(0,Skirt=.1),["missing"])
        self.assertEqual(run(1,Blouse=1., Bracelet=1.),["leak","leak"])
        self.assertEqual(run(0,OldPatch=.3),["leak"])
        with self.assertRaises(ValueError):
            parse(data,set(alpha)-{"Coat"})
        with self.assertRaises(ValueError):
            parse(dict(data,on=.01),set(alpha))
        with self.assertRaises(ValueError):
            run(0,Coat=float("nan"))
        data["looks"][1]["value"]=0.
        with self.assertRaises(ValueError):
            parse(data,set(alpha))

    def test_stance(self):
        from stance_check import inspect
        with (ROOT/'assets/stance.csv').open(encoding='utf-8-sig') as f:
            rows=list(csv.DictReader(f))
        def run(r):
            return inspect(r,.1,.05,5)[0]
        ok=run(rows)
        self.assertEqual(ok['failureCount'],0)
        self.assertEqual(ok['rangeX']['hem'],3)
        self.assertEqual(ok['rangeX']['armL'],1)
        for key,v in [('left_x','55'),('seam_gap','.3'),('overlap','0')]:
            bad=[dict(row) for row in rows]
            bad[1][key]=v
            self.assertGreater(run(bad)['failureCount'],0)
        for key,v in [('frame','0'),('body_x','nan'),('support',''),('overlap','-1')]:
            bad=[dict(row) for row in rows]
            bad[1][key]=v
            with self.assertRaises(ValueError):run(bad)
        with self.assertRaises(ValueError):run(rows[:1])

    def test_scope(self):
        from readiness import assess
        from workspace import load
        plan=load(ROOT/"assets/limits.json")
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/"example.txt").write_text("synthetic review")
            plan.update(sourceFacePx=200,displayFacePx=300,coverage="shared")
            for k in ("neutral","corners","edges","blink","gripContact","limitedMotion"):
                plan["checks"][k]=["passed",["example.txt"]]
            self.assertTrue(assess(plan,folder)["evidenceComplete"])
            for target in ("live","editable","full"):
                self.assertFalse(assess(plan,folder,target)["evidenceComplete"])
            for key,value in [("turn","wide"),("grip","release"),("coverage","unknown")]:
                self.assertFalse(assess({**plan,key:value},folder)["evidenceComplete"])
            plan["checks"]["hostLoad"]=["passed",[]]
            with self.assertRaises(ValueError):
                assess(plan,folder,"live")

    def test_routes(self):
        chapters = {int(p.stem.split("-")[0]) for p in (ROOT/"references").glob("*.md")}
        for task, (_, _, _, ids) in DATA["tasks"].items():
            self.assertTrue(ids and set(ids) <= chapters and len(ids) == len(set(ids)))
            for ability in DATA["profiles"]:
                short = brief(task, ability, compact=True)
                self.assertLess(len(short), len(brief(task, ability)))
                self.assertIn("禁止商业使用", short)
                self.assertIn("dQwqg", short)

    def test_table(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            def read(rows):
                with (p/"actual.csv").open("w", encoding="utf-8-sig", newline="") as f:
                    csv.writer(f).writerows(rows)
                return actual(p, {"frames":2, "parameterIDs":["A","B"]})
            cols, a, b = ["frame","A","B"], [0,1,0], [1,2,0]
            self.assertEqual(read([cols,a,b])[1]["A"], 2)
            for rows in ([cols,a], [cols,a,a], [cols,a,[1,"NaN",0]], [cols,a,[1,0]],
                         [["frame","A","A"],a,b], [cols,a,[1,0,"inf"]]):
                with self.assertRaises(ValueError):
                    read(rows)

    def test_two_triggers(self):
        log = dict(fps=30, frames=15, events=[
            dict(frame=i, action="motion", target="Demo", parameters=["A"], duration=.2)
            for i in (0,6)], source="example", actualSHA="example")
        def test(second, tail=0):
            signal = [0,1,.5,0,0,0] + second + [0,0,tail]
            return analyze(log, [{"A":v} for v in signal], "Demo", "A", 0,.4,2,3,.01,.9,"up",50)["passed"]
        GOOD = [0,1,.5,0,0,0]
        self.assertTrue(test(GOOD))
        self.assertFalse(test(GOOD,.1))
        for case in ([0]*6, [0,-1,0,0,0,0], [0,.6,.3,0,0,0], [0,0,0,1,0,0]):
            self.assertFalse(test(case))

    def test_personal_files(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p/"keep.txt").write_text("example")
            initial, n, k = supplemental(p, {}, {}, {"Keep.txt":"digest"})
            self.assertEqual((n,k), (1,1))
            (p/"keep.txt").write_text("changed")
            self.assertNotEqual(initial, supplemental(p, {}, {}, {})[0])

    def test_usage(self):
        v = estimate(100000,80000,10000,[100,5,500],2,[10,13],True)
        self.assertEqual(v["totalTokens"],110000)
        self.assertEqual(Decimal(v["estimatedCredits"]),Decimal("14.8"))
        self.assertEqual(v["observedPercentagePoints"],"3")
        self.assertIsNone(estimate(0,0,0)["estimatedCredits"])
        for args in ((2,3,1),(1,0,-1),(1,0,1,[1,"NaN",1]),(1,0,1,None,1,[20,10],True),
                     (1,0,1,None,1,[10,20],False)):
            with self.assertRaises(ValueError):
                estimate(*args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
