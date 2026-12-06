# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：大肥猫（macOS）。

用法（必须在 macOS 上跑，苹果不允许交叉编译）：
    python3 -m pip install pyinstaller
    pyinstaller --clean --noconfirm build_dafeimao_mac.spec

产物：dist/大肥猫.app
"""
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "v2_ui"), "v2_ui"),
    (str(ROOT / "assets"), "assets"),
    # 注意：**不能**把 vendor/ 打进来。
    # vendor/ 是给 Windows 离线安装用的快照，里面是
    # `_cffi_backend.cp314-win_amd64.pyd`、pythonnet 这类 Windows 二进制，
    # 在 mac 上既加载不了、又会和 pip 装的 pyobjc 版 pywebview 冲突。
    # mac 上 webview / bottle 等都由 venv 里的 pip 提供，PyInstaller 会自动收集。
    #
    # features/assets/fonts 也不打：那是 V1（tkinter 版）注册系统字体用的，
    # V2 走系统字体（mac 上是 PingFang SC），不需要。
]

hiddenimports = [
    "webview",
    "webview.platforms.cocoa",
    "bottle",
    "proxy_tools",
    "core.pet_mac_art",
    "core.pet_mac_backend",
    "core.pet_motion",
    "core.companion_menu",
    "core.quick_input",
    "core.rest_reminder",
    "core.hang_diagnostics",
]

excludes = [
    # 这些在 mac 上不需要，且会导致 PyInstaller 尝试打包 Windows 二进制
    "pythonnet",
    "clr",
    "clr_loader",
    "cffi",
    "pycparser",
    "numpy",
    "PIL",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    "matplotlib",
    "scipy",
    "pandas",
    "tkinter.test",
    "test",
    "unittest",
    "pydoc_data",
    "lib2to3",
    "distutils",
    "setuptools",
    "pip",
    "PyInstaller",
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
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="大肥猫",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,          # 按当前机器架构；要通用二进制请改成 ["x86_64", "arm64"]
    codesign_identity=None,    # 有开发者证书时填 "Developer ID Application: ..."
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="大肥猫",
)

app = BUNDLE(
    coll,
    name="大肥猫.app",
    icon=None,
    bundle_identifier="tech.dafeimao.app",
    info_plist={
        # 这个程序是「桌面配件」：不显示 Dock 图标，从菜单栏/桌宠操作
        "LSUIElement": True,
        "NSHighResolutionCapable": True,
        "CFBundleDisplayName": "大肥猫",
        "CFBundleName": "大肥猫",
        "CFBundleShortVersionString": "2.1.0",
        "NSHumanReadableCopyright": "数据只存在本机，不联网",
        # 全局热键需要辅助功能权限；不写这段系统不会提示用户去授权
        "NSAppleEventsUsageDescription": "用于读取空闲状态，判断是否需要提醒休息。",
    },
)
