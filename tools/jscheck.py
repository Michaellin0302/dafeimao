"""前端自检：JS 语法 + 调用与后端路由是否对得上 + 编码完整性。

- JS 语法用 `node --check`（开发机上有 Node；没有就跳过并说明）
- 路由检查：app.js 里每个 api('xxx') 都必须在 backend/api.py 里有对应路由，
  防止「按钮点了弹没有这个接口」这种死按钮。
- 编码：所有前端 / 后端源码必须是合法 UTF-8（防止 GBK 写坏中文）。

用法：python -X utf8 tools/jscheck.py
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SOURCE_FILES = [
    "v2_ui/app.js",
    "v2_ui/host.js",
    "v2_ui/index.html",
    "v2_ui/styles.css",
    "app_v2.py",
    "pet_app.py",
    "backend/actions.py",
    "backend/state.py",
    "backend/api.py",
    "core/store.py",
    "core/pet.py",
]


def check_encoding() -> list:
    problems = []
    for name in SOURCE_FILES:
        path = ROOT / name
        if not path.exists():
            problems.append(f"缺少文件：{name}")
            continue
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            problems.append(f"{name} 不是合法 UTF-8（大概率被 GBK 写坏了）：{exc}")
            continue
        if "\ufffd" in text:
            problems.append(f"{name} 里出现了替换字符 U+FFFD，说明有中文被写坏了")
    return problems


def check_js_syntax() -> list:
    node = shutil.which("node")
    if not node:
        print("（没有 Node，跳过语法检查；执行级检查由 tools/webview_check.py 负责）")
        return []
    problems = []
    for name in ("v2_ui/app.js",):
        proc = subprocess.run([node, "--check", str(ROOT / name)],
                              capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            problems.append(f"{name} 语法错误：\n{proc.stderr.strip()[:800]}")
    return problems


def check_routes() -> list:
    api_py = (ROOT / "backend/api.py").read_text(encoding="utf-8")
    routes = set(re.findall(r'\("(?:GET|POST)", "([a-z_/]+)"\)', api_py))
    app_js = (ROOT / "v2_ui/app.js").read_text(encoding="utf-8")
    pet_py = (ROOT / "pet_app.py").read_text(encoding="utf-8")
    problems = []
    # 主界面：api('x') / api("x") 直接调用
    used = set(re.findall(r"\bapi\(['\"]([a-z_/]+)['\"]", app_js))
    # 桌宠：client.post('x') / client.get("x")
    pet_used = set(re.findall(r"client\.(?:post|get)\(['\"]([a-z_/]+)['\"]", pet_py))
    for action in sorted(used | pet_used):
        if action not in routes:
            problems.append(f"调用了不存在的接口：'{action}'")
    for action in sorted(routes - used - pet_used):
        print(f"（提示）后端接口没被主界面/桌宠用到：{action}")
    return problems


def check_host_bridge() -> list:
    """窗口按钮必须走宿主桥，不能去调不存在的 HTTP 接口。"""
    problems = []
    app_js = (ROOT / "v2_ui/app.js").read_text(encoding="utf-8")
    if "api('hide'" in app_js or "api('window/" in app_js:
        problems.append("app.js 里还有调用 api('hide'/'window/...')，这些应该走宿主桥 hostCall()")
    if "window.pywebview" not in app_js and "DaFeiMaoHost" not in app_js:
        problems.append("app.js 没有检测 pywebview 宿主")
    host_js = (ROOT / "v2_ui/host.js").read_text(encoding="utf-8")
    if "window.pywebview" not in host_js:
        problems.append("host.js 没有对接 pywebview")
    index_html = (ROOT / "v2_ui/index.html").read_text(encoding="utf-8")
    if "host.js" not in index_html:
        problems.append("index.html 没有引入 host.js")
    return problems


def main() -> int:
    problems = []
    problems += check_encoding()
    problems += check_js_syntax()
    problems += check_routes()
    problems += check_host_bridge()
    if problems:
        print("\n==== 前端自检失败 ====")
        for item in problems:
            print("X", item)
        return 1
    print("\nOK 前端自检通过：编码正常、JS 语法正确、所有 api() 都有后端路由、窗口按钮走宿主桥")
    return 0


if __name__ == "__main__":
    sys.exit(main())
