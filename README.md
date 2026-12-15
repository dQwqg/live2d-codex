# Live2D 制作工作流 · Codex

从角色原画、分层 PSD、透明 PNG 或已有 Live2D 工程出发，按步骤完成素材整理、网格绑定、动态调校与验收。既能用来制作新角色，也可以用来接手旧模型，定位某个角度、表情或动作下的问题。

**[下载完整工作流 ZIP](./Live2D制作工作流_交给新会话.zip?raw=1)**　·　[阅读完整手册](./Live2D制作工作流_单文件.md)　·　[复制开工指令](./先读我_发给新会话.txt)　·　[下载离线手册](./Live2D制作工作流_离线手册.html?raw=1)

包含 20 章中文操作指南、20 个通用工具模块、14 份记录模板和练习资料。离线手册支持全文搜索、代码复制、章节导航与验收清单。

**[单张立绘先生成缺件](./live2d-rig-workflow/references/01-art.md)**　单图先用内置生图工具生成无五官底脸，再把眉、眼、鼻、嘴按原位装回。提供参考提示词、补图记录表和退回重做条件。

**[手臂拆分与接缝](./live2d-rig-workflow/references/10-limbs.md)**　左右独立绑定，先补齐袖后被挡的配件，再查底图残影。新增 `arm_check.py` 跟踪每处搭接的三个标记，配合重叠面积与反向画面复查。

