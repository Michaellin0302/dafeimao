"""大肥猫 V2 启动引导：把依赖放在包内，**不需要联网、不需要 pip、不需要装任何东西**。

工作电脑通常装不了东西，所以这里做的不是"提示用户去 pip install"，而是：
    1. 把 `vendor/` 放进 sys.path（包里自带的依赖，已解压好）；
    2. 如果 `import webview` 失败（换了 Python 版本、或 vendor 被清掉），
       就从 `wheels/` 里**按当前 Python 版本挑合适的 wheel，直接解压**到 vendor/，
       再试一次。完全不调用 pip。
    3. 还不行就弹一个说明清楚的对话框，而不是控制台里一行英文。

用法：
    python bootstrap.py            # 正常启动
    python bootstrap.py --check    # 只检查环境并打印结论
    python bootstrap.py --prefill  # 把当前 Python 的依赖解压到 vendor/ 后退出
"""
from __future__ import annotations

import ctypes
import importlib
import os
import platform
import sys
import traceback
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / "vendor"
WHEELS = ROOT / "wheels"

TITLE = "大肥猫 V2"
DEPENDENCY_ERROR = ""
BUILD = "V2-R11"


# ---------------------------------------------------------------- 日志 / 弹窗
def log_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "DaFeiMao"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except Exception:
        d = ROOT
    return d


def log(message: str):
    try:
        with open(log_dir() / "launch.log", "a", encoding="utf-8") as fh:
            fh.write(message.rstrip() + "\n")
    except Exception:
        pass


def say(title: str, text: str):
    """没有控制台也能看到原因的提示框。

    自动化测试时设 DAIFEIMAO_NO_DIALOG=1，改成打印，避免弹窗阻塞进程。
    """
    if os.environ.get("DAIFEIMAO_NO_DIALOG"):
        print(f"[{title}] {text}")
        return
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)  # MB_ICONERROR
    except Exception:
        print(text)


# ---------------------------------------------------------------- 依赖
def wheel_tag_ok(name: str) -> bool:
    """判断这个 wheel 是否和当前解释器匹配。

    纯 Python 包文件名以 `-none-any.whl` 结尾；
    带编译扩展的包会写 `cp311`、`cp312` 这类标签，必须和当前版本一致。
    """
    lower = name.lower()
    if not lower.endswith(".whl"):
        return False
    if lower.endswith("-none-any.whl"):
        python_tags = lower.rsplit("-", 3)[1].split(".")
        current = f"cp{sys.version_info[0]}{sys.version_info[1]}"
        return "py3" in python_tags or current in python_tags
    tag = f"cp{sys.version_info[0]}{sys.version_info[1]}"
    if tag not in lower:
        return False
    arch = "win_amd64" if platform.architecture()[0] == "64bit" else "win32"
    return arch in lower


def install_from_wheels(verbose: bool = True, target: Path | None = None) -> list[str]:
    """把匹配当前解释器的 wheel 解压到目标目录（默认 vendor/），返回解压的包名。"""
    target = Path(target) if target else VENDOR
    target.mkdir(parents=True, exist_ok=True)
    done = []
    if not WHEELS.is_dir():
        return done
    for whl in sorted(WHEELS.glob("*.whl")):
        if not wheel_tag_ok(whl.name):
            continue
        try:
            with zipfile.ZipFile(whl) as zf:
                zf.extractall(target)
            done.append(whl.name)
            if verbose:
                print(f"  已解压 {whl.name}")
        except Exception as exc:
            log(f"解压失败 {whl.name}: {exc!r}")
    importlib.invalidate_caches()
    return done


def ensure_vendor() -> bool:
    """Prepare matching offline wheels BEFORE any third-party import."""
    global DEPENDENCY_ERROR
    DEPENDENCY_ERROR = ""
    try:
        chosen = prepare_runtime()
        sys.path.insert(0, str(chosen))
        importlib.invalidate_caches()
        import _cffi_backend
        import webview
        log(f"runtime={chosen}; cffi={_cffi_backend.__file__}")
        return True
    except Exception:
        DEPENDENCY_ERROR = traceback.format_exc()
        log("Dependency preparation failed:\n" + DEPENDENCY_ERROR)
        return False


