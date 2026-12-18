# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""只读取用户指定的模型与轨迹。隐藏窗口离屏渲染，不读取摄像头或更改直播配置。"""

import argparse
import csv
import itertools
import math
from evidence import fingerprint
import time
from contextlib import ExitStack, contextmanager

import preview_events
import os
import shutil
import subprocess
from pathlib import Path

from audit import audit, get_model, validate_physics
from materials import need
from workspace import confined, folder, libs, load, save, sha


def prepare(opt, out):
    p = get_model(opt.model)
    audit(p)
    refs = load(p)["FileReferences"]
    target = out / "local-test"
    target.mkdir()
    selected = {"Moc": "test.moc3", "Textures": []}
    shutil.copyfile(confined(p.parent, refs["Moc"]), target / "test.moc3")
    for i, s in enumerate(refs["Textures"]):
        rel = f"page{i}.png"
        shutil.copyfile(confined(p.parent, s), target / rel)
        selected["Textures"].append(rel)
    reserved = set()
    drivers = set()
    if opt.native:
        physics = load(opt.native)
        validate_physics(physics)
        drivers = {q["Source"]["Id"] for g in physics["PhysicsSettings"] for q in g["Input"]}
        reserved = {q["Destination"]["Id"] for g in physics["PhysicsSettings"] for q in g["Output"]}
        selected["Physics"] = "native.physics3.json"
        save(target / selected["Physics"], physics)
    events = []
    if opt.events:
        n = opt.frames
        if opt.csv:
            with Path(opt.csv).open(encoding="utf-8-sig", newline="") as f:
                n = sum(1 for _ in csv.DictReader(f, strict=True))
        events = preview_events.schedule(p, opt.events, n, opt.fps)
        preview_events.stage(p, target, selected, events)
    point = target / "test.model3.json"
    save(point, dict(Version=3, FileReferences=selected))
    return point, reserved, drivers, events


def poses(m, opt, keys, forbidden):
    if opt.frames:
        return [{} for _ in range(opt.frames)]
    if opt.csv:
        with Path(opt.csv).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, strict=True)
            fields = reader.fieldnames or []
            need(len(fields) == len(set(fields)) and all(fields), '表头为空或重复')
            columns = [k for k in fields if k in keys or k not in ("frame", "time", "seconds")]
            need(columns and len(columns) == len(set(columns)), "至少需要一个有效模型参数列")
            bad = set(columns) - set(keys)
            need(not bad, "未声明参数 " + str(sorted(bad)))
            need(not (set(columns) & forbidden), "轨迹不可同时写入物理输出")
            values = []
            for line, row in enumerate(reader, 2):
                need(
                    None not in row and None not in row.values() and all(row.get(k) for k in columns),
                    f"第 {line} 行请检查 CSV 字段数量及空值",
                )
                if "frame" in fields:
                    need(row["frame"] == str(line - 2), "帧号须从 0 连续递增")
                step = {}
                for k in columns:
                    v = float(row[k])
                    lo = m.GetParamMinById(k)
                    hi = m.GetParamMaxById(k)
                    need(
                        math.isfinite(v) and lo - 1e-6 <= v <= hi + 1e-6, f"第 {line} 行 {k} 越界或不是数字"
                    )
                    step[k] = v
                values.append(step)
            need(values, "轨迹没有帧")
            return values
    result = [{}]
    valid = [k for k in keys if k not in forbidden]
    if opt.axis:
        need(set(opt.axis) <= set(valid), "轴不存在或属于物理输出")
        focus = opt.axis
    else:
        standard = [
            "ParamAngleX",
            "ParamAngleY",
            "ParamAngleZ",
            "ParamEyeLOpen",
            "ParamEyeROpen",
            "ParamMouthOpenY",
        ]
        focus = [k for k in standard if k in valid] or valid[:4]
    for k in focus:
        lo = m.GetParamMinById(k)
        hi = m.GetParamMaxById(k)
        result.extend(
            [{k: x} for x in [lo, 0.5 * (lo + hi), hi] if abs(x - m.GetParamDefaultById(k)) > 1.0e-6]
        )
    X = "ParamAngleX"
    Y = "ParamAngleY"
    if X in focus and Y in focus:
        for x, y in itertools.product(
            [m.GetParamMinById(X), m.GetParamMaxById(X)], [m.GetParamMinById(Y), m.GetParamMaxById(Y)]
        ):
            result.append({X: x, Y: y})
    return result



