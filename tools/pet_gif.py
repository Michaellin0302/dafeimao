"""抓团子（猫）的耳朵/尾巴动作，生成 README 用的短动图。

做法：真进程 + 真分层窗口，按固定位置截图区域，逐帧合成 GIF。
不伪造动作：抓到什么就输出什么；抓不到就报错退出。

用法：python -X utf8 tools/pet_gif.py
产物：docs/readme/cat-motion.gif
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageGrab

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "readme" / "cat-motion.gif"
PET_X, PET_Y = 320, 320
PET_W, PET_H = 240, 250
MARGIN = 34   # 四周留白，别让猫贴着画面边缘
FPS = 12
SECONDS = 8.5
GIF_W = 210


def enable_dpi():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def main() -> int:
    enable_dpi()
    home = ROOT / ".probe_petgif"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    seed = {
        "schema": 3,
        "settings": {
            "theme": "light", "pet_visible": True, "pet_stay_on_top": True,
            "pet_pos": {"x": PET_X, "y": PET_Y},
            "companion": {"visible": True, "species": "cat",
                          "looks": {"cat": "cream", "dog": "oatmeal"},
                          "size": "standard", "edge": "keep"},
            "pet_bubbles": False,
        },
        "pet": {"name": "团子", "hidden": False},
        "notes": [], "todos": [],
    }
    (home / "data.json").write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")

    env = dict(os.environ, DAIFEIMAO_HOME=str(home), PYTHONUTF8="1", DAIFEIMAO_DEBUG="1")
    server = subprocess.Popen([sys.executable, "app_v2.py", "--serve", "--no-pet"],
                              cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pet = None
    backdrop = None
    try:
        info = None
        for _ in range(600):
            p = home / "server.debug.json"
            if p.exists():
                try:
                    info = json.loads(p.read_text(encoding="utf-8"))
                    break
                except Exception:
                    pass
            time.sleep(0.05)
        if not info:
            print("服务没起来")
            return 1

        pet = subprocess.Popen([sys.executable, "pet_app.py",
                                f'--origin={info["origin"]}', f'--token={info["token"]}'],
                               cwd=str(ROOT), env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # 等窗口出现并稳定
        time.sleep(3.0)

        # 从接口读桌宠真实位置：窗口位置可能被夹进屏幕范围，不能假设等于种子值
        real_x, real_y = PET_X, PET_Y
        try:
            import urllib.request
            url = f"{info['origin']}/api/pet/state?token={info['token']}"
            with urllib.request.urlopen(url, timeout=5) as resp:
                st = json.loads(resp.read().decode("utf-8"))
            pos = (st or {}).get("pos") or {}
            if pos.get("x") is not None:
                real_x, real_y = int(pos["x"]), int(pos["y"])
        except Exception as exc:
            print("读不到桌宠位置，按种子值抓:", exc)
        print(f"桌宠位置 {real_x},{real_y}")

        # 放一块纯色底板在团子背后：抓到的是干净桌面效果，不会混进别人窗口的内容。
        backdrop = tk.Tk()
        backdrop.overrideredirect(True)
        bx, by = real_x - MARGIN, real_y - MARGIN
        bw, bh = PET_W + MARGIN * 2, PET_H + MARGIN * 2
        backdrop.geometry(f"{bw}x{bh}+{bx}+{by}")
        backdrop.configure(bg="#E9F1F8")
        backdrop.update()
        time.sleep(0.8)

        frames = []
        total = int(FPS * SECONDS)
        interval = 1.0 / FPS
        nxt = time.perf_counter()
        for i in range(total):
            backdrop.update()
            shot = ImageGrab.grab(bbox=(bx, by, bx + bw, by + bh)).convert("RGB")
            frames.append(shot)
            nxt += interval
            delay = nxt - time.perf_counter()
            if delay > 0:
                time.sleep(delay)

        # 检查是否真的抓到了团子（不是纯色背景）
        def ink(img):
            px = img.load()
            base = px[2, 2]
            w, h = img.size
            return sum(1 for y in range(0, h, 6) for x in range(0, w, 6)
                       if max(abs(px[x, y][c] - base[c]) for c in range(3)) > 12)

        sample = ink(frames[len(frames) // 2])
        print(f"抓到 {len(frames)} 帧，中间帧与背景不同的采样点 {sample} 个")
        if sample < 40:
            print("看起来没抓到团子窗口，放弃生成动图")
            return 1

        OUT.parent.mkdir(parents=True, exist_ok=True)
        height = round(frames[0].height * GIF_W / frames[0].width)
        small = [f.resize((GIF_W, height), Image.LANCZOS) for f in frames]
        palette = small[0].quantize(colors=128, method=Image.MEDIANCUT)
        small = [f.quantize(palette=palette, dither=Image.NONE) for f in small]
        small[0].save(OUT, save_all=True, append_images=small[1:],
                      duration=int(1000 / FPS), loop=0, optimize=True)
        size_kb = OUT.stat().st_size // 1024
        print(f"动图 → {OUT}  {GIF_W}x{height}  {len(small)} 帧  {size_kb} KB")
        return 0
    finally:
        try:
            backdrop.destroy()
        except Exception:
            pass
        if pet:
            pet.terminate()
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
