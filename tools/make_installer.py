"""构建 Windows 安装程序：把 dist/大肥猫 打成 payload.zip，再套上安装器 UI。

用法：
    python tools/make_installer.py

产物：
    dist/大肥猫-Setup-2.1.0.exe     ← 双击安装
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "大肥猫"
APP_VERSION = "2.1.0"
DIST_APP = ROOT / "dist" / APP_NAME
BUILD = ROOT / "build_installer"
PAYLOAD = BUILD / "payload.zip"


def make_payload() -> None:
    if not DIST_APP.is_dir():
        raise SystemExit(f"先打包本体：dist/{APP_NAME} 不存在。\n"
                         f"先跑：pyinstaller --clean --noconfirm build_dafeimao.spec")
    BUILD.mkdir(parents=True, exist_ok=True)
    PAYLOAD.unlink(missing_ok=True)
    files = [p for p in DIST_APP.rglob("*") if p.is_file()]
    print(f"打包 payload：{len(files)} 个文件 → {PAYLOAD}")
    with zipfile.ZipFile(PAYLOAD, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            zf.write(p, p.relative_to(DIST_APP))
    size = PAYLOAD.stat().st_size
    print(f"payload.zip = {size / 1048576:.1f} MB")


def build_setup() -> Path:
    spec = BUILD / "setup.spec"
    BUILD.mkdir(parents=True, exist_ok=True)
    default_dir = os.environ.get("LOCALAPPDATA", "")
    spec.write_text(f"""# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

ROOT = Path({str(ROOT)!r})
BUILD = Path({str(BUILD)!r})

a = Analysis(
    [str(ROOT / "tools" / "installer_main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(BUILD / "payload.zip"), ".")],
    hiddenimports=["tkinter", "tkinter.messagebox", "tkinter.ttk", "winreg"],
    hookspath=[],
    hooksconfig={{}},
    runtime_hooks=[],
    excludes=["numpy", "PIL", "PyQt5", "PyQt6", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [],
    name={f"{APP_NAME}-Setup-{APP_VERSION}"!r},
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    runtime_tmpdir=None, console=False, disable_windowed_traceback=False,
)
""", encoding="utf-8")

    print("编译安装器…")
    result = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
         "--distpath", str(ROOT / "dist"), "--workpath", str(BUILD / "work"),
         str(spec)],
        cwd=str(ROOT), capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stdout[-3000:])
        print(result.stderr[-3000:])
        raise SystemExit("安装器编译失败")
    out = ROOT / "dist" / f"{APP_NAME}-Setup-{APP_VERSION}.exe"
    if not out.exists():
        raise SystemExit(f"没找到产物：{out}")
    return out


def main() -> int:
    make_payload()
    out = build_setup()
    print(f"\n完成：{out}  ({out.stat().st_size / 1048576:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
