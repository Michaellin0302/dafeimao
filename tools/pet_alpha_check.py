"""桌宠透明实测：在多种纯色背景上检查逐像素透明与边缘质量。

对照 INTEGRATION_CN.md §7：
    不能用奶油底截图掩盖问题；要在白 / 深绿 / 灰 / 彩色背景上分别看边缘。

做法：
    在固定坐标创建纯色对照窗口，把桌宠放在它上面，抓同一块区域，
    检查四角是否透出对照色、本体是否正常、以及本体边缘是否干净。

用法：python -X utf8 tools/pet_alpha_check.py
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

from PIL import Image, ImageDraw, ImageGrab

ROOT = Path(__file__).resolve().parent.parent
X, Y = 420, 300
W, H = 240, 250

# (名称, RGB)
BACKDROPS = [
    ("white", (255, 255, 255)),
    ("darkgreen", (24, 48, 32)),
    ("gray", (128, 128, 128)),
    ("magenta", (255, 0, 255)),
]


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


def near(a, b, tol=26):
    return all(abs(a[i] - b[i]) <= tol for i in range(3))


def main() -> int:
    enable_dpi()
    home = ROOT / ".probe_alpha_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, DAIFEIMAO_HOME=str(home), PYTHONUTF8="1",
               DAIFEIMAO_DEBUG="1")

    seed = {
        "schema": 3,
        "settings": {
            "theme": "light", "pet_visible": True, "pet_stay_on_top": True,
            "pet_pos": {"x": X, "y": Y},
            "companion": {"visible": True, "species": "cat",
                          "looks": {"cat": "cream", "dog": "oatmeal"},
                          "size": "standard", "edge": "keep"},
            "pet_bubbles": False,
        },
        "pet": {"name": "团子", "hidden": False},
        "notes": [], "todos": [],
    }
    (home / "data.json").write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")

    server = subprocess.Popen([sys.executable, "app_v2.py", "--serve", "--no-pet"],
                              cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pet = None
    backdrops = []
    results = []
    try:
        info = None
        for _ in range(500):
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

        # 单个对照窗口，逐轮换底色（多个 tk.Tk() 同时存在时只有最后一个能正常显示）
        backdrop_win = tk.Tk()
        backdrop_win.overrideredirect(True)
        backdrop_win.geometry(f"{W}x{H}+{X}+{Y}")
        backdrop_win.configure(bg="#%02X%02X%02X" % BACKDROPS[0][1])
        backdrop_win.update()
        time.sleep(0.4)

        pet = subprocess.Popen([sys.executable, "pet_app.py",
                                f'--origin={info["origin"]}', f'--token={info["token"]}'],
                               cwd=str(ROOT), env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(4.0)

        out_dir = ROOT / "docs" / "art"
        out_dir.mkdir(parents=True, exist_ok=True)
        tiles = []
        for name, rgb in BACKDROPS:
            backdrop_win.configure(bg="#%02X%02X%02X" % rgb)
            backdrop_win.lift()
            backdrop_win.update()
            time.sleep(0.55)
            shot = ImageGrab.grab(bbox=(X, Y, X + W, Y + H)).convert("RGB")
            shot.save(out_dir / f"pet_bg_{name}.png")
            tiles.append((name, shot))

            px = shot.load()
            corners = [px[2, 2], px[W - 3, 2], px[2, H - 3], px[W - 3, H - 3]]
            corner_ok = all(near(c, rgb) for c in corners)
            solid = sum(1 for yy in range(H) for xx in range(W)
                        if not near(px[xx, yy], rgb))
            ratio = solid / (W * H)
            body_ok = 0.12 < ratio < 0.70
            results.append((name, corner_ok, body_ok, round(ratio, 3), corners[0]))
            print(f"{name:10} 四角={corners[0]} 透明={'OK' if corner_ok else 'FAIL'} "
                  f"本体占比={ratio:.2f} {'OK' if body_ok else 'FAIL'}")

        # 拼一张对照图
        comp = Image.new("RGB", (W * len(tiles) + 12 * (len(tiles) - 1), H + 24),
                         (245, 243, 238))
        draw = ImageDraw.Draw(comp)
        for index, (name, tile) in enumerate(tiles):
            comp.paste(tile, (index * (W + 12), 22))
            draw.text((index * (W + 12) + 4, 5), name, fill=(40, 32, 24))
        comp.save(out_dir / "pet_alpha_check.png")
        print("\n对照图 →", out_dir / "pet_alpha_check.png")

        ok = all(c and b for _n, c, b, _r, _p in results)
        print("\n==== 结论 ====", "全部通过" if ok else "有失败项")
        return 0 if ok else 3
    finally:
        if pet:
            pet.terminate()
        try:
            backdrop_win.destroy()
        except Exception:
            pass
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
