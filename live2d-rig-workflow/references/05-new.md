# 05　让新角色真正动起来

新角色继承制作方法，重新测量自己的五官、发际线、肩点和衣片。不能把角色 A 的坐标和纹理贴到角色 B 的网格上。开工时先让一只眼真实闭合、看向左右，确认能走通编译和回读，再拓展其他区域。

## 手工编辑器路线

1. 将整理好的分层稿导入新文档，保留每个部件的设计位置和分组。选中若干部件隐藏、显示，确认没有整张立绘压在顶层。将基准人像放到独立参考窗口，不参与运行渲染。
2. 为所有需要变形的部件创建网格。眼线沿睑缘加密，脸颊沿轮廓布点，瞳孔高光可稀疏，肩部为连接处留完整网格。检查透明区域不要带其他部件的残线。
3. 按整体、躯干、头、局部的顺序建立父变形器，先在默认帧把组件放进去。建立参数时先填默认值再加左右端。存一份完全中性的检查姿势。
4. 绑定左右眼开合，眼白裁切虹膜、高光。先完成原画角度，再增加视线、面部转向和笑眼。分层完成默认、边缘和中间的关键形。每完成一个局部就同尺度复查。
5. 逐步加入胸前衣片、发丝、手臂、裙摆、饰品、表情、物理。先关闭物理测试网格本身，再开物理检查动态。每次另存一个可回退副本。
6. 编排纹理图集，导出运行文件。手工路线不要求把工程重写成下面的 JSON。可以直接用 `audit.py` 检查导出的模型入口和引用。

## 数据驱动路线

本包把“当前角色该怎样动”放在另行编写的绑定数据中。编译器只读数值，不扫描硬盘寻找旧角色，不执行输入工程里的 Python。`rigdata.py init` 仅填入姓名、设计画布、层 ID，父级和格数故意留给制作者填写。

### 顶层字段

| 字段 | 含义 |
|---|---|
| name | 本次角色或测试件名称，不继承另一角色的模型 ID |
| canvas | `[设计宽,设计高,文档倍率]`，同第 02 章 |
| parameters | 每条含 id、label、group、range。range 的顺序固定为最小、默认、最大，ID 以 Param 开头 |
| warps | 按父级在前排列，含 id、label、parent、box、grid、shape。最外层 parent 填 null |
| meshes | 与图集 ID 一一对应，含 id、parent、grid、shape、opacity。每个部件明确指向一个已定义变形器 |

### 关键形的存法

`shape` 和 `opacity` 可以为 `null`。非空时包含 `axes` 和 `cells`。`axes` 是按插入顺序排列的参数及其严格递增节点。每条轴应覆盖参数两端和默认值。`cells` 按节点下标索引，从零开始。不能把参数的实际值误写成下标。多轴时下标以英文逗号连接，不带空格。

```json
{
  "axes": {
    "ParamLookX": [-1, 0, 1],
    "ParamLookY": [-1, 0, 1]
  },
  "cells": {
    "0,0": [], "0,1": [], "0,2": [],
    "1,0": [], "1,1": [], "1,2": [],
    "2,0": [], "2,1": [], "2,2": []
  }
}
```

这是索引示例。几何中的 `[]` 明确表示该节点没有局部位移。所有节点都一样不会产生运动。透明度节点直接写 0～1 的数，不能用空数组代替。几何数据以设计单位记录相对原始矩形格点的位移，扁平排列为 `[dx0,dy0,dx1,dy1,…]`。完整非空数组的长度为 `2×(nx+1)×(ny+1)`。同一节点不额外再减静止位置，编译器会对 ArtMesh 做默认形相减。

### 可执行的微型绑定练习

下面是一段独立的数学练习，需要自己准备一个可左右移动的单独小部件，例如一枚吊坠的透明 PNG。先按第 02 章装入这一个部件，输出目录用 `03_pack`，在同一工作目录保存以下代码为 `practice.py`。练习只验证编译过程、顶点顺序和父框，不等同于完整的角色绑定。

带完整工作流包时，下面的 Python 代码已经存放在 `scripts/practice.py`。可按第 17 章用 `materials.py single` 自动建立单块练习清单。整个练习在单独空目录操作，避免占用正式工程名。

```python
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
```

```powershell
python ./practice.py
python "$S/scripts/rigdata.py" check ./03_pack ./04_practice.json
python "$S/scripts/compile_model.py" ./03_pack ./04_practice.json ./05_practice --editor --core
```

预期一个图层、一个变形器、一个参数、54 个网格顶点、80 个三角形。参数为零时回到原图，上沿不动，下沿有小幅转动。看起来整块平移时，检查顶点行序和权重是否随纵向变化。细长部件应按实际挂点改支点与网格，过宽而很薄的练习件可能在旋转时局部翻折，应缩小角度或换合适的部件。文档的宽与高乘以倍率后要能落在整像素上。正式工程的 canvas 必须使用统一设计画布，不能沿用这个练习按单块边界决定的画布。

### 从局部扩到完整角色

1. 用 `rigdata.py init` 从实际图集生成一份完整清单。按 ID 对照语义，不按文件夹遍历位置猜左右。一个新增饰品可以只继承父级，没有强制要求每层都有独立轴。
2. 先只实现头部和一只眼。建立头父级、眼区父级、睑缘分支与眼球分支。眼白和上下睑引用同一组开合曲线，瞳孔和高光使用同一眼白遮罩。按第 07 章试闭眼和视线四角。另一只眼重新测量。
3. 给脸、发根、颈和身体建立连续支点。用函数按格点生成本项目的形变场，保存到数值清单。把这些作者函数也放在自己的工程里，不能只留一个导出的二进制文件。
4. 后续变更只重算相关几何。改变原图框、父级范围或拓扑时，从该节点往下检查所有子层。先用简化输入定位，再把缺失的交叉节点补完。
5. 用第 04 章真实导出，再按第 11 章复核。局部编译通过只能证明本次局部链路可用。还要检查整体、表情、物理和实际构图。


本工作流、脚本和文档禁止商业使用。
