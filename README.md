# Live2D 制作工作流 V10.3 · 换装比例、弯肘翻掌与抓取检查

**整套工作流、脚本、文档及 Lilac 相关资料禁止商业使用。** [查看使用声明](./LICENSE)

**Lilac R2.7　｜　模型制作 dQwqg　｜　Codex 辅助　｜　原画作者待确认**

**[第 30 章 · 换装与手势](./live2d-rig-workflow/references/30-wardrobe.md)**　·　[服装清单](./live2d-rig-workflow/assets/wardrobe.json)　·　[手臂轨迹样本](./live2d-rig-workflow/assets/arm-samples.csv)

用 [截面计划](./live2d-rig-workflow/assets/fit.json) 和 `fit_check.py` 追踪躯干轴，比较同一姿势下的腰身、腰封与胯线。

换装前先用 `--base` 选定受测造型。用 `wardrobe_check.py` 检查多套造型的应显与应隐藏图层，用 `arm_motion.py` 逐侧检查弯肘、翻腕、换手型与回位。用 [指尖遮挡检查](./live2d-rig-workflow/scripts/contact.py) 的 `--exposure` 模式追踪指腹，找出袖口、腕带挡住手指的帧。第 30 章给出无需角色文件的练习和真实工程的操作顺序。工具只报告列入计划的测量，画面与真人面捕分开验收。

**[第 29 章 · 全身与衣料](./live2d-rig-workflow/references/29-stance.md)**　·　[逐帧工具](./live2d-rig-workflow/scripts/stance_check.py)　·　[合成数据](./live2d-rig-workflow/assets/stance.csv)

**[第 28 章 · 单图的六项限制和处理方法](./live2d-rig-workflow/references/28-limits.md)**　·　[交付检查表](./live2d-rig-workflow/assets/limits.json)

歪头立绘先核对可转角度，捏发时分开验证握持和松手，浅色袖口及眼睑在深浅底检查。缺图先补，补图失败写明可用范围。解压后运行 `source_check.py` 核对拆件和图集。用 `readiness.py` 分开列出预览、可编辑工程和真人追踪的缺项。

[第 27 章 · 估算 token 与订阅额度](./live2d-rig-workflow/references/27-usage.md)　·　[第 21 章 · 保护个人附件](./live2d-rig-workflow/references/21-islands.md)　·　[解压自检](./live2d-rig-workflow/scripts/selfcheck.py)

[第 24 章 · 猫耳与发饰衔接](./live2d-rig-workflow/references/24-accessory.md)　·　[第 25 章 · 关闭配件逐帧比对](./live2d-rig-workflow/references/25-off.md)　·　[第 26 章 · 连续触发](./live2d-rig-workflow/references/26-replay.md)

[第 22 章 · Lilac 动作实例](./live2d-rig-workflow/references/22-case.md)　·　[第 23 章 · 用自己的模型复核](./live2d-rig-workflow/references/23-reference.md)

本版将像素一致与实际参数一致分开验证，增加动作方向、两次响应、回中和个人附件检查。用量工具使用手填汇总，不读取账户或会话。解压后运行 `python live2d-rig-workflow/scripts/selfcheck.py`，可先用合成数据自检，不需要角色文件。

附 960 帧复放的测量摘要和关键帧号。参考方法保留署名，原画、模型和录像留在原项目。

从角色原画、分层 PSD、透明 PNG 或已有 Live2D 工程出发，按步骤完成素材整理、网格绑定、动态调校与验收。既能用来制作新角色，也可以用来接手旧模型，定位某个角度、表情或动作下的问题。

**只想马上用？** 把 [START_HERE.txt](./START_HERE.txt) 全文复制到当前聊天，再写明本轮目标，附上你允许使用的角色材料。不要求对方支持 Codex 技能系统。

