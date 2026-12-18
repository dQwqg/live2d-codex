# 03　构建环境和工程副本

## 先选路径，避免重装能用的环境

| 任务 | 最少要用什么 |
|---|---|
| 文件盘点、哈希、普通引用和版本差异 | Python 3.12 标准库 |
| PSD 图层树、检查 RGBA 部件 | 可选 psd-tools，准备 PNG 时需要 Pillow |
| 自动排图集 | Node.js、sharp、maxrects-packer |
| 通用编译入口 | 此次验证采用 Windows x64，Python 3.12，NumPy，JPype1，已有 Auto_Vtb 2.4 beta 随附的 Umamo JAR 与对应 JVM |
| 可编辑文档复查 | 上一行加 Pillow。需进一步在用户本机的编辑器打开、保存副本、导出并重新加载 |
| Core 网格核验 | NumPy 和本机可信的 Live2DCubismCore.dll，接缝检查另需 Pillow |
| 离屏检查 | 本机兼容的 live2d-py、glfw、PyOpenGL、NumPy、FFmpeg、可用显卡上下文 |
| 实机检查 | 用户本机的 VTube Studio 独立测试环境与直播尺寸记录 |
| 已有手工工程 | 先使用项目当前编辑器和已有导出方式。无需为了运行一份已有模型安装全套编译环境 |

没有捆绑软件、商业库、JVM、DLL、原工程文件或账号信息。这里写的是这条工具链用到的条件。其他机器上的同名软件若缺相关类或接口，应切换第 05 章的可编辑工程路线，或安装自己可用的对应依赖。只有 MOC3 时，优先解决运行配置问题。

## 不依赖专用客户端的启动方法

找到同时包含 `scripts`、`assets` 和 `references` 的目录。下列命令从这个目录的上一级执行。Windows、macOS 或 Linux 按当前实际解释器选用 `python`、`python3` 或 `py -3`。仅生成任务说明和核对交接记录需要 Python 3.9 以上标准库。没有终端时，从离线手册直接复制。

```text
python live2d-rig-workflow/scripts/portable.py list
python live2d-rig-workflow/scripts/portable.py brief face --profile view
python live2d-rig-workflow/scripts/portable.py brief arms --chapters --out arms-guide.md
python live2d-rig-workflow/scripts/workspace.py doctor --json
```

`list` 返回实际任务和环境代号。短指令可独立粘贴，末尾加用户本轮目标。加 `--chapters` 后附上相关章节，适合可读取 Markdown 的助手。`--out` 仅新建工具目录之外的 TXT 或 Markdown，不覆盖已有文件。`doctor --json` 只说明能定位到的依赖，不能证明导出、渲染或摄像头已可用。

### 在 macOS 或 Linux 终端做基础盘点

从解压后的根目录执行。将 `project/input` 换成本次原件目录。盘点工具以 Python 3.12 为基准，使用其他解释器先核对兼容性。

```sh
S="$PWD/live2d-rig-workflow"
python3 "$S/scripts/workspace.py" doctor --json
python3 "$S/scripts/materials.py" scan "./project/input" "./project/inventory"
```

后文的 PowerShell 示例仅是命令写法。换终端要相应替换路径、变量、换行和引号。脚本按文件内容执行，助手不能访问用户电脑盘符时使用实际上传的文件或工作区路径。普通聊天不需要设置环境变量。没有本地 Python 时可用上表对应的人工检查路径。

**平台边界。** 本包的 `compile_model.py` 使用 Windows 专用的本机作者库和 JVM，不能通过改脚本文件名跨平台。其他系统优先沿用现有可用且获准的 Cubism 作者工程与导出工具，或向制作环境交接真实分层、图集、绑定数据和待验项。没有兼容 Core、图形环境或宿主时，对应的几何、视频和实机测试分别留作未测。

## PowerShell 开工

下面例子约定用户已将工作流解压成一个独立目录。先从工作流目录执行前两行，设置工具根目录，再转入自己的项目工作区。路径由当前会话按实际位置选取。新会话可直接定位传入的 `SKILL.md`，将它的父目录设为 `$S`，无须用户逐项操作。

```powershell
$S = (Get-Location).Path
$W = Join-Path (Split-Path -Parent $S) 'my-character-work'
New-Item -ItemType Directory -Path $W -Force | Out-Null
Set-Location -LiteralPath $W
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
python "$S/scripts/workspace.py" doctor
```

若已经从项目目录启动，`$W` 是当前项目，`$S` 指向解压后含 `SKILL.md` 的实际文件夹。两者分开即可。`doctor` 只查环境和模块能否定位，不下载或启动软件。

**变量的含义**

