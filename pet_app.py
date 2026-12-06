"""大肥猫 V2 桌宠：独立进程里的透明窗口，显示真实 PNG 美术。

为什么不用 `-transparentcolor`：
    色键透明会把抗锯齿边缘和键色混在一起，出现一圈色晕（INTEGRATION_CN.md §7
    明确要求先解决，不能用奶油底截图掩盖）。
    所以这里用 Win32 **分层窗口 + UpdateLayeredWindow**，直接推送预乘 alpha 的
    BGRA 位图，边缘是真透明。

美术来源：
    assets/art/pets/{cat,dog}/{awake,sleep}.png（由 manifest 描述，见 backend/art.py）
    没有动画帧就保持静止，不交替清醒/睡眠伪装动画。

用法（由 app_v2.py 拉起）：
    python pet_app.py --origin http://127.0.0.1:PORT --token TOKEN
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import random
import sys
import time
import tkinter as tk
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    # 打包后立绘在 _MEIPASS 里，不能按 __file__ 找
    from core.config import resource_root

    ROOT = resource_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Use the same native alpha renderer on every work PC, regardless of installed packages.
Image = ImageDraw = ImageFont = None

ART = ROOT / "assets" / "art"
MANIFEST = ART / "manifests" / "art.json"

WIDTH, HEIGHT = 240, 250
BUBBLE_MS = 4200
IDLE_MIN_MS = 9 * 60 * 1000
IDLE_RANGE_MS = 14 * 60 * 1000
IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
# 动画刷新：清醒时 ~30fps，睡着时 10fps（呼吸幅度小，够用且省电）
TICK_AWAKE_MS = 33
TICK_SLEEP_MS = 100
TICK_IDLE_MS = 400
HOP_MS = 620                      # 被摸一下之后的小跳时长
HOP_HEIGHT = 5                    # 小跳高度（像素）

# ---------------------------------------------------------------- Win32
# 整个 Win32 段只在 Windows 上执行。macOS 上 ctypes.windll 根本不存在，
# 模块级直接访问会 ImportError/AttributeError，连程序都起不来。
if IS_WINDOWS:
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
else:                                    # pragma: no cover - 非 Windows 平台
    user32 = None
    gdi32 = None

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TOOLWINDOW = 0x00000080
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
GA_ROOT = 2
SW_HIDE = 0
SW_SHOW = 5
# SetWindowPos 的标志位：改完扩展样式必须让系统重建边框，否则分层不生效
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
                ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


# --- 显式声明签名：64 位下不声明会把句柄截断成 32 位 ---
if IS_WINDOWS:
    user32.GetDC.argtypes = [wt.HWND]
    user32.GetDC.restype = wt.HDC
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    user32.GetAncestor.restype = wt.HWND
    user32.IsWindow.argtypes = [wt.HWND]
    user32.IsWindow.restype = wt.BOOL
    user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wt.UINT]
    user32.SetWindowPos.restype = wt.BOOL
    user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT),
                                           ctypes.POINTER(wt.SIZE), wt.HDC,
                                           ctypes.POINTER(wt.POINT), wt.DWORD,
                                           ctypes.c_void_p, wt.DWORD]
    user32.UpdateLayeredWindow.restype = wt.BOOL

    gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    gdi32.CreateCompatibleDC.restype = wt.HDC
    gdi32.DeleteDC.argtypes = [wt.HDC]
    gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
    gdi32.CreateDIBSection.restype = wt.HBITMAP
    gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    gdi32.SelectObject.restype = wt.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteObject.restype = wt.BOOL


def log(message: str):
    try:
        from core import config

        with open(config.log_file(), "a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] pet: {message}\n")
    except Exception:
        pass


def enable_dpi():
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# ---------------------------------------------------------------- 客户端
class Client:
    def __init__(self, origin: str, token: str):
        self.origin = origin.rstrip("/")
        self.token = token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, method, path, body=None):
        url = f"{self.origin}{path}"
        sep = "&" if "?" in path else "?"
        url = f"{url}{sep}token={urllib.parse.quote(self.token)}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"X-DaFeiMao-Token": self.token}
        if data:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with self.opener.open(req, timeout=4) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get(self, action):
        return self._call("GET", f"/api/{action}")

    def post(self, action, body=None):
        return self._call("POST", f"/api/{action}", body or {})


# ---------------------------------------------------------------- 素材
def load_manifest() -> dict:
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception as exc:
        log(f"manifest unreadable: {exc!r}")
        return {}


def pose_image(manifest: dict, species: str, pose: str):
    entry = ((manifest.get("pet") or {}).get(species) or {}).get(pose)
    if not entry:
        return None
    path = ART / entry.get("path", "")
    if not path.is_file():
        return None
    try:
        return Image.open(path).convert("RGBA")
    except Exception:
        return None


def resolve_font(size: int):
    if ImageFont is None:
        return None
    for name in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc",
                 r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


class PetWindow:
    def __init__(self, client: Client, transparent: bool = True):
        self.client = client
        self.manifest = load_manifest()
        self.alive = True
        self.press = None
        self.bubble_text = ""
        self.bubble_until = 0.0
        self.sleeping = False
        self.happy_start = 0.0
        self._last_frame = None
        self._buf = None
        self.next_idle = self._schedule_idle()
        self.state = {"name": "团子", "quiet": {}, "bubbles": True, "stay_on_top": True}
        self.species = "cat"
        self.pose = "awake"
        self.stay_on_top = True
        self._cache: dict[str, Image.Image] = {}
        self.menu = None
        self.quick = None
        # 右键菜单弹出时的鼠标位置；随手记的小输入框也开在这儿
        self._menu_position = None
        self.hop_scale = 1.0
        self.scale = 1.0
        self.font_bubble = resolve_font(15)

        self.root = tk.Tk()
        self.root.title("团子")
        self.root.overrideredirect(True)
        self.root.geometry(f"{WIDTH}x{HEIGHT}+{0}+{0}")
        self.root.configure(bg="#101010")
        try:
            self.root.attributes("-topmost", self.stay_on_top)
        except Exception:
            pass

        self.backend = None
        if IS_MAC:
            # macOS 没有 UpdateLayeredWindow，改用 Canvas + 透明窗口。
            # 见 core/pet_mac_backend.py 里关于「边缘抗锯齿略差」的说明。
            from core import pet_mac_backend

            pet_mac_backend.make_transparent(self.root)
            self.backend = pet_mac_backend.CanvasBackend(self.root, WIDTH, HEIGHT)
            self.hwnd = 0
        else:
            self.root.update_idletasks()
            self.root.update()
            self.hwnd = self._top_hwnd()
            self._make_layered()

        self._bind()
        self._load_state()
        self._place()
        self._render()
        self.root.update_idletasks()
        self.root.after(120, self._tick)
        self.root.after(2000, self._slow)

    # ------------------------------------------------------------ Win32
    def _top_hwnd(self) -> int:
        hwnd = int(self.root.winfo_id())
        try:
            top = user32.GetAncestor(wt.HWND(hwnd), GA_ROOT)
            if top:
                return int(top)
        except Exception:
            pass
        return hwnd

    def _make_layered(self):
        try:
            style = user32.GetWindowLongW(wt.HWND(self.hwnd), GWL_EXSTYLE)
            user32.SetWindowLongW(wt.HWND(self.hwnd), GWL_EXSTYLE,
                                  style | WS_EX_LAYERED | WS_EX_TOOLWINDOW)
            user32.SetWindowPos(wt.HWND(self.hwnd), None, 0, 0, 0, 0, SWP_FRAMECHANGED
                                | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER)
        except Exception as exc:
            log(f"layered style failed: {exc!r}")

    def _blit(self, img):
        """把一帧送到屏幕。

        Windows：预乘 BGRA → UpdateLayeredWindow，逐像素真透明。
        macOS：同格式字节 → Canvas 贴图（窗口本身靠 tk 的 -transparent）。
        """
        if isinstance(img, bytes):
            width, height = WIDTH, HEIGHT
            data = img
        else:
            width, height = img.size
            rgba = img.convert("RGBA")
            src = rgba.tobytes()
            alpha = rgba.split()[3].tobytes()
            data = bytearray(width * height * 4)
            for i in range(width * height):
                av = alpha[i]
                base = i * 4
                if av == 0:
                    continue
                k = av / 255.0
                data[base] = int(src[base + 2] * k)      # B
                data[base + 1] = int(src[base + 1] * k)  # G
                data[base + 2] = int(src[base] * k)      # R
                data[base + 3] = av

        if IS_MAC:
            # mac 分支要的是「预乘 BGRA」——上面的 else 分支已经把 RGBA 转成它了；
            # bytes 输入本来就已是预乘格式，直接用。
            self.backend.show(bytes(data))
            return

        hdc_screen = user32.GetDC(None)
        hdc_mem, hbmp, bits = self._ensure_buffer(width, height)
        try:
            ctypes.memmove(bits, bytes(data), len(data))
            size = wt.SIZE(width, height)
            src_pt = wt.POINT(0, 0)
            dst_pt = wt.POINT(int(self.root.winfo_x()), int(self.root.winfo_y()))
            blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
            drawn = user32.UpdateLayeredWindow(wt.HWND(self.hwnd), hdc_screen,
                                       ctypes.byref(dst_pt), ctypes.byref(size),
                                       hdc_mem, ctypes.byref(src_pt), 0,
                                       ctypes.byref(blend), ULW_ALPHA)
            if not drawn:
                raise RuntimeError(f"UpdateLayeredWindow failed: {ctypes.windll.kernel32.GetLastError()}")
        except Exception as exc:
            log(f"blit failed: {exc!r}")
            raise
        finally:
            user32.ReleaseDC(None, hdc_screen)

    def _ensure_buffer(self, width: int, height: int):
        """复用同一块 DIB：30fps 下不再每帧创建/销毁 GDI 对象。"""
        if self._buf is not None and self._buf[0] == (width, height):
            return self._buf[1]
        hdc_screen = user32.GetDC(None)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        user32.ReleaseDC(None, hdc_screen)
        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(info), 0,
                                      ctypes.byref(bits), None, 0)
        if not hbmp:
            raise RuntimeError("CreateDIBSection failed")
        gdi32.SelectObject(hdc_mem, hbmp)
        self._buf = ((width, height), (hdc_mem, hbmp, bits))
        return self._buf[1]

    # ------------------------------------------------------------ 绘制
    def _bubble_image(self, text: str) -> Image.Image:
        pad_x, pad_y = 12, 9
        per_line = 14
        lines = [text[i:i + per_line] for i in range(0, len(text), per_line)][:3]
        try:
            widths = [self.font_bubble.getbbox(line)[2] for line in lines]
        except Exception:
            widths = [len(line) * 12 for line in lines]
        width = min(WIDTH - 16, pad_x * 2 + (max(widths) if widths else 60))
        height = pad_y * 2 + len(lines) * 20
        box = Image.new("RGBA", (int(width), int(height)), (0, 0, 0, 0))
        draw = ImageDraw.Draw(box)
        draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=12,
                               fill=(253, 250, 244, 246),
                               outline=(214, 198, 178, 255), width=2)
        for index, line in enumerate(lines):
            draw.text((pad_x, pad_y + index * 20), line, font=self.font_bubble,
                      fill=(58, 44, 34, 255))
        return box

    def _sprite(self) -> Image.Image | None:
        key = f"{self.species}/{self.pose}"
        if key in self._cache:
            return self._cache[key]
        img = pose_image(self.manifest, self.species, self.pose)
        if img is None and self.pose != "awake":
            img = pose_image(self.manifest, self.species, "awake")
        if img is not None:
            target_w = 168
            ratio = target_w / img.width
            img = img.resize((target_w, max(1, int(img.height * ratio))), Image.LANCZOS)
        self._cache[key] = img
        return img

    def _render(self, force: bool = False):
        if Image is None:
            # Windows 用 GDI+ 渲染，macOS 用纯标准库渲染（GDI+ 在 mac 上不存在）。
            if IS_MAC:
                from core.pet_mac_art import render
            else:
                from core.pet_native_art import render
            poses = (self.manifest.get("pet") or {}).get(self.species) or {}
            entry = poses.get(self.pose) or poses.get("awake") or {}
            path = ART / entry.get("path", "")
            if not path.is_file():
                raise RuntimeError(f"Pet sprite missing: {path}")
            quiet = bool((self.state.get("quiet") or {}).get("active"))
            message = self.bubble_text if time.time() < self.bubble_until else ""
            frame = render(path, WIDTH, HEIGHT, message, False,
                           tuple(entry["source_rect"]) if entry.get("source_rect") else None, entry.get("display_width", 168))
            if entry.get("animation") == "soft-tail-ears-v1" and not self.sleeping and not quiet:
                from core.pet_motion import animate
                frame = animate(frame, WIDTH, HEIGHT, time.monotonic())
            elif self.species == "cat" and self.sleeping and not quiet:
                from core.pet_motion import animate_sleep
                frame = animate_sleep(frame, WIDTH, HEIGHT, time.monotonic())
            lift = self._hop_offset()
            if lift:
                row = WIDTH * 4
                frame = frame[lift * row:] + bytes(lift * row)
            if not force and not lift and frame is self._last_frame:
                return                       # 同一个画面，不重复上传
            self._last_frame = frame if not lift else None
            self._blit(frame)
            if IS_MAC:
                # mac 版气泡由 Canvas 单独画在猫上方（纯 Python 里不做字形栅格化）。
                self._draw_mac_bubble()
            return
        canvas = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        sprite = self._sprite()
        if sprite is not None:
            x = (WIDTH - sprite.width) // 2
            y = HEIGHT - sprite.height - 4 - self._hop_offset()
            canvas.alpha_composite(sprite, (x, y))

        if self.bubble_text and time.time() < self.bubble_until:
            bubble = self._bubble_image(self.bubble_text)
            bx = (WIDTH - bubble.width) // 2
            canvas.alpha_composite(bubble, (max(4, bx), 4))
        elif self.bubble_text:
            self.bubble_text = ""

        self._blit(canvas)

    def _draw_mac_bubble(self):
        """macOS：在 Canvas 上用 Tk 自带的文字绘制能力画气泡。

        Windows 版是在位图里画好气泡再整帧推送；mac 没有离屏位图管道，
        所以直接画在 Canvas 上 —— 好处是能复用系统字体、支持中文渲染，
        代价是气泡和猫在同一层（叠加顺序靠 tag_raise 保证）。
        """
        canvas = self.backend.canvas
        canvas.delete("bubble")
        message = self.bubble_text if time.time() < self.bubble_until else ""
        if not message:
            return
        text = message[:42]
        # 圆角矩形：Tk 没有圆角矩形图元，用 smooth 的多边形近似
        pad = 12
        # 先用一个临时 text 量出实际宽高
        probe = canvas.create_text(
            WIDTH // 2, 0, text=text, font=("PingFang SC", 12),
            width=WIDTH - 40, anchor="n", tags="bubble_probe",
            state="hidden")
        bbox = canvas.bbox(probe)
        canvas.delete(probe)
        if not bbox:
            return
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        box_w = min(WIDTH - 16, tw + pad * 2)
        box_h = th + pad * 2
        x0 = (WIDTH - box_w) // 2
        y0 = 4
        x1, y1 = x0 + box_w, y0 + box_h
        r = 12
        points = [
            x0 + r, y0, x1 - r, y0, x1, y0 + r, x1, y1 - r,
            x1 - r, y1, x0 + r, y1, x0, y1 - r, x0, y0 + r,
        ]
        canvas.create_polygon(
            points, smooth=True, splinesteps=24,
            fill="#FDFAF4", outline="#D6C6B2", width=1, tags="bubble")
        canvas.create_text(
            WIDTH // 2, y0 + box_h // 2, text=text,
            font=("PingFang SC", 12), fill="#3A2C22",
            width=box_w - pad * 2, justify="center", tags="bubble")
        canvas.tag_raise("bubble")

    # ------------------------------------------------------------ 交互
    def _bind(self):
        for widget in (self.root,):
            widget.bind("<ButtonPress-1>", self._press)
            widget.bind("<B1-Motion>", self._drag)
            widget.bind("<ButtonRelease-1>", self._release)
            widget.bind("<Button-3>", self._menu)
            widget.bind("<Double-Button-1>", lambda e: self.open_main())

    def _press(self, event):
        self.press = (event.x_root, event.y_root,
                      self.root.winfo_x(), self.root.winfo_y())

    def _hop_offset(self) -> int:
        """被摸 / 陪玩之后的小跳：起跳、落下、落地轻弹一下。

        hop_scale 让陪玩跳得比摸摸明显一些，不然两个动作看起来一模一样。
        """
        if not self.happy_start:
            return 0
        duration = HOP_MS / 1000.0 * self.hop_scale
        height = HOP_HEIGHT * self.hop_scale
        t = time.time() - self.happy_start
        if t < 0 or t > duration:
            return 0
        u = t / duration
        if u < 0.33:
            return int(round(height * (1 - (1 - u / 0.33) ** 2)))
        if u < 0.66:
            k = (u - 0.33) / 0.33
            return int(round(height * (1 - k * k)))
        return int(round(1.5 * self.hop_scale * math.sin(math.pi * (u - 0.66) / 0.34)))

    def _drag(self, event):
        if not self.press:
            return
        px, py, wx, wy = self.press
        nx = wx + (event.x_root - px)
        ny = wy + (event.y_root - py)
        self.root.geometry(f"{WIDTH}x{HEIGHT}+{int(nx)}+{int(ny)}")
        self._render(force=True)

    def _release(self, event):
        if not self.press:
            return
        px, py, wx, wy = self.press
        moved = abs(event.x_root - px) + abs(event.y_root - py)
        self.press = None
        if moved > 4:
            self._remember_position()
        else:
            self.pat()

    def _remember_position(self):
        x, y = self.root.winfo_x(), self.root.winfo_y()
        try:
            self.client.post("pet/move", {"x": x, "y": y})
        except Exception as exc:
            log(f"remember position failed: {exc!r}")

    def say(self, text: str):
        if not text:
            return
        quiet = (self.state.get("quiet") or {}).get("active")
        if quiet:
            return
        self.bubble_text = text
        self.bubble_until = time.time() + BUBBLE_MS / 1000.0
        self._render()

    def pat(self):
        try:
            result = self.client.post("pet/pat")
            self.say(result.get("line") or "这里很暖和。")
        except Exception as exc:
            log(f"pat failed: {exc!r}")
        self.hop_scale = 1.0             # 摸摸：轻轻一下就够
        self.happy_start = time.time()
        self._render()

    def play(self):
        try:
            result = self.client.post("pet/play")
            self.say(result.get("line") or "跑了一圈。")
        except Exception as exc:
            log(f"play failed: {exc!r}")
        # 陪玩跳得更高、更久，和摸摸区分开
        self.hop_scale = 2.6
        self.happy_start = time.time()
        # 以前这里漏了 _render()：陪玩和摸摸看起来一模一样，
        # 就是因为陪玩之后画面根本没重绘（没有小跳、也没有新的姿势）。
        self._render()

    # ------------------------------------------------------------ 随手记
    def add_todo(self):
        """右键 → 新增待办：开个小输入框，存完在气泡里回一句。"""
        self._quick_input("新增待办", "写一件要做什么，回车保存",
                          lambda text: self._save_todo(text))

    def add_note(self):
        """右键 → 新增便签：多行输入，随手记几句。"""
        self._quick_input("新增便签", "想到什么就先记下来",
                          lambda text: self._save_note(text), multiline=True)

    def _quick_input(self, title, hint, submit, multiline=False):
        self.close_menu()
        from core.quick_input import QuickInput

        def wrapped(text):
            try:
                submit(text)
                return True
            except Exception as exc:
                log(f"quick input failed: {exc!r}")
                self.say("没存上，等下再试一次。")
                return False

        x, y = self._menu_position or (self.root.winfo_x(), self.root.winfo_y())
        self.quick = QuickInput(self.root, title, hint, wrapped,
                                self.state.get("theme", "light"),
                                self.state.get("font", "yahei"),
                                multiline=multiline)
        self.quick.show(x, y)

    def _save_todo(self, text):
        result = self.client.post("todo/add", {"text": text, "priority": 2})
        ok = (result or {}).get("ok")
        self.say("记下了，在待办里。" if ok else "这条没存上。")
        self._render()

    def _save_note(self, text):
        body = text.strip()
        title = body.splitlines()[0][:18] if body else "随手记"
        result = self.client.post("note/add",
                                  {"title": title, "body": body, "color": "yellow",
                                   "quick": True})
        ok = (result or {}).get("ok")
        self.say("便签存好了。" if ok else "这条没存上。")
        self._render()

    def toggle_sleep(self):
        self.sleeping = not self.sleeping
        self.pose = "sleep" if self.sleeping else "awake"
        try:
            self.client.post("pet/sleep")
        except Exception:
            pass
        self._render()

    def open_main(self):
        try:
            self.client.post("open_main")
        except Exception:
            pass

    def release_top(self):
        self.stay_on_top = False
        try:
            self.root.attributes("-topmost", False)
            self.client.post("settings/set", {"key": "pet_stay_on_top", "value": False})
        except Exception:
            pass
        self.say("好，我不抢在最前面了。")

    def hide_self(self):
        try:
            self.client.post("pet/hide")
        except Exception:
            pass
        self.quit()

    def quit_all(self):
        try:
            self.client.post("quit")
        except Exception:
            pass
        self.quit()

    def _menu(self, event):
        self.close_menu()
        self._menu_position = (event.x_root, event.y_root)
        self._load_state()
        from core.companion_menu import CompanionMenu
        name = self.state.get("name") or "团子"
        rows = [
            # 单击本来就是摸摸，右键菜单不再重复列一遍。
            ("新增待办", self.add_todo),
            ("新增便签", self.add_note),
            None,
            ("陪它玩一下", self.play),
            ("轻轻叫醒" if self.sleeping else "睡一会儿", self.toggle_sleep),
            None,
            ("不挡住我的窗口", self.release_top),
            ("暂时收起", self.hide_self),
            None,
            ("打开大肥猫", self.open_main),
            ("退出大肥猫", self.quit_all),
        ]
        self.menu = CompanionMenu(self.root, name, "正在睡觉" if self.sleeping else "在这里陪你", rows,
                                  self.state.get("theme", "light"), self.state.get("font", "yahei"))
        self.menu.show(*self._menu_position)

    def close_menu(self):
        if self.menu is not None:
            try:
                self.menu.destroy()
            except tk.TclError:
                pass
            self.menu = None

    # ------------------------------------------------------------ 状态
    def _load_state(self):
        try:
            data = self.client.get("pet/state")
            if not data:
                return
            self.state.update(data)
            self.species = data.get("species") or "cat"
            self.sleeping = bool(data.get("sleeping"))
            self.pose = "sleep" if self.sleeping else "awake"
            self.stay_on_top = bool(data.get("stay_on_top", True))
            try:
                self.root.attributes("-topmost", self.stay_on_top)
            except Exception:
                pass
        except Exception as exc:
            log(f"load state failed: {exc!r}")

    def _place(self):
        pos = (self.state or {}).get("pos") or {}
        x, y = pos.get("x"), pos.get("y")
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if x is None or y is None:
            x = sw - WIDTH - 60
            y = sh - HEIGHT - 90
        x = max(0, min(int(x), max(0, sw - WIDTH)))
        y = max(0, min(int(y), max(0, sh - HEIGHT - 48)))
        self.root.geometry(f"{WIDTH}x{HEIGHT}+{x}+{y}")

    def _schedule_idle(self):
        return time.time() + (IDLE_MIN_MS + random.randint(0, IDLE_RANGE_MS)) / 1000.0

    def _tick(self):
        if not self.alive:
            return
        now = time.time()
        if self.bubble_text and now >= self.bubble_until:
            self.bubble_text = ""
            self._render()
        if now >= self.next_idle:
            self.next_idle = self._schedule_idle()
            quiet = (self.state.get("quiet") or {}).get("active")
            if not quiet and self.state.get("bubbles", True) and not self.sleeping:
                try:
                    line = (self.client.get("pet/say") or {}).get("line")
                    if line:
                        self.say(line)
                except Exception:
                    pass
        hop = self._hop_offset()
        if self.species == "cat":
            self._render()
        quiet = (self.state.get("quiet") or {}).get("active")
        if self.species != "cat" or quiet:
            delay = TICK_IDLE_MS
        elif self.sleeping and not hop:
            delay = TICK_SLEEP_MS
        else:
            delay = TICK_AWAKE_MS
        self.root.after(delay, self._tick)

    def _slow(self):
        if not self.alive:
            return
        try:
            data = self.client.get("pet/state")
            if data:
                before_species = self.species
                before_pose = self.pose
                self.state.update(data)
                self.species = data.get("species") or self.species
                self.sleeping = bool(data.get("sleeping"))
                self.pose = "sleep" if self.sleeping else "awake"
                quiet = bool((data.get("quiet") or {}).get("active"))
                stay = data.get("stay_on_top")
                if stay is not None and bool(stay) != self.stay_on_top:
                    self.stay_on_top = bool(stay)
                    self.root.attributes("-topmost", self.stay_on_top)
                if (before_species, before_pose) != (self.species, self.pose):
                    self._render()
        except Exception:
            pass
        self.root.after(5000, self._slow)

    def quit(self):
        self.alive = False
        try:
            self._remember_position()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self):
        self.root.mainloop()


def acquire_pet_mutex(origin: str):
    """同一份本地服务只允许有一只桌宠。

    主界面、调试用的 --serve、以及重复启动都可能各拉一只宠物进程，
    屏幕上就会叠出两只猫。Windows 用命名互斥体、POSIX 用 flock，
    第二个宠物进程拿不到锁就直接退出，不会画出多余的窗口。
    """
    import hashlib

    digest = hashlib.md5(origin.encode("utf-8")).hexdigest()[:16]
    if not IS_WINDOWS:
        # POSIX：锁文件放在数据目录，进程退出锁自动释放（不用手工清理）
        try:
            import fcntl
        except ImportError:
            return True
        try:
            from core import config

            lock_dir = config.data_dir()
            lock_dir.mkdir(parents=True, exist_ok=True)
            handle = open(lock_dir / f"pet-{digest}.lock", "a+")
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                handle.close()
                log(f"another pet already owns {origin}; exiting")
                return False
            # 句柄必须留着：关掉文件等于释放锁
            acquire_pet_mutex._handle = handle
            return True
        except Exception as exc:
            log(f"pet lock failed: {exc!r}")
            return True
    try:
        name = f"Local\\DaFeiMaoPet_{digest}"
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
        kernel32.CreateMutexW.restype = wt.HANDLE
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            log(f"another pet already owns {origin}; exiting")
            return False
        return True
    except Exception:
        return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="大肥猫桌宠")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--no-pet", action="store_true")
    parser.add_argument("--ready-file", default="")
    args = parser.parse_args(argv)

    enable_dpi()
    if IS_WINDOWS:
        try:
            # tk 的 after() 默认只有 15.6ms 精度，30fps 会抖；把定时器精度调到 1ms
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:
            pass
    if not acquire_pet_mutex(args.origin):
        return 0
    client = Client(args.origin, args.token)
    try:
        window = PetWindow(client)
        if args.ready_file:
            Path(args.ready_file).write_text(json.dumps({
                "pid": os.getpid(), "drawn": True, "renderer": "Windows GDI+",
                "x": window.root.winfo_x(), "y": window.root.winfo_y(),
            }), encoding="utf-8")
    except Exception:
        log("pet window failed:\n" + traceback.format_exc())
        return 1
    try:
        window.run()
    except Exception:
        log("pet loop crashed:\n" + traceback.format_exc())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
