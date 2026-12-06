"""页面截图：用 PrintWindow 抓 WebView2 客户区，不依赖桌面抢焦点。

之前用屏幕抓取会被别的窗口挡住 / 被屏幕边缘裁掉；这里改成
让 Windows 把窗口画进位图（PrintWindow + RENDERFULLCONTENT）。

用法：python -X utf8 tools/shot_pages.py
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app_v2  # noqa: E402

WIN_W, WIN_H = 1200, 780

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
PW_CLIENTONLY = 1
PW_RENDERFULLCONTENT = 2
DIB_RGB_COLORS = 0


class BIH(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class BI(ctypes.Structure):
    _fields_ = [("bmiHeader", BIH), ("bmiColors", wt.DWORD * 3)]


def find_window(title: str):
    result = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if buf.value == title:
            result.append((hwnd, cls.value))
        return True

    user32.EnumWindows(cb, 0)
    if not result:
        return None
    for hwnd, cls in result:
        if cls.startswith("Chrome_WidgetWin_1"):
            return hwnd
    return result[0][0]


def client_size(hwnd):
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def capture(hwnd, w, h, target=None):
    """抓窗口客户区。给了 target 就直接写 PNG（Tk 的 PhotoImage 必须在 Tk 存活时写）。"""
    hdc = user32.GetWindowDC(hwnd)
    if not hdc:
        return None
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, PW_CLIENTONLY | PW_RENDERFULLCONTENT)

    info = BI()
    info.bmiHeader.biSize = ctypes.sizeof(BIH)
    info.bmiHeader.biWidth = w
    info.bmiHeader.biHeight = -h
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(info), DIB_RGB_COLORS)

    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)

    data = buf.raw
    nonblack = sum(1 for i in range(0, len(data), 4) if data[i] or data[i + 1] or data[i + 2])
    if nonblack < (w * h) // 10:
        return None

    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        rgb = bytearray(w * h * 3)
        rgb[0::3] = data[2::4]
        rgb[1::3] = data[1::4]
        rgb[2::3] = data[0::4]
        ppm = f"P6\n{w} {h}\n255\n".encode() + bytes(rgb)
        img = tk.PhotoImage(data=ppm, format="PPM")
        if target is not None:
            img.write(str(target), format="png")   # 必须在这里写，Tk 一销毁就失效
            return target
        return img
    finally:
        root.destroy()


def seed(path: Path):
    data = {
        "schema": 4, "settings": {"theme": "light", "pet_visible": False},
        "notes": [], "todos": [],
        "pet": {"name": "团子", "skin": "cream"},
    }
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    home = ROOT / ".probe_shotpages"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    seed_file = os.environ.get("DAIFEIMAO_SEED_FILE", "")
    if seed_file and Path(seed_file).exists():
        shutil.copy2(seed_file, home / "data.json")
        print("using external seed:", seed_file)
    else:
        seed(home / "data.json")
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    out = ROOT / "docs" / "art"
    out.mkdir(parents=True, exist_ok=True)
    results = {}

    window = webview.create_window("大肥猫截图", runtime.page_url(),
                                   width=WIN_W, height=WIN_H, x=60, y=40,
                                   background_color="#EEF4FB")

    def run():
        def js(code):
            return window.evaluate_js(code)

        deadline = time.time() + 25
        while time.time() < deadline:
            try:
                if js("document.body.dataset.state || ''") in ("ready", "empty"):
                    break
            except Exception:
                pass
            time.sleep(0.2)
        time.sleep(1.0)

        hwnd = find_window("大肥猫截图")
        if not hwnd:
            print("没找到窗口")
            results["_error"] = "no window"
            window.destroy()
            return
        w, h = client_size(hwnd)
        print(f"client {w}x{h}")

        for page in ("overview", "notes", "settings"):
            js(f"document.querySelector('[data-page=\\\"{page}\\\"]').click(); true")
            time.sleep(1.5)
            try:
                target = out / f"ui_{page}_v2.png"
                done = capture(hwnd, w, h, target)
            except Exception as exc:
                print("capture error:", exc)
                done = None
            if done:
                results[page] = str(done)
                print("OK  ", page, done)
            else:
                results[page] = ""
                print("FAIL", page, "(PrintWindow returned black)")
        try:
            window.destroy()
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()
    missing = [k for k, v in results.items() if not v]
    print("missing:", missing if missing else "none")
    return 0 if not missing else 3


if __name__ == "__main__":
    # 硬超时：抓图偶发会卡在 WebView2 的渲染锁上，卡住就直接退出，不要挂死会话
    import threading as _th
    _watchdog = _th.Timer(90, lambda: os._exit(9))
    _watchdog.daemon = True
    _watchdog.start()
    code = main()
    _watchdog.cancel()
    sys.exit(code)
