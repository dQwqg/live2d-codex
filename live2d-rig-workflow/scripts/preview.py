# 本工作流、脚本和文档禁止商业使用。 详见 NOTICE.txt。
"""只读取用户指定的模型与轨迹。隐藏窗口离屏渲染，不读取摄像头或更改直播配置。"""

import argparse
import csv
import itertools
import math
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
    point = target / "test.model3.json"
    save(point, dict(Version=3, FileReferences=selected))
    return point, reserved, drivers


def poses(m, opt, keys, forbidden):
    if opt.csv:
        with Path(opt.csv).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            columns = [k for k in (reader.fieldnames or []) if k.startswith("Param")]
            need(columns and len(columns) == len(set(columns)), "找不到唯一的 Param 列名")
            bad = set(columns) - set(keys)
            need(not bad, "未声明参数 " + str(sorted(bad)))
            need(not (set(columns) & forbidden), "轨迹不可同时写入物理输出")
            values = []
            for line, row in enumerate(reader, 2):
                need(
                    None not in row and all(row.get(k) for k in columns),
                    f"第 {line} 行请检查 CSV 字段数量及空值",
                )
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


def run(opt):
    libs()
    import glfw
    import live2d
    from OpenGL import GL

    need(all(64 <= x <= 4096 and x % 2 == 0 for x in opt.size), "画面宽高应为 64 至 4096 之间的偶数")
    need(0 < opt.zoom <= 30 and 1 <= opt.fps <= 240 and 0 <= opt.warmup <= 6000, "请检查 zoom、fps、warmup")
    need(not opt.video or opt.csv, "动态导出需要按时间排列的输入 CSV，静态边界不能直接当视频")
    need(not opt.axis or not opt.csv, "单轴与 CSV 分开测试")
    need(not opt.native or opt.csv, "静帧模式不启用物理。需要动态求解时使用逐帧 CSV")
    ff = Path(os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "")
    need(ff.is_file(), "请在 FFMPEG 里指定可信的 ffmpeg 程序")
    out = folder(opt.out)
    model_file, physics, drivers = prepare(opt, out)
    w, h = opt.size
    need(glfw.init(), "GLFW 初始化失败")
    glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
    glfw.window_hint(glfw.RESIZABLE, glfw.FALSE)
    glfw.window_hint(glfw.DOUBLEBUFFER, glfw.FALSE)
    window = glfw.create_window(w, h, "Cubism offline inspection", None, None)
    need(window, "请使用支持 OpenGL 的桌面环境")
    glfw.make_context_current(window)
    W, H = glfw.get_framebuffer_size(window)
    need(W > 0 and H > 0 and W % 2 == 0 and H % 2 == 0, "帧缓冲尺寸不支持当前导出")
    live2d.enableLog(False)
    live2d.init()
    live2d.glInit()
    m = live2d.Model()
    video = None
    status = 0
    try:
        m.LoadModelJson(str(model_file))
        m.Resize(W, H)
        m.SetAutoBlink(False)
        m.SetAutoBreath(False)
        m.StopAllMotions()
        m.SetScale(opt.zoom)
        m.SetOffset(*opt.offset)
        names = list(m.GetParamIds())
        need((physics | drivers) <= set(names), "原生物理来源或目标与模型不匹配")
        defaults = {n: m.GetParamDefaultById(n) for n in names}
        track = poses(m, opt, names, physics)

        def apply(frame):
            for name, default in defaults.items():
                m.SetSaveParamById(name, frame.get(name, default))
            m.Update(1.0 / opt.fps if opt.csv else 0.0)

        if opt.csv:
            for k in range(opt.warmup):
                apply(track[0])
        common = [
            str(ff),
            "-hide_banner",
            "-v",
            "error",
            "-nostdin",
            "-n",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgba",
            "-s",
            f"{W}x{H}",
            "-framerate",
            str(opt.fps),
            "-i",
            "pipe:0",
        ]
        no_ui = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        if opt.video:
            cmd = common + [
                "-vf",
                "vflip,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-threads",
                "6",
                "-crf",
                "16",
                "-colorspace",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-movflags",
                "+faststart",
                str(out / "review.mp4"),
            ]
            video = subprocess.Popen(cmd, stdin=subprocess.PIPE, **no_ui)
        index = []
        with (out / "actual.csv").open("x", encoding="utf-8-sig", newline="") as f:
            wr = csv.writer(f)
            wr.writerow(["frame", *names])
            for i, row in enumerate(track):
                apply(row)
                measured = [m.GetParamValueById(n) for n in names]
                need(all(math.isfinite(v) for v in measured), "运行参数出现非有限值")
                wr.writerow([i, *measured])
                capture = not opt.csv or i in {0, len(track) - 1} or i % opt.fps == 0
                if not (capture or video):
                    continue
                GL.glViewport(0, 0, W, H)
                GL.glClearColor(0.91, 0.91, 0.92, 1.0)
                GL.glClear(GL.GL_COLOR_BUFFER_BIT)
                m.Draw()
                pixels = GL.glReadPixels(0, 0, W, H, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
                need(len(pixels) == 4 * W * H, "帧缓冲读取大小不符")
                if capture:
                    name = f"frame-{i:05d}.png"
                    subprocess.run(
                        common + ["-vf", "vflip", "-frames:v", "1", str(out / name)],
                        input=pixels,
                        check=True,
                        **no_ui,
                    )
                    index.append(dict(frame=i, file=name, requested=row))
                if video:
                    video.stdin.write(pixels)
        meta = dict(
            resolution=[W, H],
            frames=len(track),
            source=sha(model_file.parent / "test.moc3"),
            nativePhysics=bool(physics),
            fps=opt.fps if opt.csv else None,
            samples=index,
            isVTSRecording=False,
        )
    finally:
        if video:
            video.stdin.close()
            status = video.wait()
        m = None  # 在 OpenGL 上下文关闭前释放模型。
        live2d.glRelease()
        live2d.dispose()
        glfw.destroy_window(window)
        glfw.terminate()
    need(status == 0, "视频编码未成功")
    save(out / "report.json", meta)
    print(len(track), "次 SDK 更新", len(index), "个取样，离线结果写入", out)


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
    p.add_argument("--video", action="store_true")
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--warmup", type=int, default=120)
    run(p.parse_args())
