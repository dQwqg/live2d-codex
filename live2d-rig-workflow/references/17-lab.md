# 17　从一个自备部件跑通全流程

这是一节可重复的小实验。目标是在开始复杂角色前，用读者自己的一件透明小挂件，验证 PNG、图集、绑定、MOC、CMO、原生物理、表情、时间曲线、逐帧渲染和 Core 回读能够衔接。练习不含任何图片，也不需要此前某个角色的文件。不要把练习产物放入直播模型目录。

## 准备一个隔离工作区

使用第 03 章的工具目录与当前终端环境。先验证程序版本和依赖。准备一张 8 位单帧 RGBA PNG，以细长吊坠、书签或挂穗为宜，画面上沿是固定端。物体占据主要区域，四周还有透明像素，长宽都不超过 4080 像素。用新目录内的 `pendant.png` 作为输入名。只有大幅角色原图时不用为练习强行改它，改用现成的一枚独立小物件。

```powershell
# $S 指向含 SKILL.md 的目录，当前工作目录是新建练习区
$Piece = (Resolve-Path -LiteralPath './pendant.png').Path
python "$S/scripts/workspace.py" doctor
python "$S/scripts/materials.py" single "$Piece" ./02_one
node "$S/scripts/atlas.cjs" ./02_one/ready ./03_pack
python "$S/scripts/practice.py"
python "$S/scripts/rigdata.py" check ./03_pack ./04_practice.json
python "$S/scripts/compile_model.py" ./03_pack ./04_practice.json ./05_practice --editor --core
```

每条命令返回成功再执行下一条。PowerShell 可用 `if ($LASTEXITCODE) { throw 'step failed' }` 检查上一条外部命令。输出路径已存在会停止，重跑请在新的空练习区进行。`single` 仅为一张自备部件建立练习定位，正式角色应按原画填写第 02 章的图层表。`practice.py` 要求当前工作目录有 `03_pack/layout.json`，写出 `04_practice.json`。第 05 章给出了完整计算。

### 先检查第一版

检查 `05_practice/check.json`、`graph.json`、`Character/`、`Editor/`。预期 1 个部件、1 个父变形器、1 个参数、54 个顶点、80 个三角形、1 张图集。运行参数 `ParamPendant` 的三档是 −1、0、1。支点附近权重为零，下缘最大转动 3.2 度。编译器按所有关键形检查局部三角形与父框。过扁的部件若发生翻转，换成合适部件，或者在练习脚本自己的副本里减少角度并重新生成绑定数据。

```powershell
python "$S/scripts/preview.py" ./05_practice/Character ./06_pose --axis ParamPendant --size 512 768
node "$S/scripts/atlas.cjs" ./02_one/ready ./03_pack_again --locked ./03_pack/layout.json --check ./03_pack/Character
```

静帧共三张，依次为默认、最小、最大。严格复排会对照整页 RGBA。小件的顶端必须稳定。参数变了但下端完全不动时，先排查实际图块、绑定轴的格子与位移顺序。

## 第二版加入物理和一项表情

```powershell
python "$S/scripts/lesson.py" ./03_pack ./04_practice.json ./17_lab
python "$S/scripts/compile_model.py" ./03_pack ./17_lab/authored.json ./17_build --controls ./17_lab/controls --core --editor
python "$S/scripts/audit.py" ./05_practice/Character --compare ./17_build/Character --out ./17_changes.json
```

`lesson.py` 只接受前一步的单挂件练习。它在新目录中创建绑定数据和控制文件。`ParamDrive` 的输入范围为 −1、0、1，不直接绑定顶点，作为物理输入。`ParamPendant` 仍绑定几何，这次通过物理输出写入。`ParamDim` 最小、默认、最大为 0、0、1，控制两档透明度 1 和 0.55。`Dim.exp3.json` 以 Overwrite 将其设为 1。此练习用于理解透明度与形状分别控制，不会绘制新物件。

| 练习项 | 具体值 | 应该观察什么 |
|---|---|---|
| 物理输入 | ParamDrive，X，权重 100，Reflect 关闭 | 参数被标为未直接绑定时，核对它的物理用途 |
| 归一化 | Position −2、0、2，Angle −12、0、12 | 输入与输出范围不要混用 |
| 根粒子 | 坐标 (0,0)，半径 0 | 根不作为输出段 |
| 第 1 段 | (0,6)，半径 6，Mobility 0.70，Delay 0.27，Acceleration 8 | 记录响应与回停，参数值仅用于练习 |
| 输出 | 选第 1 段 Angle，Scale 3.1，权重 100，Reflect 关闭 | 操作输入时摆动，停稳回原点 |
| 时间 | 物理 60 fps，重力 (0,−1)，风 (0,0) | 同一时间步长复查相位 |
| 表情 | ParamDim 从 0 到 1，淡入 0.20 秒，淡出 0.28 秒 | 关闭后透明度回到 1 |

`17_changes.json` 应显示新增物理和一个表情引用，MOC、显示信息和模型入口有变化。图集没有改动。这里没有 VTS 个人配置，检查器会明确报告未验证映射。带物理编译要同时确认 `check.json` 的 `editable.physics` 与 `physicsGroups` 都为 1。

### 再运行四秒回放

```powershell
python "$S/scripts/tracks.py" ./17_build/Character ./17_lab/keys.csv ./17_motion --fps 60
python "$S/scripts/preview.py" ./17_build/Character ./17_movie --csv ./17_motion/preview.csv --native ./17_build/Editor/Character.physics3.json --video --size 512 768 --fps 60
python "$S/scripts/stress.py" ./17_build/Character ./17_verify --csv ./17_movie/actual.csv
```

这段练习直接驱动 `ParamDrive` 与 `ParamDim`。它演示物理与透明度，未通过 VTS 触发表情键。检查 `17_movie/actual.csv`，输入先向正、再向负、最后回中。`ParamPendant` 的结果应有正负变化，静止后回到接近零。实测参考环境中约为 −0.255～0.577，最后为 0。换实现或改变步长时以实际结果为准。测试轨迹不能再多给一列 ParamPendant，否则会与物理重复驱动。

4 秒 60 fps 输出 240 帧，几何复查另加一帧静止基准，共 241 次。用第 13 章方法验证 MP4。再把 `17_build/Editor/Character.cmo3` 在可用的编辑器内作为副本打开，验证支点、局部关键形、参数和物理。未执行界面验证时保留未测状态。

## 将练习方法迁移到正式工程

- 单个 PNG 的练习边距改为每一块在原始设计画布上的真实位置。保留分辨率、图层来源、补画范围、遮罩、可见性和顺序。
- 一个挂点替换为躯干、头、眼区、发根、衣领等父级。每个父级仅写自己负责的运动。网格格数按形变梯度与纹理细节调整。
- 一个单轴变形替换为多轴局部交叉。第一项就做最需要验证的部位，例如单眼眨动。保留该部位默认值、极限和中间形状，再叠加头部方向和表情。
- 单一惯性输出拓展为多个明确分工的控制量。先处理固定点与接缝，再调日常幅度。练习的 Scale 和角度不用于新人物标定。
- 所有示例动作和示例控制名只属于练习区。正式工程使用用户需要的命名、控制功能和输入范围。不要让 `Test.motion3.json` 或练习件作为正式人物附件随包发布。


本工作流、脚本和文档禁止商业使用。
