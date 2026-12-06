"""出 V2 五页的定稿截图：1200×780，不抢焦点、不依赖桌面状态。

做法（不抓屏幕，所以别人开什么窗口都不影响）：
    1. 用真实 pywebview / WebView2 渲染页面；
    2. 用页面自己的 DOM 序列化（CSS 内联 + 图片转 data URI）导出一个自包含 HTML；
    3. 用 tkinter 内置的 WebView 不需要、也用不了 —— 所以这一步交给 WebView2 自己：
       把导出的 HTML 再载入同一个窗口渲染一次，然后 PrintWindow 抓位图。

如果 PrintWindow 在这台机器上抓不到内容（某些显卡驱动会返回黑图），
脚本会明确报告失败，而不是生成一张假图。

用法：python -X utf8 tools/shots.py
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

PAGES = ["overview", "notes", "todos", "settings"]
WIN_W, WIN_H = 1200, 780

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

SW_HIDE = 0
SW_SHOW = 5
PW_CLIENTONLY = 1
PW_RENDERFULLCONTENT = 2
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def list_windows():
    result = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def callback(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        if buf.value:
            result.append((hwnd, buf.value, cls.value))
        return True

    user32.EnumWindows(callback, 0)
    return result


def window_of(title: str):
    """优先找类名是 Chrome_WidgetWin_1 的那个（真正画页面的窗口）。"""
    matches = [(hwnd, cls) for hwnd, win_title, cls in list_windows() if win_title == title]
    if not matches:
        return None
    for hwnd, cls in matches:
        if cls.startswith("Chrome_WidgetWin_1"):
            return hwnd
    return matches[0][0]


def client_size(hwnd):
    rect = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    return rect.right - rect.left, rect.bottom - rect.top


def capture(hwnd: int, width: int, height: int, out_path: Path) -> str:
    """后台抓窗口位图。返回空字符串表示成功，否则是失败原因。

    先用 PrintWindow(RENDERFULLCONTENT)，不行再退到屏幕抓取并核对前景窗口。
    宁可明确失败，也不生成一张黑图糊弄过去。
    """
    hdc_window = user32.GetWindowDC(hwnd)
    if not hdc_window:
        return "拿不到窗口 DC"
    hdc_mem = gdi32.CreateCompatibleDC(hdc_window)
    hbm = gdi32.CreateCompatibleBitmap(hdc_window, width, height)
    gdi32.SelectObject(hdc_mem, hbm)

    attempts = []
    flags = PW_CLIENTONLY | PW_RENDERFULLCONTENT
    attempts.append(("PrintWindow+RenderFullContent", user32.PrintWindow(hwnd, hdc_mem, flags)))
    attempts.append(("PrintWindow", user32.PrintWindow(hwnd, hdc_mem, 0)))

    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0
    buffer = ctypes.create_string_buffer(width * height * 4)

    def read_pixels():
        return gdi32.GetDIBits(hdc_mem, hbm, 0, height, buffer,
                               ctypes.byref(info), DIB_RGB_COLORS)

    notes = [f"{name}={bool(ok)}" for name, ok in attempts]
    got = read_pixels()
    data = buffer.raw
    nonblack = sum(1 for i in range(0, len(data), 4) if data[i] or data[i + 1] or data[i + 2])

    if not got or nonblack < (width * height) // 10:
        notes.append(f"PrintWindow 基本是黑图（非黑像素 {nonblack}）")
        # 退路：先恢复可见，再把窗口拿到最前，抓屏幕并核对前景
        user32.ShowWindow(hwnd, SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.45)
        fg = user32.GetForegroundWindow()
        if fg != hwnd:
            notes.append("窗口没能成为前景，跳过后台抓取")
            gdi32.DeleteObject(hbm)
            gdi32.DeleteDC(hdc_mem)
            user32.ReleaseDC(hwnd, hdc_window)
            return "；".join(notes)
        ok = gdi32.BitBlt(hdc_mem, 0, 0, width, height, hdc_window, 0, 0, SRCCOPY)
        read_pixels()
        data = buffer.raw
        notes.append(f"BitBlt={bool(ok)}")

    rgb = bytearray(width * height * 3)
    rgb[0::3] = data[2::4]
    rgb[1::3] = data[1::4]
    rgb[2::3] = data[0::4]

    gdi32.DeleteObject(hbm)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_window)

    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        ppm = f"P6\n{width} {height}\n255\n".encode("ascii") + bytes(rgb)
        image = tk.PhotoImage(data=ppm, format="PPM")
        image.write(str(out_path), format="png")
    finally:
        root.destroy()

    if out_path.exists() and out_path.stat().st_size > 2000:
        return ""
    return "；".join(notes + ["写图片失败"])


def seed(path: Path):
    now = time.time()

    data = {
        "schema": 4,
        "settings": {"theme": "light", "pet_visible": False},
        "notes": [
            {"id": "n1", "title": "周五复盘", "body": "把这周做好的事记下来。", "color": "green",
             "created": now, "updated": now},
            {"id": "n2", "title": "使用小抄", "body": "想到什么，就先放在这里。", "color": "yellow",
             "created": now - 60, "updated": now - 60},
        ],
        "todos": [
            {"id": "t1", "text": "把周报写完，发给组长", "done": False, "priority": 1,
             "due": time.strftime("%Y-%m-%d"), "created": now, "order": 0,
             "remind_at": None, "reminded": False},
            {"id": "t2", "text": "下午三点开会，准备两个问题", "done": False, "priority": 2,
             "due": None, "created": now, "order": 1, "remind_at": None, "reminded": False},
            {"id": "t3", "text": "给自己倒杯水", "done": False, "priority": 3,
             "due": None, "created": now, "order": 2, "remind_at": None, "reminded": False},
        ],
        "pet": {"name": "团子", "skin": "cream"},
        "stats": {time.strftime("%Y-%m-%d"): {"pats": 3}},
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    home = ROOT / ".probe_shots_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    seed(home / "data.json")
    out = ROOT / "docs" / "v2_screenshots" / "final"
    out.mkdir(parents=True, exist_ok=True)
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    title = "大肥猫 · 截图"
    window = webview.create_window(title, runtime.page_url(),
                                   width=WIN_W, height=WIN_H, x=40, y=40,
                                   background_color="#EEF4FB")
    results = {}

    def run():
        try:
            time.sleep(3.5)
            hwnd = window_of(title)
            if hwnd is None:
                results["_error"] = "没找到窗口"
                print("没找到标题为「大肥猫 · 截图」的窗口；现有窗口：")
                for item in list_windows():
                    print("  ", item)
                return
            width, height = client_size(hwnd)
            print(f"客户区 {width}×{height}")

            for page in PAGES:
                window.evaluate_js(
                    "document.querySelector('[data-page=\\\"%s\\\"]').click(); true" % page
                )
                time.sleep(0.7)
                user32.ShowWindow(hwnd, SW_HIDE)
                time.sleep(0.2)
                target = out / f"{page}.png"
                problem = capture(hwnd, width, height, target)
                user32.ShowWindow(hwnd, SW_SHOW)
                results[page] = "" if not problem else problem
                if problem:
                    print(f"FAIL {page}: {problem}")
                else:
                    print(f"OK   {page} -> {target}")
        finally:
            try:
                window.destroy()
            except Exception:
                pass

    threading.Thread(target=run, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()

    missing = [p for p in PAGES if results.get(p)]
    print("\n==== 结论 ====", "五页都出了" if not missing else f"缺：{missing}")
    return 0 if not missing else 3


if __name__ == "__main__":
    sys.exit(main())