@contextmanager
def encoder(command, **options):
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, **options)
    try:
        yield proc.stdin
    finally:
        try:
            proc.stdin.close()
        finally:
            if proc.wait() != 0:
                raise RuntimeError("FFmpeg 输出失败，不能使用不完整帧序列")


def frame_model(m, opt, moc):
    if not opt.view:
        m.SetScale(opt.zoom)
        m.SetOffset(*opt.offset)
        return
    import numpy as np
    from core_probe import Model
    core = Model(moc)
    span, x, y = opt.view
    need(all(math.isfinite(v) for v in opt.view) and span > 0 and core.ppu > 0, "局部取景范围无效")
    need(opt.zoom == 1 and not any(opt.offset), "--view 已指定画布取景，请去掉 zoom 与 offset")
    origin = np.asarray(core.origin, dtype=float)
    position = (np.array([x, y]) - origin) * [1., -1.] / core.ppu
    # 求两次单位平移对应的屏幕位移，兼容不同宽高比。适用于正交二维投影。
    def mat(a, b):
        m.SetOffset(a, b)
        data = np.asarray(m.GetMvp(), dtype=float).reshape(4, 4).T
        need(np.isfinite(data).all() and np.allclose(data[3], [0,0,0,1]), "需要正交视图，请改用 --offset")
        return data
    base = mat(0, 0)
    zoom = 2 * core.ppu / span / base[0, 0]
    need(0 < zoom <= 30, "局部放大超出范围，检查画布单位")
    m.SetScale(float(zoom))
    zero = mat(0, 0)
    projected = zero[:2, :2] @ position + zero[:2, 3]
    shift = np.column_stack([(mat(i, j)-zero)[:2, 3] for i,j in [(1,0),(0,1)]])
    need(abs(np.linalg.det(shift)) > 1.e-12, "运行库不支持该平移测量")
    delta = np.linalg.solve(shift, -projected)
    final = mat(*map(float, delta))
    need(max(abs(final[:2,:2] @ position + final[:2,3])) < 1.e-4
         and abs(final[0,0]*span/core.ppu - 2) < 1.e-4, "相机未达到设定位置")


