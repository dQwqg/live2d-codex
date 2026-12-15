import json
import math
from pathlib import Path

work = Path(".")
layout = json.loads((work / "03_pack/layout.json").read_text("utf-8"))
assert len(layout["list"]) == 1, "练习只接受一张已定位的部件"
part = layout["list"][0]
assert not part.get("hidden") and not part.get("mask")
x0, y0, x1, y1 = part["box"]
w, h = x1 - x0, y1 - y0
assert x0 >= 0 and y0 >= 0 and min(w, h) > 0
margin = max(w, h) * 0.30
pivot_x, pivot_y = (x0 + x1) / 2, y0
nx, ny = 5, 8

def key(amount):
    delta = []
    for j in range(ny + 1):
        v = j / ny
        theta = math.radians(3.2) * amount * v * v * (3 - 2*v)
        for i in range(nx + 1):
            x, y = x0 + w*i/nx, y0 + h*v
            a, b = x - pivot_x, y - pivot_y
            dx = (math.cos(theta)-1)*a - math.sin(theta)*b
            dy = math.sin(theta)*a + (math.cos(theta)-1)*b
            delta.extend([dx, dy])
    return delta

spec = {
  "name": "挂件局部练习",
  "canvas": [math.ceil(max(x1+margin, 1)), math.ceil(max(y1+margin, 1)), 1],
  "parameters": [
    {"id": "ParamPendant", "label": "垂饰轻摆", "group": "附件", "range": [-1, 0, 1]}
  ],
  "warps": [
    {"id": "PendantAnchor", "label": "挂点", "parent": None,
     "box": [x0-margin, y0-margin, x1+margin, y1+margin],
     "grid": [3, 3], "shape": None}
  ],
  "meshes": [
    {"id": part["id"], "parent": "PendantAnchor", "grid": [nx, ny],
     "shape": {"axes": {"ParamPendant": [-1, 0, 1]},
               "cells": {"0": key(-1), "1": [], "2": key(1)}},
     "opacity": None}
  ]
}
with (work / "04_practice.json").open("x", encoding="utf-8") as f:
    json.dump(spec, f, ensure_ascii=False, indent=2)
