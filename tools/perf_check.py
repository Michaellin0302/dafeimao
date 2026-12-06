"""本地渲染性能自检：用 WebView2 量出「骨架出现」和「可点击」两个时间点。

不用浏览器壳，量的是 pywebview 真实窗口里的 performance 时间戳。
用法：python -X utf8 tools/perf_check.py [--runs 3]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import threading
import time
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

import app_v2  # noqa: E402

MARK_JS = """
JSON.stringify({
  boot: !document.querySelector('#boot').hidden,
  state: document.body.dataset.state,
  page: (document.querySelector('.page.active')||{}).id,
  nav: performance.timing.navigationStart > 0 ? Math.round(performance.now()) : -1,
  errors: window.__dafeimaoErrors || [],
})
"""


def one_run(index: int) -> dict:
    if not _ensure_vendor():
        print("缺少 pywebview（vendor/ 不完整）")
        return 3
    import webview

    home = ROOT / f".probe_perf_{index}"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.2)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    marks = {}
    process_start = time.time()
    runtime = app_v2.Runtime()
    runtime.start_server()
    marks["server_ready"] = round((time.time() - process_start) * 1000)
    window = webview.create_window("大肥猫 · 性能", runtime.page_url(),
                                   width=1216, height=819, background_color="#EEF4FB")
    marks["window_object"] = round((time.time() - process_start) * 1000)

    def poll():
        try:
            deadline = time.time() + 25
            last = {}
            while time.time() < deadline:
                try:
                    raw = window.evaluate_js(MARK_JS)
                except Exception:
                    time.sleep(0.05)
                    continue
                if not raw:
                    time.sleep(0.05)
                    continue
                try:
                    last = json.loads(raw)
                except Exception:
                    time.sleep(0.05)
                    continue
                if last.get("state") in ("ready", "empty") and not last.get("boot"):
                    marks["clickable"] = round((time.time() - process_start) * 1000)
                    marks["redraw_ms"] = last.get("nav")
                    break
                time.sleep(0.05)
            marks["errors"] = last.get("errors") or []
            # 数据好了以后切一次页，确认真的能点
            window.evaluate_js("document.querySelector('[data-page=\\\"todos\\\"]').click(); true")
            time.sleep(0.25)
            raw = window.evaluate_js(MARK_JS)
            marks["click_page"] = json.loads(raw)["page"] if raw else ""
        finally:
            try:
                window.destroy()
            except Exception:
                pass

    threading.Thread(target=poll, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()
    return marks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args()

    runs = []
    for index in range(args.runs):
        marks = one_run(index)
        print(json.dumps(marks, ensure_ascii=False))
        runs.append(marks)
        time.sleep(0.5)

    clickable = [r.get("clickable", 99999) for r in runs if r.get("clickable")]
    if not clickable:
        print("RESULT: FAIL（没等到可点击）")
        return 3
    best = min(clickable)
    median = statistics.median(clickable)
    worst = max(clickable)
    blanks = [r for r in runs if r.get("click_page") != "page-todos"]
    errors = [e for r in runs for e in (r.get("errors") or [])]
    redraw = [r.get("redraw_ms") for r in runs if r.get("redraw_ms")]
    print(f"\n页面可点击：最好 {best} ms / 中位 {median} ms / 最差 {worst} ms（目标 <2000 ms）")
    if redraw:
        print(f"其中页面重绘耗时：中位 {statistics.median(redraw)} ms（page_nav 与 clickable 之差）")
    ok = median < 2000 and not blanks and not errors
    if blanks:
        print("X 有几次点击后页面没切过去")
    if errors:
        print("X JS 错误：", errors)
    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())