def render(opt, out, ff, gl, live2d, model_file, physics, drivers, events, size):
    w, h = size
    m = live2d.Model()
    try:
        m.LoadModelJson(str(model_file))
        m.Resize(w, h)
        m.SetAutoBlink(False)
        m.SetAutoBreath(False)
        m.StopAllMotions()
        frame_model(m, opt, model_file.parent / "test.moc3")
        names = list(m.GetParamIds())
        need((physics | drivers) <= set(names), "原生物理来源或目标与模型不匹配")
        defaults = {k: m.GetParamDefaultById(k) for k in names}
        track = poses(m, opt, names, physics)
        queue = {}
        for e in events:
            need(e["frame"] < len(track), "事件超出实际输入范围")
            unknown = set(e.get("parameters", [])) - set(names)
            need(not unknown, "事件参数不属于当前模型 " + str(sorted(unknown)))
            queue.setdefault(e["frame"], []).append(e)
            conflicts = set(e.get("parameters", [])) & physics
            need(not conflicts, "动作或表情与物理同时写入 " + str(sorted(conflicts)))
        if any(e["action"] == "motion" for e in events):
            need(m.GetMotionCount("Review") == sum(e["action"] == "motion" for e in events),
                 "离屏工具未完整加载动作，请核对当前运行库")
        def apply(frame):
            for name, default in defaults.items():
                m.SetSaveParamById(name, frame.get(name, default))
            m.Update(1.0 / opt.fps if opt.dynamic else 0.0)
        if opt.dynamic:
            for _ in range(opt.warmup):
                apply(track[0])
        common = [str(ff), "-hide_banner", "-v", "error", "-nostdin", "-n",
                  "-filter_threads", "1", "-threads", "1", "-f", "rawvideo", "-pixel_format", "rgba",
                  "-s", f"{w}x{h}", "-framerate", str(opt.fps), "-i", "pipe:0"]
        hidden = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        index = []
        frames = out / "frame-%05d.png"
        actual = out / "actual.csv"
        with ExitStack() as pool:
            movie = photos = None
            if opt.video:
                cmd = common + ["-vf", "vflip,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                                "-an", "-c:v", "libx264", "-preset", "veryfast", "-threads",
                                "1" if opt.quiet else "6", "-crf", "16", "-colorspace", "bt709",
                                "-color_trc", "bt709", "-color_primaries", "bt709", "-movflags", "+faststart",
                                str(out / "review.mp4")]
                movie = pool.enter_context(encoder(cmd, **hidden))
            if opt.all_frames:
                cmd = common + ["-vf", "vflip", "-threads", "1", "-compression_level", "2",
                                "-start_number", "0", str(frames)]
                photos = pool.enter_context(encoder(cmd, **hidden))
            f = pool.enter_context(actual.open("x", encoding="utf-8-sig", newline=""))
            wr = csv.writer(f)
            wr.writerow(["frame", *names])
            for i, row in enumerate(track):
                for e in queue.get(i, []):
                    preview_events.trigger(m, e)
                apply(row)
                measured = [m.GetParamValueById(n) for n in names]
                need(all(math.isfinite(v) for v in measured), "运行参数出现非有限值")
                wr.writerow([i, *measured])
                capture = opt.all_frames or not opt.dynamic or i in {0, len(track)-1} or i % opt.fps == 0
                if not (capture or movie):
                    continue
                gl.glViewport(0, 0, w, h)
                gl.glClearColor(*opt.background, 1.0)
                gl.glClear(gl.GL_COLOR_BUFFER_BIT)
                m.Draw()
                pixels = gl.glReadPixels(0, 0, w, h, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
                need(len(pixels) == 4*w*h, "帧缓冲读取大小不符")
                if capture:
                    name = f"frame-{i:05d}.png"
                    if photos:
                        photos.write(pixels)
                    else:
                        subprocess.run(common + ["-vf", "vflip", "-threads", "1", "-frames:v", "1", str(out/name)],
                                       input=pixels, check=True, **hidden)
                    index.append(dict(frame=i, file=name, requested=row))
                if movie:
                    movie.write(pixels)
                if opt.quiet:
                    time.sleep(.055)
        for row in index:
            row["sha256"] = sha(out / row["file"])
        ref = load(model_file)["FileReferences"]
        root = model_file.parent
        driver = lambda name: (gl.glGetString(name) or b"").decode("utf8", errors="replace")
        variable_inputs = sorted(k for k in track[0] if any(r.get(k) != track[0][k] for r in track))
        return dict(schema=2, resolution=[w,h], frames=len(track), variableInputs=variable_inputs,
                    source=sha(root / ref["Moc"]), textures=[sha(root / n) for n in ref["Textures"]],
                    nativePhysics=bool(opt.native), physicsSHA=sha(root / ref["Physics"]) if opt.native else None,
                    fps=opt.fps if opt.dynamic else None, warmup=opt.warmup if opt.dynamic else 0,
                    zoom=opt.zoom, offset=opt.offset, view=opt.view, background=opt.background,
                    renderer=[str(getattr(live2d, "__version__", "")), driver(gl.GL_RENDERER), driver(gl.GL_VERSION)],
                    inputSHA=fingerprint(track), actualSHA=sha(actual), events=events,
                    eventSHA=fingerprint(events), poseSHA=fingerprint(index), parameterIDs=names,
                    samples=index, allFrames=len(index)==len(track), isVTSRecording=False)
    finally:
        m = None


def run(opt):
    libs()
    import glfw
    import live2d
    from OpenGL import GL
    need(all(64 <= x <= 4096 and x % 2 == 0 for x in opt.size), "画面宽高应为 64 至 4096 之间的偶数")
    need(0 < opt.zoom <= 30 and 1 <= opt.fps <= 240 and 0 <= opt.warmup <= 6000, "请检查 zoom、fps、warmup")
    need(all(math.isfinite(x) for x in opt.offset) and all(0 <= x <= 1 for x in opt.background), "镜头或背景无效")
    opt.dynamic = bool(opt.csv or opt.frames)
    need(opt.frames is None or opt.frames > 0, "--frames 必须为正整数")
    need(sum(bool(x) for x in (opt.frames, opt.axis, opt.csv)) <= 1, "单轴、固定帧数和 CSV 只能选一种")
    need(not (opt.video or opt.native or opt.events) or opt.dynamic, "动态导出、物理与事件需要 --csv 或 --frames")
    ff = Path(os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "")
    need(ff.is_file(), "请在 FFMPEG 里指定可信的 ffmpeg 程序")
    entry = get_model(opt.model)
    need(not Path(opt.out).resolve().is_relative_to(entry.parent), "请把预览写在模型目录之外")
    out = folder(opt.out)
    files = prepare(opt, out)
    need(glfw.init(), "GLFW 初始化失败")
    window = None
    try:
        for key in (glfw.VISIBLE, glfw.FOCUSED, glfw.FOCUS_ON_SHOW, glfw.RESIZABLE, glfw.DOUBLEBUFFER):
            glfw.window_hint(key, glfw.FALSE)
        window = glfw.create_window(*opt.size, "Cubism offline inspection", None, None)
        need(window, "请使用支持 OpenGL 的桌面环境")
        need(not any(glfw.get_window_attrib(window, k) for k in (glfw.VISIBLE, glfw.FOCUSED)), "窗口并未隐藏，停止预览")
        glfw.make_context_current(window)
        size = glfw.get_framebuffer_size(window)
        need(all(x > 0 and x % 2 == 0 for x in size), "帧缓冲尺寸不支持当前导出")
        live2d.enableLog(False)
        live2d.init()
        try:
            live2d.glInit()
            try:
                meta = render(opt, out, ff, GL, live2d, *files, size)
            finally:
                live2d.glRelease()
        finally:
            live2d.dispose()
    finally:
        if window:
            glfw.destroy_window(window)
        glfw.terminate()
    save(out / "report.json", meta)
    print(meta["frames"], "次 SDK 更新", len(meta["samples"]), "个取样，离线结果写入", out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("out")
    p.add_argument("--axis", nargs="+")
    p.add_argument("--size", nargs=2, type=int, default=[768, 768])
    p.add_argument("--zoom", type=float, default=1.0)
    p.add_argument("--offset", nargs=2, type=float, default=[0.0, 0.0])
    p.add_argument("--csv")
    p.add_argument("--native")
    p.add_argument("--frames", type=int, help="用模型默认值作逐帧输入，适合单独测表情与动作")
    p.add_argument("--video", action="store_true")
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--warmup", type=int, default=120)
    p.add_argument("--all-frames", action="store_true", help="为每一个输入帧保存无损 RGBA PNG")
    p.add_argument("--events", help="第 26 章的动作与表情事件表，配合 --csv 或 --frames")
    p.add_argument("--view", nargs=3, type=float, metavar=("SPAN","X","Y"), help="按 Core 画布像素指定取景宽度与中心，左上为原点")
    p.add_argument("--background", nargs=3, type=float, default=[.91,.91,.92], metavar=("R","G","B"))
    p.add_argument("--quiet", action="store_true", help="单线程编码，每个绘制帧后短暂让出资源，时间轴不变")
    run(p.parse_args())