def prepare_runtime():
    import hashlib
    import tempfile
    import shutil
    tag = f"cp{sys.version_info[0]}{sys.version_info[1]}"
    arch = "win_amd64" if sys.maxsize > 2**32 else "win32"
    available = sorted(WHEELS.glob("*.whl"))
    if not available:
        raise RuntimeError(f"Offline dependency files missing: {WHEELS}. Restore the complete wheels folder beside bootstrap.py; do not reinstall Python.")
    wheels = sorted(w for w in available if wheel_tag_ok(w.name))
    if not any(w.name.startswith("cffi-") and tag in w.name and arch in w.name for w in wheels):
        raise RuntimeError(f"No bundled native wheel for {tag}/{arch}; no downloads attempted")
    digest = hashlib.sha256()
    for w in wheels:
        digest.update(w.name.encode())
        digest.update(w.read_bytes())
    parent = local_runtime_dir() / "offline-v2"
    target = parent / (tag + "-" + arch + "-" + digest.hexdigest()[:16])
    if (target / ".ready").is_file():
        return target
    parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="prepare-", dir=parent))
    try:
        for w in wheels:
            with zipfile.ZipFile(w) as z:
                for member in z.infolist():
                    dest = (staging / member.filename).resolve()
                    if staging.resolve() not in dest.parents:
                        raise ValueError("Unsafe wheel path")
                z.extractall(staging)
        (staging / ".ready").write_text("complete", encoding="utf-8")
        try:
            staging.rename(target)
        except FileExistsError:
            if not (target / ".ready").is_file():
                raise
        return target
    finally:
        if staging.exists():
            shutil.rmtree(staging)


# ---------------------------------------------------------------- OneDrive 兜底
def is_cloud_synced(path: Path) -> bool:
    """OneDrive / 坚果云这类同步目录会让 .NET 加载不了程序集，必须识别出来。"""
    text = str(path).lower()
    for marker in ("onedrive", "dropbox", "google drive", "googledrive", "nutstore"):
        if marker in text:
            return True
    try:
        import ctypes
        from ctypes import wintypes
        FILE_ATTRIBUTE_REPARSE_POINT = 0x400
        FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if attrs != 0xFFFFFFFF:
            if attrs & (FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS):
                return True
    except Exception:
        pass
    return False


def local_runtime_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or str(ROOT)
    d = Path(base) / "DaFeiMao" / "runtime"
    return d