- `AUTO_VTB` 指向包含 `app` 和 `runtime` 两个子目录的安装根。确认存在 `runtime/bin/server/jvm.dll` 和实际 JAR。不要把变量设成 exe 或直接设成 app 文件夹。
- `CSM_CORE` 指向本机已安装、可信的 Core 动态库。可在用户实际的 VTube Studio 安装位置查找 `VTube Studio_Data/Plugins/x86_64/Live2DCubismCore.dll`。不要把来源不明的压缩包内程序或 DLL 加入搜索路径。
- `JPYPE_PATH` 和 `LIVE2D_PY_PATH` 仅用于已有、可信、版本兼容的 Python 库目录。使用当前虚拟环境能正常导入时省略。
- `FFMPEG` 指向 ffmpeg 可执行文件，已加入 PATH 时省略。相关值只在当前终端会话里设置即可。
- 编译器启动自己的 JVM，使用本项目的导出接口。Python 不用 `-O` 或 `-OO`，避免丢失断言。每次重编译用新的 Python 进程。JVM 使用的内存上限按当前工具设为 4800 MB，系统还要给 Python、纹理、编辑器和其他软件留空间。

```powershell
# 只配置本轮需要的工具。三个变量由当前工程或操作者提供，不设默认盘符。
# $CompilerRoot 是含 app 和 runtime 的目录。其余两项应指向实际文件。
if ($CompilerRoot) {
    $resolved = (Resolve-Path -LiteralPath $CompilerRoot -ErrorAction Stop).Path
    if (!(Test-Path -LiteralPath (Join-Path $resolved 'runtime/bin/server/jvm.dll') -PathType Leaf)) { throw '请确认编译器根目录' }
    $env:AUTO_VTB = $resolved
    Get-ChildItem -LiteralPath (Join-Path $resolved 'app') -Filter '*.jar' | Measure-Object
}
if ($CoreFile) {
    if (!(Test-Path -LiteralPath $CoreFile -PathType Leaf)) { throw '请确认 Core 动态库文件' }
    $env:CSM_CORE = (Resolve-Path -LiteralPath $CoreFile).Path
}
if ($FFmpegFile) {
    if (!(Test-Path -LiteralPath $FFmpegFile -PathType Leaf)) { throw '请确认 FFmpeg 可执行文件' }
    $env:FFMPEG = (Resolve-Path -LiteralPath $FFmpegFile).Path
}
python "$S/scripts/workspace.py" doctor
```

## 缺模块时的独立安装示例

先查现有虚拟环境。确实缺库再在工作区安装所需部分。命令示例不需要修改全局 Python、全局 Node 配置或系统 PATH。虚拟环境路径写入当前进程后，后续 `python` 均使用该环境。

```powershell
python -m venv .venv
$env:PATH = "$(Join-Path $W '.venv/Scripts')$([IO.Path]::PathSeparator)$env:PATH"
python -m pip install numpy Pillow JPype1
python -m pip install psd-tools
npm install --prefix ./pack-tools --no-audit --no-fund sharp@0.35.6 maxrects-packer@3.0.0
$env:NODE_PATH = (Resolve-Path -LiteralPath './pack-tools/node_modules').Path
node -e "for (const p of ['sharp','maxrects-packer']) console.log(require.resolve(p))"
python "$S/scripts/workspace.py" doctor
```

参考测试环境用 Python 3.12 x64、NumPy 2.5.4、JPype1 1.7.1、Pillow 12.3.0、Node 24.21、psd-tools 1.27.0。不同平台的可用包和二进制兼容性需本地判断，记录成功版本即可。离屏一项另见第 13 章。

## 已有工程先做基准

1. 复制整个工程到未使用的工作路径。记录来源、分支、文件指纹和时间。原件含人工调整过的 CMO3 时，把它另存一份。不要让重建脚本覆盖仅存在于编辑器的手工修正。
2. 找清真正在驱动导出的文件。常见路径有手工编辑器文档、由图集与代码生成的绑定、单纯用于运行的文件夹。明确哪一份是修改入口。修改了 PSD 但编译器只读已打包图集，画面不会改变。
3. 在独立副本检查原入口实际读写路径、依赖和参数。全程禁止把工作输出默认为正在使用的直播目录。已有重建链优先沿用，只有图层和待写绑定数据时再使用本工作流的通用装配工具。
4. 保存初次报告及当前静帧。在毫无修改的情况下，若连原版也无法复现，区分依赖版本、打包顺序、纹理、布局、原始物理和运行补偿的差异。不要直接开始改脸。
5. VTS 运行文件可逐个做字节对照。可编辑文档常带生成时间和新标识，哈希变化时进一步比较图层、纹理内容、父级、关键形、物理和实际渲染结果，不能仅凭文件大小判断质量。

## 失败先定位哪一环

找不到 Java 类时确认 JAR 集合和软件构建是否提供 `org.umamo.runtime.model`、`org.umamo.interop.moc3.export` 及 `org.umamo.format.cmo3`。构造器签名不一致，先保存异常和版本，定位适配层。预览库导入成功不等于能制作 MOC。没有编译器时仍能做素材盘点、拆件表、静态核对、网格计划和关键形数据。不要把空文件、改扩展名的 JSON 或录屏打包成已编译模型。


本工作流、脚本和文档禁止商业使用。