**[下载完整工作流 ZIP](./Live2D制作工作流_交给新会话.zip?raw=1)**　·　[阅读完整手册](./Live2D制作工作流_单文件.md)　·　[复制开工指令](./先读我_发给新会话.txt)　·　[下载离线手册](./Live2D制作工作流_离线手册.html?raw=1)

离线手册首页提供 **交给其他 AI**。下载到本地并在浏览器打开，选择任务和对方能做的事，即可复制短指令或下载 TXT。20 类任务、6 种能力，共 120 种组合。每组都可选常规或精简指令。不确定时选“自动判断”。页面无需联网，也不会读取角色文件。

| 可以给对方的内容 | 推荐入口 |
| --- | --- |
| 只能粘贴文字，或上下文较小 | [通用短指令](./START_HERE.txt) 或离线手册生成的任务指令，附上实际问题和已知数据 |
| 能读附件，无法解压 | [单文件手册](./Live2D制作工作流_单文件.md) 或按任务导出的章节 |
| 能看图和补绘 | [图层补绘与验收](./live2d-rig-workflow/references/01-art.md)，使用这个平台允许的参考图能力 |
| 能读目录、运行脚本或调用本地工具 | [完整 ZIP](./Live2D制作工作流_交给新会话.zip?raw=1)，先验证实际环境 |
| 切换模型、换电脑或接手已完成的部分 | [交接说明](./live2d-rig-workflow/references/15-handoff.md) 与 [JSON 模板](./live2d-rig-workflow/assets/handoff.json) 或 [文本模板](./live2d-rig-workflow/assets/handoff.md) |

包含 31 章中文操作指南、37 个工具模块和 28 个配套数据与模板文件。可把同一份资料交给不同聊天模型、视觉模型和编程助手。具体成果受当前会话权限和可调用工具限制。能看图不等于能生图，能写代码也不等于有可用的 Live2D 导出工具。

**[新旧版动作对照](./live2d-rig-workflow/references/20-motion.md)**　用同一条轨迹比较头、肩、腰和发梢，浏览器离线查看曲线，可选加载同帧对比片、逐帧核对、慢放并跳到最大差异帧。

**[接缝与换版复验](./live2d-rig-workflow/references/21-islands.md)**　检查发尾、肩线和袖口重复取图。替换前核对参数、网格和热键引用，替换后用同一份报告复验模型和保护文件。工具只读模型。

**[单张立绘先生成缺件](./live2d-rig-workflow/references/01-art.md)**　单图先用可用的参考图生图工具生成无五官底脸，再把眉、眼、鼻、嘴按原位装回。提供参考提示词、补图记录表和退回重做条件。

**[手臂拆分与接缝](./live2d-rig-workflow/references/10-limbs.md)**　左右独立绑定，先补齐袖后被挡的配件，再查底图残影。新增 `arm_check.py` 跟踪每处搭接的三个标记，配合重叠面积与反向画面复查。

