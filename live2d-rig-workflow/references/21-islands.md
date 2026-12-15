# 21　定位接缝重影，换版后复验

## 头发旁边跟着走的一小段肩线

静止时两份相同轮廓可能恰好重合。固定镜头，依次单动头、肩与发尾，暂停在方向反转前后。分别隐藏发片和衣料，检查每个图层完整矩形里的小块。先查重复取图，再看根部绑定、遮罩、绘制顺序、图集边距和物理。缺失的皮肤、衣料或投影优先用获准的参考图生图工具单独补齐，回看原图再装回。不要用模糊或拉伸补缝。

```powershell
python "$S/scripts/island_check.py" "$A" "./layout.json" --core --compare "$B" --out "./pieces.json"
```

使用第 02 章排图时的原始完整 layout，包含 list、pages、各层 id、画布 box、像素 px 和原矩形 uv。需要 NumPy 和 Pillow。无 Core 时同时去掉 `--core --compare "$B"`，只查 RGBA。两版比较要求相同图集。改过排版要按各自布局分开跑。

- 每层在 alpha 大于 2 的像素中找八连通区域，记录最大区域之外面积至少 3 的小块。可用 `--alpha`、`--min-pixels` 调整。box 在原画坐标里，右下不包含。overlap 表示映回原画后在另一层也有颜色的数量，similarRGB 表示这部分里各 RGB 通道相差不超过 3 的数量。differentGroup 只代表素材分组不同。
- uvCenters 与 candidateCenters 表示该块像素中心在两版网格 UV 三角形范围内的数量。bothCenters 与 candidateBothCenters 要求另一层也覆盖。先看跨组重合且实际被两层取用的部分。notInLayout 中的网格未参与检查。
- 小块可能是睫毛、发饰或高光。确认是误带的肩线后，保留衣料主体，单独限制错误发片的采样范围。同步核对画布框和 UV，保留原锚点与纹理密度。不能只缩 UV 让剩余图像铺满旧网格。
- 计数不模拟边缘滤波、遮罩、透明混合、绘制顺序或物理。查看正常大小和放大画面，检查斜转、反向和回中。碎片与主体相连时需人工检查边缘。第 10 章另测袖、肩和腕的动态重叠。

## 换版前后各做一次只读检查

先用第 12 章确定当前正式目录、候选以及用户最后保留的版本。完整备份放在扫描目录外，核对文件清单。下面的命令不安装也不启动软件。报告写入工作区新路径。

```powershell
python "$S/scripts/audit.py" "$CurrentModel" --compare "$CandidateModel" --core --out "./before.json"
```

核对入口、变更和新增引用、缺失面捕输出及热键引用。coreDifference 按 ID 核对范围、默认值、图层顺序、中性几何、遮罩、UV 和可用的中性绘制顺序。道具仍需在目标姿态看附着点。缺 Core 时可去掉该选项，明确未核验项。配合 --graph 时只核对候选的图谱。

只有用户要求更新且差异已核实才按第 12 章实施。保留现用 vtube 配置、固定道具、图标和个人附件。不要把候选的默认配置盖回去。若只改了 MOC 且其余引用配套，只换通过核对的文件。启动宿主写回设置之前复验。

```powershell
python "$S/scripts/audit.py" "$CurrentModel" --compare "$CandidateModel" --core --verify "./before.json" --out "./after.json"
```

verification 分别核对同一目标、同一候选资源、正式运行引用与候选一致、保护文件未变。不一致会返回失败，先排查路径、配对资源和程序写回，不要强盖。保护指纹包含目录下的 vtube 配置、当前入口配置的图标及固定道具文件。其他私人附件需另核完整清单。通过仅证明相应文件一致，软件重载、真人面捕、热键和道具分别记录。差异报告和备份只在本地保存。
