"""配色、字体和一点点绘图小工具。

整体走浅色办公风：放在工位上，远看像一个正经的倒计时 / 待办小工具。
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path

import tkinter as tk
from tkinter import font as tkfont

# ---------------------------------------------------------------- 颜色
BG = "#F4F6FB"
CARD = "#FFFFFF"
CARD_SOFT = "#F8FAFD"
BORDER = "#E2E8F2"
BORDER_SOFT = "#EEF2F8"

TEXT = "#1F2A3A"
TEXT_SUB = "#5A6880"
MUTED = "#8B98AC"

ACCENT = "#3F6FE0"
ACCENT_DARK = "#2F57B8"
ACCENT_SOFT = "#E9F0FE"

GREEN = "#2C9C68"
GREEN_SOFT = "#E7F6EE"
AMBER = "#C0801C"
AMBER_SOFT = "#FCF1DE"
RED = "#CC5A57"
RED_SOFT = "#FBEBEA"
PINK = "#D9679A"
PINK_SOFT = "#FCEDF3"
PURPLE = "#7661C9"
PURPLE_SOFT = "#EFECFB"

WHITE = "#FFFFFF"

PALETTES = {
    "light": {
        "BG": "#EEF4FB", "CARD": "#FFFFFF", "CARD_SOFT": "#F7FAFE",
        "BORDER": "#E3EAF2", "BORDER_SOFT": "#EDF2F8",
        "TEXT": "#1B1B1B", "TEXT_SUB": "#5C6470", "MUTED": "#8A94A3",
        "ACCENT": "#0067C0", "ACCENT_DARK": "#005A9E", "ACCENT_SOFT": "#E5F1FB",
        "GREEN": "#0F7B0F", "GREEN_SOFT": "#E7F6E7",
        "AMBER": "#9D5D00", "AMBER_SOFT": "#FFF3D8",
        "RED": "#C42B1C", "RED_SOFT": "#FDECEA",
        "PINK": "#C2397A", "PINK_SOFT": "#FCE9F1",
        "PURPLE": "#6B4EA8", "PURPLE_SOFT": "#F0ECFA",
    },
    "dark": {
        "BG": "#0F1F1C", "CARD": "#142A25", "CARD_SOFT": "#1A332D",
        "BORDER": "#2B4A42", "BORDER_SOFT": "#234039",
        "TEXT": "#EEF4ED", "TEXT_SUB": "#C2D3CA", "MUTED": "#8FA89E",
        "ACCENT": "#9BD3B2", "ACCENT_DARK": "#7FBF9B", "ACCENT_SOFT": "#26473C",
        "GREEN": "#9BD3B2", "GREEN_SOFT": "#203B32",
        "AMBER": "#D6AE6C", "AMBER_SOFT": "#3A3020",
        "RED": "#E08A82", "RED_SOFT": "#3A2524",
        "PINK": "#D8A0B4", "PINK_SOFT": "#3A2830",
        "PURPLE": "#B9A6D8", "PURPLE_SOFT": "#2E2A3C",
    },
    "warm": {
        "BG": "#F5F1E8", "CARD": "#FFFDF8", "CARD_SOFT": "#FAF6EE",
        "BORDER": "#E6DECF", "BORDER_SOFT": "#EFE8DB",
        "TEXT": "#3E3A33", "TEXT_SUB": "#6F675C", "MUTED": "#9B9183",
        "ACCENT": "#6E8B6A", "ACCENT_DARK": "#567054", "ACCENT_SOFT": "#EAF1E6",
        "GREEN": "#5F8B5A", "GREEN_SOFT": "#E8F1E4",
        "AMBER": "#B07A3A", "AMBER_SOFT": "#F8EBD8",
        "RED": "#B85C55", "RED_SOFT": "#F8E7E3",
        "PINK": "#C77A96", "PINK_SOFT": "#F7E8EE",
        "PURPLE": "#7D6A9E", "PURPLE_SOFT": "#EFEAF5",
    },
}
THEMES = ("system", "light", "dark", "warm")

FONT_CHOICES = {
    "kaiti": ("楷体", ("楷体", "KaiTi")),
    "lxgw": ("文楷", ("LXGW WenKai GB Lite",)),
    "xiaolai": ("小赖", ("ZhuoJiao Xiaolai",)),
    "yahei": ("雅黑", ("Microsoft YaHei UI", "Microsoft YaHei")),
}


def apply_font(name: str) -> str:
    global _FAMILY
    key = name if name in FONT_CHOICES else "kaiti"
    try:
        available = set(tkfont.families())
    except Exception:
        available = set()
    for family in FONT_CHOICES[key][1]:
        if family in available:
            _FAMILY = family
            return key
    _FAMILY = FONT_CHOICES["lxgw"][1][0]
    return "lxgw"


def system_theme() -> str:
    if os.name != "nt":
        return "light"
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if int(value) else "dark"
    except Exception:
        return "light"


def apply_theme(name: str) -> str:
    """应用 light / dark / warm；system 按 Windows 应用主题选择。"""
    key = name if name in ("light", "dark", "warm") else system_theme()
    palette = PALETTES[key]
    globals().update(palette)
    PHASE_COLOR.update({
        "work": ACCENT, "lunch": AMBER, "before": PURPLE,
        "after": GREEN, "rest": GREEN,
    })
    return key


def load_bundled_font() -> None:
    """Windows 专属：把自带字体注册到系统，Tk 才能用字体名引用。

    macOS 上不需要这一步（PingFang SC / 系统字够用），而且打包后不能按
    __file__ 找路径 —— 所以这里直接跳过。
    """
    if os.name != "nt":
        return
    try:
        from core.config import resource_root

        base = resource_root() / "features" / "assets" / "fonts"
    except Exception:
        base = Path(__file__).resolve().parent.parent / "features" / "assets" / "fonts"
    for filename in ("LXGWWenkaiGBLite-Regular.ttf", "DaFeiMaoXiaolai.ttf"):
        path = base / filename
        if not path.exists():
            continue
        try:
            ctypes.windll.gdi32.AddFontResourceExW(str(path), 0x10, 0)
        except Exception:
            pass

# 倒计时不同阶段的主色
PHASE_COLOR = {
    "work": ACCENT,
    "lunch": AMBER,
    "before": PURPLE,
    "after": GREEN,
    "rest": GREEN,
}

# 便笺可选颜色
NOTE_COLORS = [
    ("yellow", "#FFF6D8", "#B58A12"),
    ("blue", "#E8F1FE", "#2F63C9"),
    ("green", "#E8F6EC", "#2C8A57"),
    ("pink", "#FDEDF4", "#B94F7F"),
    ("purple", "#F1EAFB", "#7C5AA6"),
]
NOTE_TINT = {key: (bg, fg) for key, bg, fg in NOTE_COLORS}

_FAMILY = "Segoe UI"
_MONO = "Consolas"

# 屏幕缩放倍数（125% 缩放 = 1.25）。init() 里按真实 DPI 算出来。
SCALE = 1.0


def px(value: float) -> int:
    """把设计稿上的像素换算成当前屏幕像素。"""
    return int(round(value * SCALE))


def init(root: tk.Misc) -> None:
    """在 Tk 创建之后调用一次：挑选字体，并按系统 DPI 设定缩放。"""
    global _FAMILY, _MONO, SCALE
    try:
        families = set(tkfont.families(root))
    except Exception:
        families = set()
    for name in (
        "LXGW WenKai GB Lite",
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "PingFang SC",
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "WenQuanYi Micro Hei",
        "Segoe UI",
    ):
        if name in families:
            _FAMILY = name
            break
    for name in ("Consolas", "Cascadia Mono", "DejaVu Sans Mono", "Courier New"):
        if name in families:
            _MONO = name
            break

    try:
        dpi = float(root.winfo_fpixels("1i"))
    except Exception:
        dpi = 96.0
    SCALE = max(1.0, min(2.0, round(dpi / 96.0, 2)))
    try:
        root.tk.call("tk", "scaling", max(1.0, dpi / 72.0))
    except Exception:
        pass


def family() -> str:
    return _FAMILY


def f(size: int = 10, weight: str = "normal", slant: str = "roman"):
    """正文字体。整体放大约 1 号，保证小字也看得清。"""
    return (_FAMILY, -max(10, px((size + 1) * 4 / 3)), weight, slant)


def digits(size: int = 34):
    """倒计时数字字体。"""
    return (_MONO, -max(12, px(size * 4 / 3)), "bold")


def rounded_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kwargs):
    """在 canvas 上画圆角矩形（用平滑多边形模拟）。"""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    points = [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


def lighten(hex_color: str, amount: float = 0.12) -> str:
    """把颜色往白色方向提亮，amount 0~1。"""
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    r = int(r + (255 - r) * amount)
    g = int(g + (255 - g) * amount)
    b = int(b + (255 - b) * amount)
    return f"#{r:02X}{g:02X}{b:02X}"


def darken(hex_color: str, amount: float = 0.12) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return f"#{int(r * (1 - amount)):02X}{int(g * (1 - amount)):02X}{int(b * (1 - amount)):02X}"
