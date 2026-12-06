"""应用信息与数据目录。

数据默认保存在 %APPDATA%\\DaFeiMao\\data.json。
（老版本叫「桌角」，旧目录 %APPDATA%\\ZhuoJiao 会被自动继承，见 core/store.py。）
想做成 U 盘便携版：在程序目录放一个空的 portable.txt，数据就会写到程序目录下的 data\\。

两个版本号是分开的：
    VERSION        应用版本（用户看到的）
    SCHEMA_VERSION 数据结构版本（迁移用，见 core/store.py）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "大肥猫"
APP_ID = "DaFeiMao"
LEGACY_APP_ID = "ZhuoJiao"
VERSION = "2.1.0-R12"
SCHEMA_VERSION = 4
TAGLINE = "今天按自己的节奏来"


def frozen() -> bool:
    """是否在打包后的可执行文件里运行（PyInstaller）。"""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """只读资源目录（assets / v2_ui）。打包后在 _MEIPASS 里。"""
    if frozen():
        base = getattr(sys, "_MEIPASS", None)
        if base:
            return Path(base)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def app_root() -> Path:
    """程序所在目录（大肥猫/）。

    源码运行时是项目根；打包后是 exe 所在目录 —— 这样 portable.txt
    放到 exe 旁边仍然能被认出来，和源码版行为一致。
    """
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


LEO_EDITION = (resource_root() / "LEO_EDITION").exists()


def data_dir() -> Path:
    env = os.environ.get("DAIFEIMAO_HOME")
    if env:
        path = Path(env).expanduser()
    elif (app_root() / "portable.txt").exists():
        path = app_root() / "data"
    elif sys.platform == "darwin":
        # macOS 的习惯位置。放在 ~/Library/Application Support 下，
        # 而不是 ~/.config —— 后者虽然能用，但 mac 用户备份/清理时找不到。
        path = Path.home() / "Library" / "Application Support" / APP_ID
    else:
        base = (
            os.environ.get("APPDATA")
            or os.environ.get("XDG_CONFIG_HOME")
            or str(Path.home() / ".config")
        )
        path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def legacy_data_dir() -> Path:
    """旧版本「桌角」的数据目录，用于自动继承存档。"""
    base = (
        os.environ.get("APPDATA")
        or os.environ.get("XDG_CONFIG_HOME")
        or str(Path.home() / ".config")
    )
    return Path(base) / LEGACY_APP_ID


def data_file() -> Path:
    return data_dir() / "data.json"


def log_file() -> Path:
    return data_dir() / "error.log"


def enable_dpi_awareness() -> None:
    """让 Windows 按真实像素渲染，避免高分屏整体被拉伸变糊。"""
    if os.name != "nt":
        return
    import ctypes

    try:
        # Per-Monitor V2（Win10 1703+）
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass
