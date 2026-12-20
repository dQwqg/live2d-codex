# 20　同一段动作如何比较头、肩和身体

先锁定用户最后确认的版本、对应演示和实际入口。用户撤回缩小幅度的决定时，继续用撤回前的确认版。记录两侧 MOC、纹理、物理、帧率、镜头和输入来源。只换一项，分别观察日常幅度、反向和极限。

## 没有运行工具时

取同倍率同镜头的起点、左右峰值、过中线、反向和回中。记录鼻尖、领口、眼眶中心、双肩、腰和脚底。鼻尖横移减领口横移才是相对运动，头身整体平移会让前者虚高。眼眶连线和肩线各减自己的中性角，再看两者之差。固定眼球，闭眼时用脸底的眼眶点。只有不同镜头的两张图时先标定尺度，不能凭截图断定弹性或延迟。

## 可执行的十秒练习

用第 03 章的 Python、NumPy 与可信本机 Core。把 `$S` 指向技能目录，`$A`、`$B` 指向两个模型目录。复制 `assets/motion-points.csv` 到项目，按第 19 章填中性画布坐标与真实图层 ID。可用已有转头标记表。空行保留标记名，其他三格全空。检查示例六轴 ID、默认零位和范围后再用，物理输出不能直接写入驱动。

```powershell
python "$S/scripts/tracks.py" "$A" "$S/assets/motion-keyframes.csv" "./track" --fps 60
python "$S/scripts/motion_compare.py" "$A" "$B" "./points.csv" "./track/preview.csv" "./review" --fps 60 --segments "$S/assets/segments.csv"
```

示例分段需填 nose、collar、orbit_a、orbit_b、shoulder_l、shoulder_r、waist。眼眶和肩点分别按画面从左到右配对。建议加 crown、chin、neck_top 与 neck_root、neck_a 与 neck_b、hem 和双脚。两版网格不同可用 `--after-points` 另填同名标记。只查手臂时可只填腕点，省略分段表。相同画布仍需核实角色等大。

## 区分回放与重新求解

单表会把每一行同时送入两版 Core。未写列回默认值，共有参数默认不同则要求显式补齐。已有含物理结果的实际表可以直接回放，结论只覆盖这组固定输出。如果物理或映射也改了，参照第 13 章在两版分别用相同驱动、初值、预热和步长求解，保留两份完整实测表。

```powershell
python "$S/scripts/motion_compare.py" "$A" "$B" "./points.csv" "./a/actual.csv" "./paired" --fps 60 --after-track "./b/actual.csv" --drivers "./track/preview.csv"
```

驱动表只含明确相同的输入列，工具逐帧核对两边。CSV 列用参数 ID，允许从 0 连续的 frame 列。每行等间隔，不接受 seconds 关键点、未知列、非有限数或越界值。分段表为 `clip,first,last,primary`，帧号从 0 起含首尾，完整覆盖且每段至少两帧。primary 用指标名，可整列省略。内置示例对应 600 帧，换时长或帧率要重写分段。

## 看图找问题

打开输出目录的 report.html。选片段和指标，拖动到峰值、过零及最大差异帧。加 `--video "./pair.mp4"` 可带入同帧本地对比片。需要可信的 ffprobe，可设 FFPROBE 绝对路径。检查帧数、逐帧时间戳和时长后原样复制为 comparison.mp4。视频应等帧率、从零开始、无片头无变速。时间匹配仍需人工核实画面和版本。视频、数据和报告仅留项目，禁止放入公开方法包。

- `faceX/Y` 是鼻尖相对领口的位移，可用 `--reference` 换稳定躯干点。对照 `waistX`、`hemX` 和双脚，避免靠移动整个人扩大头部行程。
- `eyeRoll`、`bodyRoll`、`headVsBody` 分别看眼眶、肩线与相对倾角。`crownVsEyes` 对比双眼中点至发顶的方向与眼眶倾角。偏差大时先关物理，检查是否漏绑发根、肩头反向抵消或误用剪切。
- 画布向右、向下为正。中心相对坐标为 u、v 时，顺时针旋转 θ 的增量为 `dx=(cosθ−1)u−sinθ·v` 和 `dy=sinθ·u+(cosθ−1)v`。单独检查头轴、身轴，再按真实面捕同向和反向组合。保留中性脸，颈根随肩。检查中段后再定端点。
- `gapY` 是下巴到领口的纵向间距变化，`neckLength` 和 `neckWidth` 量颈部自身。俯仰引起的遮挡变化应与网格伸长分别判断。

frames.csv 保存逐帧相对中性变化，spans.csv 记录每段最大值减最小值、倍率和最大差异帧，summary.json 记录中性坐标、输入指纹和测量边界。默认基准不超过 0.5 像素或 0.1 度时不算倍率，可调 `--floor-px` 和 `--floor-deg`。负相关只提示复看。网格透明、遮挡或透视变化时必须看实际画面。


## 参考模型与署名

Lilac R2.7　｜　模型制作 dQwqg　｜　Codex 辅助　｜　原画作者待确认。整套工作流、脚本、文档及 Lilac 相关资料禁止商业使用。 参阅第 22、23 章。用当前角色的标记和同帧报告执行 reference_review.py。判断反向前回看连续区间，区分颈部自身和可见间距。只交接获准的汇总。

全身重心、袖口和裙边相对行程、衣料分区、脚底与共边检查见第 29 章。scripts/stance_check.py 使用标准库读取 assets/stance.csv 格式的数据。

动作节奏变过时保留两份对照。先以同一输入核对几何，再播放各自的实际片段。腕点随肩平移和手型交接的区别见第 30 章。