def mirror_vendor_local() -> Path | None:
    """把 vendor/ 复制到本机目录（不在同步盘里），返回新路径。"""
    target = local_runtime_dir()
    marker = target / ".ready"
    try:
        if marker.exists() and (target / "webview").is_dir():
            return target
        if target.exists():
            import shutil
            shutil.rmtree(target, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        import shutil
        shutil.copytree(VENDOR, target)
        marker.write_text("ok", encoding="utf-8")
        log(f"vendor 已镜像到本机目录：{target}")
        return target
    except Exception as exc:
        log(f"镜像 vendor 失败：{exc!r}")
        return None


def ensure_clr():
    """确认 pythonnet 能真正拉起 .NET。

    不做"同一进程内换目录重试"：CLR 只初始化一次，第一次用同步盘里的
    ClrLoader.dll 失败之后，原生 DLL 已经加载，换路径也救不回来。
    所以同步盘的判断必须提前到 ensure_vendor()（那里先镜像再导入）。
    """
    try:
        import clr  # noqa: F401
        return True, "ok"
    except Exception as exc:
        detail = traceback.format_exc()
        log("clr 加载失败：\n" + detail)
        return False, detail


# ---------------------------------------------------------------- 检查
def diagnostics() -> dict:
    info = {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "arch": platform.architecture()[0],
        "vendor": VENDOR.is_dir(),
        "wheels": len(list(WHEELS.glob("*.whl"))) if WHEELS.is_dir() else 0,
    }
    try:
        import webview
        info["pywebview"] = getattr(webview, "__version__", "已安装")
    except Exception as exc:
        info["pywebview"] = f"缺失（{type(exc).__name__}）"
    try:
        import clr  # noqa: F401
        info["pythonnet"] = "可用"
    except Exception as exc:
        info["pythonnet"] = f"不可用（{type(exc).__name__}）"
    try:
        import tkinter  # noqa: F401
        info["tkinter"] = "可用"  # 桌宠需要
    except Exception:
        info["tkinter"] = "缺失（桌宠无法显示）"
    return info


def print_check(info: dict):
    print("大肥猫 V2 环境检查")
    print("  Python  :", info["python"], info["arch"])
    print("  解释器  :", info["executable"])
    print("  依赖库  :", info["pywebview"])
    print("  pythonnet:", info["pythonnet"])
    print("  .NET    :", info.get("clr", "—"))
    print("  tkinter :", info["tkinter"])
    print("  vendor  :", "有" if info["vendor"] else "无")
    print("  wheels  :", info["wheels"], "个")
    print("  程序目录:", info.get("root", "—"))
    print("  同步盘  :", info.get("synced", "—"))
    ok = (info["pywebview"] != "缺失" and "缺失" not in info["pywebview"]
          and info.get("clr") == "可用" and "缺失" not in info["tkinter"])
    print()
    print("  结论    :", "可以运行" if ok else "有缺项，见上面几行")
    return ok


# ---------------------------------------------------------------- 主流程
def fail(message: str, detail: str = ""):
    log("启动失败: " + message + ("\n" + detail if detail else ""))
    text = message
    if detail:
        text += "\n\n技术细节：\n" + detail[-900:]
    say(TITLE + " - 无法启动", text)
    sys.exit(1)


def main(argv: list[str]) -> int:
    mode = argv[0] if argv else ""
    if mode == "--check":
        print(f"DaFeiMao {BUILD}", flush=True)
        print(f"Python: {sys.version}; executable: {sys.executable}", flush=True)
        print(f"Root: {ROOT}", flush=True)
        print(f"Wheels: {WHEELS} ({len(list(WHEELS.glob('*.whl')))} files)", flush=True)
        print("Step 1: preparing offline dependencies...", flush=True)
        if not ensure_vendor():
            print(DEPENDENCY_ERROR, flush=True)
            return 1
        print("Step 2: loading .NET...", flush=True)
        clr_ok, clr_why = ensure_clr()
        if not clr_ok:
            print(clr_why, flush=True)
            return 1
        print("Step 3: checking Tkinter...", flush=True)
        info = diagnostics()
        info["clr"] = "可用"
        info["root"] = str(ROOT)
        info["synced"] = "是" if is_cloud_synced(ROOT) else "否"
        return 0 if print_check(info) else 1

    if mode == "--prefill":
        got = install_from_wheels()
        print(f"已解压 {len(got)} 个 wheel 到 vendor/")
        print_check(diagnostics())
        return 0

    log("=" * 60)
    log(f"build={BUILD}; root={ROOT}")
    log(f"python {sys.version.split()[0]} {platform.architecture()[0]}")
    log(f"executable {sys.executable}")

    if not ensure_vendor():
        fail(
            "离线依赖准备失败。\n\n"
            f"当前 Python：{sys.version.split()[0]}\n"
            f"依赖目录：{WHEELS}\n"
            f"找到 wheel 文件：{len(list(WHEELS.glob('*.whl')))} 个\n\n"
            "如果数量为 0，请将修复包内整个 wheels 文件夹放到 bootstrap.py 旁边。\n"
            "不要只复制启动脚本，也不需要重新安装 Python。\n"
            "如果文件齐全仍失败，请提供检查环境.bat 生成的 environment-check.txt。",
            DEPENDENCY_ERROR,
        )

    # WebView2 运行时检查（Windows 10/11 一般自带；缺失时给出明确指引）
    try:
        import webview  # noqa: F401
    except Exception as exc:
        fail("主界面组件加载失败。", repr(exc))

    clr_ok, clr_source = ensure_clr()
    log(f"clr 加载：{'成功' if clr_ok else '失败'}（{clr_source}）")
    if not clr_ok:
        fail(
            "主界面需要的 .NET 组件没能加载。\n\n"
            "原因可能是本机运行库、原生依赖或系统加载限制，需要查看完整日志。\n"
            "不能仅凭目录名称判断是同步盘导致。\n\n"
            "请运行检查环境.bat，并提供日志：\n"
            + str(log_dir() / "launch.log"),
            f"clr_source={clr_source}；root={ROOT}；suspended={is_cloud_synced(ROOT)}",
        )

    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.argv = [str(ROOT / "app_v2.py")] + argv

    import runpy
    try:
        runpy.run_path(str(ROOT / "app_v2.py"), run_name="__main__")
        return 0
    except SystemExit as exc:
        return int(exc.code or 0)
    except Exception:
        detail = traceback.format_exc()
        log("运行时异常:\n" + detail)
        fail("大肥猫运行中出错了，详细信息已记录到日志。", detail)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