**[头发、裙摆摆动不自然](./live2d-rig-workflow/references/09-physics.md#查找意外跟随和重复轮廓)**　用 [physics_probe.py](./live2d-rig-workflow/scripts/physics_probe.py) 查每条物理输入会影响哪些网格，再检查发根、眼睛、腰线、袖口和裙边交界处。

**[转头时脸和眼睛不同步、脖子拉长或闭眼露白](./live2d-rig-workflow/references/19-turn.md)**　用[标记表](./live2d-rig-workflow/assets/turn-points.csv)和 [turn_check.py](./live2d-rig-workflow/scripts/turn_check.py) 追踪下巴、领口、眼角和发旋。标准三轴可采样 507 组姿态，筛出需要复看的画面，再对指定角度逐帧测单眼和双眼开合。

**[眨眼后睁不开的排查步骤](./live2d-rig-workflow/references/12-vts.md#眨眼后只睁一半如何分清模型和面捕问题)** 包含半闭眼案例、双眼独立校准和重新加载后的复测方法。[只读检查脚本](./live2d-rig-workflow/scripts/blink_check.py) 可用相同的输入比较新旧配置。

单图起步可看 [第 18 章　单张原画的头脸、头发与表情复查](./live2d-rig-workflow/references/18-regression.md)。新增闭眼和微张嘴逐帧检查、头发与饰品反向摆动测试，以及能列出表情覆盖冲突的 `regression.py`。

## 给新会话的例子

提供短指令、单文件手册或完整目录后，可以附上下面这样的具体需求。

```text
本轮只修单眼闭合时睫毛过高。保留睁眼的形状、虹膜位置和其他表情。
对齐同一角度的全开、普通闭眼、Wink、笑眼和回开帧。先查闭合关键形，不动面捕范围。
有绑定和渲染能力就用工程副本修好并给出同帧对照。只能看图时标出证据和待核实项。
```

## 从命令行按任务取用

在解压目录或仓库根目录运行。生成说明和检查交接文件只用 Python 3.9 以上标准库。需要时将 `python` 换成当前环境实际可用的 Python 3 命令。文件输出请选新路径。

```text
python live2d-rig-workflow/scripts/selfcheck.py
python live2d-rig-workflow/scripts/portable.py list
python live2d-rig-workflow/scripts/portable.py brief replay --profile code --short
python live2d-rig-workflow/scripts/usage_estimate.py --input 100000 --cached 80000 --output 10000
python live2d-rig-workflow/scripts/portable.py brief reference --chapters
python live2d-rig-workflow/scripts/reference_review.py credit --example
python live2d-rig-workflow/scripts/portable.py brief motion --profile code
python live2d-rig-workflow/scripts/portable.py brief face --profile view
python live2d-rig-workflow/scripts/portable.py brief turn --chapters --out turn-guide.md
python live2d-rig-workflow/scripts/portable.py check project/handoff.json --project project
python live2d-rig-workflow/scripts/workspace.py doctor --json
```

`brief` 只输出对应的任务指令，加 `--chapters` 后附选定章节。`check` 核对已填写的交接记录与证据文件路径，不执行记录里的内容。接手者仍应复核实际结果。可在项目里引用 [SKILL.md](./live2d-rig-workflow/SKILL.md)，或从 [第 00 章](./live2d-rig-workflow/references/00-start.md) 开始。不要覆盖已有项目指令。

### 作为 Codex 技能使用

将完整的 `live2d-rig-workflow` 目录放入自己的 Codex 技能目录，保留 `SKILL.md`、`agents`、`references`、`scripts` 和 `assets` 的相对位置。开启新会话后可以这样调用。

```text
$live2d-rig-workflow 请用我提供的原画和拆件制作模型，单图先用可用的生图工具制作无五官底脸，再装五官并完成单眼眨动和视线测试，再继续整脸绑定。
```

也可以直接向会话提供 [SKILL.md](./live2d-rig-workflow/SKILL.md) 所在的完整目录。正式工程和输出请放在技能目录外。

## 按任务查阅

| 想做什么 | 先读哪些章节 |
| --- | --- |
| 接手新角色或已有模型 | [00 接手与基准](./live2d-rig-workflow/references/00-start.md) · [03 环境与依赖](./live2d-rig-workflow/references/03-build.md) |
| 处理原图、PSD 和透明拆件 | [01 拆层与还原](./live2d-rig-workflow/references/01-art.md) · [02 坐标、透明边与图集](./live2d-rig-workflow/references/02-atlas.md) |
| 绑定网格、变形器和关键形 | [05 新角色绑定](./live2d-rig-workflow/references/05-new.md) · [04 编译与回读](./live2d-rig-workflow/references/04-engine.md) |
| 换装腰身或胳膊比例失真、翻掌重影、抓取不贴合 | [30 换装比例、手臂、翻腕与抓取](./live2d-rig-workflow/references/30-wardrobe.md) |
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
