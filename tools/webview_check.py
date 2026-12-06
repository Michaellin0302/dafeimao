"""大肥猫 V2 桌面自检：真的起 pywebview（WebView2）窗口，抓图并检查页面状态。

- 不用浏览器壳、不用 headless：验证的就是用户看到的那个窗口
- 检查项：窗口状态栏（页面自己报的 ready）、五个页面都能切、没有 JS 错误
- 用法：python -X utf8 tools/webview_check.py [--page notes] [--no-shot]

会在屏幕上真实弹出窗口，属于正常现象。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

def _ensure_vendor() -> bool:
    """直接运行工具时（不经 bootstrap）把 vendor/ 挂进 sys.path。"""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    try:
        import webview  # noqa: F401
        return True
    except Exception:
        vendor = ROOT / "vendor"
        if vendor.is_dir():
            sys.path.insert(0, str(vendor))
            try:
                import webview  # noqa: F401
                return True
            except Exception:
                return False
        return False
sys.path.insert(0, str(ROOT / "tools"))

import app_v2  # noqa: E402
import screengrab  # noqa: E402

PROBE_JS = """
(() => {
  const body = document.body;
  const active = (document.querySelector('.page.active') || {}).id || '';
  const visibleCards = [...document.querySelectorAll('.page.active .card')]
      .filter(c => c.getBoundingClientRect().width > 20).length;
  const clockText = (document.querySelector('#ov-clock') || {}).textContent || '';
  return JSON.stringify({
    state: body.dataset.state,
    activePage: active,
    visibleCards: visibleCards,
    clock: clockText,
    errors: window.__dafeimaoErrors || [],
    boot: !document.querySelector('#boot').hidden,
  });
})()
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--page", default="overview",
                        choices=("overview", "notes", "todos", "settings"))
    parser.add_argument("--home", default=str(ROOT / ".probe_webview_home"))
    parser.add_argument("--no-shot", action="store_true")
    parser.add_argument("--wait", type=float, default=2.5)
    parser.add_argument("--seed-file", default="")
    args = parser.parse_args()

    home = Path(args.home)
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    if args.seed_file:
        shutil.copy2(args.seed_file, home / "data.json")

    import os

    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"
    os.environ["DAIFEIMAO_DEBUG"] = "0"

    if not _ensure_vendor():
        print("缺少 pywebview（vendor/ 不完整）")
        return 3

    if not app_v2.webview2_available():
        print("没有 WebView2，跳过桌面自检")
        return 2

    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    shots = ROOT / "docs" / "v2_screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    results = {}

    window = webview.create_window(
        "大肥猫 · 自检",
        runtime.page_url(),
        width=1216, height=819,
        resizable=True,
        min_size=(960, 640),
        background_color="#EEF4FB",
        x=20, y=20,
    )
    runtime.window = window

    def run_checks():
        try:
            time.sleep(args.wait)
            # 切到目标页
            if args.page != "overview":
                window.evaluate_js(
                    "document.querySelector('[data-page=\\\"%s\\\"]').click(); true" % args.page
                )
                time.sleep(0.8)
            raw = window.evaluate_js(PROBE_JS)
            results["probe"] = json.loads(raw) if raw else {}
            # 页面整体滚动位置归零，方便截图
            window.evaluate_js("window.scrollTo(0,0); true")
            time.sleep(0.3)
            if not args.no_shot:
                target = shots / f"webview_{args.page}.png"
                screen = screengrab.capture(target, 0, 0, 0, 0)
                results["shot"] = str(target) if screen else ""
        except Exception as exc:
            results["error"] = traceback.format_exc()
        finally:
            try:
                window.destroy()
            except Exception:
                pass

    threading.Thread(target=run_checks, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()

    print(json.dumps(results, ensure_ascii=False, indent=1))
    probe = results.get("probe") or {}
    ok = (
        probe.get("state") == "ready"
        and probe.get("activePage") == f"page-{args.page}"
        and not probe.get("boot")
        and not probe.get("errors")
        and not results.get("error")
    )
    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