**[头发、裙摆摆动不自然](./live2d-rig-workflow/references/09-physics.md#查找意外跟随和重复轮廓)**　用 [physics_probe.py](./live2d-rig-workflow/scripts/physics_probe.py) 查每条物理输入会影响哪些网格，再检查发根、眼睛、腰线、袖口和裙边交界处。

**[转头时脸和眼睛不同步、脖子拉长或闭眼露白](./live2d-rig-workflow/references/19-turn.md)**　用[标记表](./live2d-rig-workflow/assets/turn-points.csv)和 [turn_check.py](./live2d-rig-workflow/scripts/turn_check.py) 追踪下巴、领口、眼角和发旋。标准三轴可采样 507 组姿态，筛出需要复看的画面，再对指定角度逐帧测单眼和双眼开合。

**[眨眼后睁不开的排查步骤](./live2d-rig-workflow/references/12-vts.md#眨眼后只睁一半如何分清模型和面捕问题)** 包含半闭眼案例、双眼独立校准和重新加载后的复测方法。[只读检查脚本](./live2d-rig-workflow/scripts/blink_check.py) 可用相同的输入比较新旧配置。

单图起步可看 [第 18 章　单张原画的头脸、头发与表情复查](./live2d-rig-workflow/references/18-regression.md)。新增闭眼和微张嘴逐帧检查、头发与饰品反向摆动测试，以及能列出表情覆盖冲突的 `regression.py`。

## 第一次使用

1. 下载完整 ZIP 并解压。把 `live2d-rig-workflow` 目录和本次要处理的角色素材交给 Codex，或在会话中明确指定它们的位置。
2. 复制下面的指令，把最后一句改成自己的制作目标。
3. 按 [构建环境](./live2d-rig-workflow/references/03-build.md) 检查本机依赖。首次试跑可用一张自备透明挂件 PNG，跟做 [单部件练习](./live2d-rig-workflow/references/17-lab.md)。

```text
先读 live2d-rig-workflow/SKILL.md 和 references/00-start.md，按这次任务选读对应章节。
只使用我本次提供的素材。先核对原画、现有模型与版本，在独立工程副本上实际制作。
遇到单图或缺失图层时，先用 view_image 看原件和遮挡关系，再用内置 image_gen 分次生成缺失的画面。单图脸先生成同脸型、同肤色与同光影的无五官底脸，检查通过后再装回独立五官。对闭眼线、口腔、发后皮肤、袖后配件和布料内衬同样优先用生图工具补齐。不要靠硬抠、模糊、取色涂平或拉伸边缘遮住缺口。原画已经完整、验收过的图层保留。左右手臂独立分组，分别驱动并复查肩、肘、袖口和腕部。
保留原画的五官、比例、线条和纹理，不要用 SVG 重画角色或用整图平移模拟绑定。
按第 18 章检查底脸、闭眼、微张嘴、发根、阴影与表情切换。先检查静态还原，再做头脸、表情、发丝、身体与物理。按第 19 章复查头颈分层、转头时的眼宽、发根与临近闭眼的遮挡。日常幅度与极限组合分开验收。
交付实际文件、同尺度对照、检查记录和未验证事项。未经要求不要替换正在使用的模型或配置。
本轮目标是……
```

### 作为 Codex 技能使用

将完整的 `live2d-rig-workflow` 目录放入自己的 Codex 技能目录，保留 `SKILL.md`、`agents`、`references`、`scripts` 和 `assets` 的相对位置。开启新会话后可以这样调用。

```text
$live2d-rig-workflow 请用我提供的原画和拆件制作模型，单图先用生图工具制作无五官底脸，再装五官并完成单眼眨动和视线测试，再继续整脸绑定。
```

也可以直接向会话提供 [SKILL.md](./live2d-rig-workflow/SKILL.md) 所在的完整目录。正式工程和输出请放在技能目录外。

## 按任务查阅

| 想做什么 | 先读哪些章节 |
| --- | --- |
| 接手新角色或已有模型 | [00 接手与基准](./live2d-rig-workflow/references/00-start.md) · [03 环境与依赖](./live2d-rig-workflow/references/03-build.md) |
| 处理原图、PSD 和透明拆件 | [01 拆层与还原](./live2d-rig-workflow/references/01-art.md) · [02 坐标、透明边与图集](./live2d-rig-workflow/references/02-atlas.md) |
| 绑定网格、变形器和关键形 | [05 新角色绑定](./live2d-rig-workflow/references/05-new.md) · [04 编译与回读](./live2d-rig-workflow/references/04-engine.md) |
| 转头时脖子拉长、远眼变形、闭眼露白 | [19 头颈与眨眼的联合复查](./live2d-rig-workflow/references/19-turn.md) |
| 调整转头透视、眨眼和口型 | [06 头部转面](./live2d-rig-workflow/references/06-head.md) · [07 五官、表情与单眼练习](./live2d-rig-workflow/references/07-face.md) |
| 修复发旋、投影与颈部错位 | [08 发丝、阴影与项圈](./live2d-rig-workflow/references/08-hair.md) |
| 调整胸前衣料弹性、手臂与腰链 | [09 跟随与回弹](./live2d-rig-workflow/references/09-physics.md) · [10 手臂与饰品](./live2d-rig-workflow/references/10-limbs.md) |
| 排查脸部变形、接缝和网格翻转 | [11 验收与极限组合](./live2d-rig-workflow/references/11-qa.md) · [14 故障排查](./live2d-rig-workflow/references/14-faults.md) |
| 配置面捕、热键或保留个人设置更新 | [12 VTube Studio](./live2d-rig-workflow/references/12-vts.md) |
| 制作正常幅度的模型展示视频 | [13 离屏预览和效果视频](./live2d-rig-workflow/references/13-video.md) |
| 暂停、恢复和跨会话交接 | [15 工程交接](./live2d-rig-workflow/references/15-handoff.md) · [交接表](./live2d-rig-workflow/assets/handoff.md) |
| 查看参数规模、脚本和测试口径 | [16 工具与数值索引](./live2d-rig-workflow/references/16-data.md) · [17 端到端练习](./live2d-rig-workflow/references/17-lab.md) |

## 本地工具

[脚本目录](./live2d-rig-workflow/scripts) 提供素材盘点、图集打包、绑定数据检查、模型编译、逐帧预览、几何压力测试和接缝重叠检测。[模板目录](./live2d-rig-workflow/assets) 提供图层表、五官标记、物理调校、验收与交接记录。

在仓库根目录运行以下命令检查依赖或查看帮助。

```powershell
python ./live2d-rig-workflow/scripts/workspace.py doctor
python ./live2d-rig-workflow/scripts/materials.py --help
python ./live2d-rig-workflow/scripts/audit.py --help
python ./live2d-rig-workflow/scripts/regression.py --help
python ./live2d-rig-workflow/scripts/blink_check.py --help
python ./live2d-rig-workflow/scripts/turn_check.py --help
python ./live2d-rig-workflow/scripts/physics_probe.py --help
```

- 基础盘点以 Python 3.12 为参考。自动排图集使用 Node.js、sharp 和 maxrects-packer。
- 通用编译路线在 Windows x64 环境测试，需要匹配的本地作者工具库与 JVM。Core 检查、离屏预览和视频导出另有依赖，详见第 03、13 章。
- 每个角色都需要自己的拆件、标记、网格与关键形。手册中的工程规模和数值只作参考。离线几何和程序回读无法代替最终的编辑器、VTube Studio 与真人面捕验收。

## 素材范围

本仓库只分享制作方法、通用程序、表格与独立数值练习。请自备有权使用的角色素材及相应软件。仓库不含角色原画、PSD、纹理图集、角色模型、原项目源码、个人直播配置或第三方运行库。
