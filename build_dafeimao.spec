# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：大肥猫（Windows）。

用法：
    pyinstaller --clean --noconfirm build_dafeimao.spec

产物：dist/大肥猫/大肥猫.exe（onedir，不是 onefile）
为什么用 onedir 而不是 onefile：
    这个程序要再起一个「桌宠子进程」（exe --pet-mode）。onefile 每次启动
    都会重新解压一份到临时目录，起桌宠要再解压一遍，启动会慢一倍以上，
    而且临时目录被清理时正在运行的桌宠会出问题。onedir 只解压一次。
"""
import sys
from pathlib import Path

# spec 文件里的路径都以「spec 所在目录」为基准
ROOT = Path(SPECPATH)

block_cipher = None

datas = [
    # 前端（HTML/CSS/JS）——运行时通过本地 HTTP 服务读这些文件
    (str(ROOT / "v2_ui"), "v2_ui"),
    # 美术资源：立绘、图标、字体、manifest
    (str(ROOT / "assets"), "assets"),
    # 第三方纯 Python 依赖（pywebview / bottle 等）。没有它界面起不来。
    (str(ROOT / "vendor"), "vendor"),
]

# 这些模块是运行时按需 import 的（或在子进程里用），
# PyInstaller 静态分析扫不到，必须显式收集。
hiddenimports = [
    "webview",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "bottle",
    "clr_loader",
    "pythonnet",
    "proxy_tools",
    "core.pet_native_art",
    "core.pet_motion",
    "core.companion_menu",
    "core.quick_input",
    "core.rest_reminder",
    "core.keepalive",
    "core.hang_diagnostics",
]

excludes = [
    # 这些在程序里用不到，排掉能显著减小体积
    "tkinter.test",
    "test",
    "unittest",
    "pydoc_data",
    "lib2to3",
    "distutils",
    "setuptools",
    "pip",
    "PyInstaller",
    "numpy",
    "PIL",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "matplotlib",
    "scipy",
    "pandas",
]

a = Analysis(
    [str(ROOT / "app_v2.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="大肥猫",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # 窗口程序，不要黑框
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,              # 有 .ico 时填路径
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="大肥猫",
)
