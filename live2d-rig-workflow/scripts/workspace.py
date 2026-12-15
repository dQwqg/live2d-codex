"""仅使用当前外部工程和配置的工具。Python 3.12。"""

import argparse
import hashlib
import json
import os
import platform
import shutil
import struct
import sys
from importlib.util import find_spec
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def read(file):
    return Path(file).read_text("utf-8-sig")


def load(file):
    return json.loads(read(file))


def sha(path):
    with Path(path).open("rb") as r:
        return hashlib.file_digest(r, "sha256").hexdigest()


def unsafe(p):
    p = Path(p)
    return p.is_symlink() or getattr(p, "is_junction", lambda: False)()


def safe_rel(token):
    q = PurePosixPath(token)
    if (
        not token
        or any(u.endswith((" ", ".")) for u in q.parts)
        or q.is_absolute()
        or ".." in q.parts
        or ":" in token
        or "\\" in token
        or not q.parts
    ):
        raise ValueError("必须是位于工程内的相对路径 " + repr(token))
    return q


def confined(base, key):
    base = Path(base).resolve()
    q = base / safe_rel(key)
    if not q.is_file() or not q.resolve().is_relative_to(base) or unsafe(q):
        raise ValueError("引用缺失或在目录外 " + key)
    return q


def fresh(s):
    raw = Path(s).expanduser().absolute()
    final = raw.resolve()
    if not s or raw.exists() or unsafe(raw):
        raise FileExistsError("请选择不存在的新路径 " + str(raw))
    if final.is_relative_to(ROOT) or any(
        x.casefold() == "live2dmodels" for x in (*raw.parts, *final.parts)
    ):
        raise ValueError("结果应保存到独立工作目录，避开技能和应用目录")
    return final


def save(path, data):
    path = fresh(path)
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)


def folder(s):
    q = fresh(s)
    q.mkdir(parents=True, exist_ok=False)
    return q


def libs():
    for key in ("JPYPE_PATH", "LIVE2D_PY_PATH"):
        if os.getenv(key):
            p = Path(os.environ[key]).resolve()
            if p.is_dir() and str(p) not in sys.path:
                sys.path.append(str(p))


def doctor():
    libs()
    home = Path(os.environ.get("AUTO_VTB", ""))
    jvm = home / "runtime/bin/server/jvm.dll"
    core = Path(os.environ.get("CSM_CORE", ""))
    ff = Path(os.environ.get("FFMPEG") or shutil.which("ffmpeg") or "")
    return dict(
        Python=platform.python_version(),
        bits=struct.calcsize("P") * 8,
        OS=platform.system(),
        assertions=__debug__,
        JVM=home.is_absolute() and jvm.is_file(),
        jars=len(list((home / "app").glob("*.jar"))) if home.is_absolute() else 0,
        CSM_CORE=core.is_absolute() and core.is_file(),
        Node=bool(shutil.which("node")),
        FFmpeg=ff.is_file(),
        modules={
            x: find_spec(x) is not None
            for x in ("PIL", "psd_tools", "numpy", "scipy", "jpype", "live2d", "glfw", "OpenGL")
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["doctor"])
    p.add_argument("--json", action="store_true", help="只输出 UTF-8 JSON")
    opt = p.parse_args()
    if opt.json and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    print(json.dumps(doctor(), ensure_ascii=False, indent=2))
    if not opt.json:
        print("仅检查能否定位。实际兼容性以本机编译、回读和加载为准。")
