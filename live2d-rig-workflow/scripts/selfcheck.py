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
