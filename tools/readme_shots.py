"""为 GitHub 首页生成真实界面截图（R11）。

要求（对应交付说明）：
- 用最终程序截图，不用旧版界面或概念插画。
- 用示例数据，不含用户姓名、公司路径、真实便笺内容。
- 输出 PNG，宽度 1200，存进仓库 docs/readme/。

做法：真 WebView2 窗口 + PrintWindow 抓客户区，再按 1200 宽缩放。
抓不到就明确报错，不生成假图。

用法：python -X utf8 tools/readme_shots.py
"""
from __future__ import annotations

import os
import shutil
import sys
import threading
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import app_v2  # noqa: E402
from shot_pages import capture, client_size, find_window  # noqa: E402

WIN_W, WIN_H = 1200, 900
OUT = ROOT / "docs" / "readme"
TITLE = "大肥猫-首页截图"
PAGES = ["overview", "notes", "todos", "settings"]
# 页面 → 输出文件名（现在四个页面都直接用页面名，保留映射方便以后改名）
PAGE_OUT = {}


def seed(path: Path):
    """示例数据：内容普通、不含任何真实个人信息。"""
    now = time.time()

    data = {
        "schema": 4,
        "settings": {
            "theme": "light",
            "pet_visible": False,
            "work_start": "09:30", "work_end": "18:30",
            "morning_start": "09:30", "morning_end": "12:00",
            "lunch_start": "12:00", "lunch_end": "13:30",
            "afternoon_start": "13:30", "afternoon_end": "18:30",
            "daily_mood": {"day": time.strftime("%Y-%m-%d"), "value": "calm"},
        },
        "notes": [
            {"id": "n1", "title": "周五复盘", "color": "sage",
             "body": "这周做完的事：\n1. 把季度表格整理好\n2. 跟设计确认了下个版本的方案\n3. 记了几条下次可以改进的地方",
             "created": now - 7200, "updated": now - 3600},
            {"id": "n2", "title": "想买的东西", "color": "butter",
             "body": "台灯、一双舒服的拖鞋。\n不着急，看到合适的再说。",
             "created": now - 86400, "updated": now - 86400},
            {"id": "n3", "title": "读书笔记", "color": "lilac",
             "body": "「慢一点也没关系，重点是别停下来。」",
             "created": now - 172800, "updated": now - 172800},
        ],
        "todos": [
            {"id": "t1", "text": "把周报写完，发给组长", "done": False, "priority": 2,
             "due": time.strftime("%Y-%m-%d"), "created": now - 7200, "order": 0,
             "remind_at": None, "reminded": False},
            {"id": "t2", "text": "下午三点和小林对一下需求", "done": False, "priority": 1,
             "due": time.strftime("%Y-%m-%d"), "created": now - 7000, "order": 1,
             "remind_at": None, "reminded": False},
            {"id": "t3", "text": "把打印机里的纸补上", "done": False, "priority": 0,
             "due": "", "created": now - 6000, "order": 2,
             "remind_at": None, "reminded": False},
            {"id": "t4", "text": "回一下上周的邮件", "done": True, "priority": 1,
             "due": "", "created": now - 5000, "order": 3,
             "remind_at": None, "reminded": False},
        ],
        "pet": {"name": "团子", "hidden": False},
    }
    path.write_text(__import__("json").dumps(data, ensure_ascii=False), encoding="utf-8")


def save_scaled(src: Path, target: Path, width: int = 1200):
    with Image.open(src) as im:
        im = im.convert("RGB")
        if im.width > width:
            h = round(im.height * width / im.width)
            im = im.resize((width, h), Image.LANCZOS)
        target.parent.mkdir(parents=True, exist_ok=True)
        im.save(target, "PNG", optimize=True)
    print(f"  {target.name:26} {im.size[0]}x{im.size[1]}  {target.stat().st_size // 1024} KB")


def main() -> int:
    home = ROOT / ".probe_readme"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    seed(home / "data.json")
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    OUT.mkdir(parents=True, exist_ok=True)
    raw = OUT / "_raw"
    raw.mkdir(exist_ok=True)
    missing = []

    window = webview.create_window(TITLE, runtime.page_url(), width=WIN_W, height=WIN_H,
                                   x=60, y=40, background_color="#EEF4FB")

    def run():
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                if window.evaluate_js("document.body.dataset.state || ''") in ("ready", "empty"):
                    break
            except Exception:
                pass
            time.sleep(0.2)
        time.sleep(1.5)

        hwnd = find_window(TITLE)
        if not hwnd:
            print("找不到窗口")
            window.destroy()
            return
        w, h = client_size(hwnd)
        print(f"客户区 {w}x{h}")

        for page in PAGES:
            window.evaluate_js(f"window.__zjSetPage && window.__zjSetPage('{page}'); true")
            time.sleep(1.0)
            name = PAGE_OUT.get(page, page)
            shot = raw / f"{name}.png"
            ok = bool(capture(hwnd, w, h, shot))
            if not ok or not shot.exists():
                missing.append(page)
                print(f"  FAIL {page}")
                continue
            save_scaled(shot, OUT / f"{name}.png")
        window.destroy()

    threading.Thread(target=run, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()

    shutil.rmtree(raw, ignore_errors=True)
    print()
    if missing:
        print("缺：", missing)
        return 1
    print("全部截图完成 →", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
