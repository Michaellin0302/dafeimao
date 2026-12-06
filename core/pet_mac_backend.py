"""macOS 桌宠渲染后端：用 tkinter Canvas + PhotoImage 贴图。

为什么和 Windows 不能共用：
    Windows 用分层窗口（UpdateLayeredWindow）推送预乘 BGRA，能做到逐像素透明
    —— 猫的边缘是抗锯齿的，不受任何窗口矩形限制。
    macOS 的 Tk 8.6 没有等价的「逐像素推送」接口，能做的是
      `root.attributes('-transparent', True)` + `configure(bg='systemTransparent')`，
    再加 `wm_attributes('-alpha')`。
    这个组合在 macOS 上确实能让窗口背景透明、只剩绘制的图，
    但它靠的是窗口级透明色，**边缘抗锯齿会略差**（周围可能有一圈极淡的边）。

所以这里的取舍：
    - 立绘和气泡的 alpha 仍然被尊重（Tk 的 PhotoImage 支持 RGBA PNG）
    - 但圆角/弧形边缘的过渡不如 Windows 版锐利
    - 这是平台限制，不是 bug；真机验收时请重点看这一点

未在真机验证：这段代码是按 Tk / macOS 的公开行为写的，
但没有 Mac 可供测试。拿去跑之前请先按 docs/mac-验证清单.md 逐条确认。
"""
from __future__ import annotations

import base64
import sys
import tkinter as tk
from pathlib import Path


def available() -> bool:
    return sys.platform == "darwin"


def make_transparent(root: tk.Tk) -> bool:
    """把窗口设成背景透明；返回是否成功。

    macOS 上按顺序尝试几种写法：不同 Tk 版本接受的系统颜色名不一样。
    """
    for bg in ("systemTransparent", "systemTransparentColor"):
        try:
            root.configure(bg=bg)
            root.wm_attributes("-transparent", True)
            # 有些 Tk 构建需要同时把 transparentcolor 设成同一个名字
            try:
                root.wm_attributes("-transparentcolor", bg)
            except tk.TclError:
                pass
            return True
        except tk.TclError:
            continue
    # 全都失败时退化成「接近纯黑的背景」，视觉上不如真透明但不至于崩
    try:
        root.configure(bg="#010101")
        return False
    except tk.TclError:
        return False


class CanvasBackend:
    """把 BGRA 帧贴到 Canvas 上。

    Windows 版每帧直接推 DIB；mac 版要把字节串变成 Tk 认识的图片，
    这里走 PNG（Tk 8.6 原生支持 PNG），用标准库 zlib 自己编码，
    不引第三方库 —— 和项目「纯标准库」的约定一致。
    """

    def __init__(self, root: tk.Tk, width: int, height: int):
        self.root = root
        self.width = width
        self.height = height
        self.canvas = tk.Canvas(
            root, width=width, height=height,
            highlightthickness=0, bd=0, bg=root.cget("bg"),
        )
        self.canvas.pack(fill="both", expand=True)
        self._item = None
        self._photo = None

    # ------------------------------------------------------------ 编码
    @staticmethod
    def _bgra_to_png(data: bytes, width: int, height: int) -> bytes:
        """预乘 BGRA（Windows 的格式）→ 非预乘 RGBA PNG 字节。

        桌宠的帧在 render() 里产出时就是预乘 alpha，这里要反预乘，
        否则半透明边缘会偏暗一圈。
        """
        import struct
        import zlib

        raw = bytearray()
        for y in range(height):
            raw.append(0)                       # 每行的 filter type
            base = y * width * 4
            for x in range(width):
                i = base + x * 4
                b, g, r, a = data[i], data[i + 1], data[i + 2], data[i + 3]
                if a == 0:
                    raw.extend((0, 0, 0, 0))
                    continue
                if a != 255:
                    r = min(255, (r * 255) // a)
                    g = min(255, (g * 255) // a)
                    b = min(255, (b * 255) // a)
                raw.extend((r, g, b, a))

        def chunk(tag: bytes, payload: bytes) -> bytes:
            body = tag + payload
            return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        png += chunk(b"IEND", b"")
        return png

    # ------------------------------------------------------------ 绘制
    def show(self, frame: bytes):
        """把一帧 BGRA 画到画布上。"""
        png = self._bgra_to_png(frame, self.width, self.height)
        photo = tk.PhotoImage(data=base64.b64encode(png), format="png")
        if self._item is None:
            self._item = self.canvas.create_image(0, 0, anchor="nw", image=photo)
        else:
            self.canvas.itemconfigure(self._item, image=photo)
        # 必须留引用，否则 PhtoImage 被回收后画面上就没有图了
        self._photo = photo

    def geometry(self, x: int, y: int):
        self.root.geometry(f"{self.width}x{self.height}+{int(x)}+{int(y)}")


def resolve_renderer():
    """返回当前平台可用的渲染实现名。"""
    return "mac-tk" if available() else "win-gdi"
