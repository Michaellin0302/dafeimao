"""主界面按钮自检：用真实 WebView2 点那些「窗口动作」和页内按钮。

检查：置顶开关、更多菜单、小结（用户主动打开）、安静、先放这里、写便签
用法：python -X utf8 tools/click_check.py
"""
from __future__ import annotations

import json
import os
import shutil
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


def main() -> int:
    home = ROOT / ".probe_click_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    if not _ensure_vendor():
        print("缺少 pywebview（vendor/ 不完整）")
        return 3
    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    results = {}
    window = webview.create_window("大肥猫 · 按钮自检", runtime.page_url(),
                                   width=1216, height=819, background_color="#EEF4FB")

    # 和正式启动一样暴露宿主桥，否则「置顶 / 收起」这类按钮会正确地显示为不支持
    class Bridge:
        def bridge_state(self):
            return {"ok": True, "host": "webview2"}

        def hide(self):
            return {"ok": True, "message": "收起来了。"}

        def show(self):
            return {"ok": True}

        def topmost(self, on):
            return {"ok": True}

        def quit(self):
            return {"ok": True}

        def minimize(self):
            return {"ok": True}

        def pet_toggle(self):
            return {"ok": True, "visible": False}

    window.expose(Bridge().bridge_state, Bridge().hide, Bridge().show,
                  Bridge().topmost, Bridge().quit, Bridge().minimize, Bridge().pet_toggle)

    def run():
        def js(code):
            return window.evaluate_js(code)

        try:
            time.sleep(2.6)
            # 1) 宿主桥就绪
            results["host"] = js("document.body.dataset.host || ''")
            # 2) 先放这里 → 就地展开，不跳页；存下后回到概览
            js("document.querySelector('#ov-quick').click(); true")
            time.sleep(0.5)
            results["quick"] = json.loads(js(
                "JSON.stringify({page:(document.querySelector('.page.active')||{}).id,"
                "panel:!document.querySelector('#quick-capture').hidden})"))
            js("document.querySelector('#quick-input').value='随手记一句'; true")
            js("document.querySelector('#quick-save').click(); true")
            time.sleep(1.0)
            results["quick_saved"] = json.loads(js(
                "JSON.stringify({page:(document.querySelector('.page.active')||{}).id,"
                "panel:!document.querySelector('#quick-capture').hidden})"))
            # 3) 写张便笺按钮（这个才应该切到便笺页）
            js("document.querySelector('#ov-write').click(); true")
            time.sleep(0.5)
            results["write"] = json.loads(js("JSON.stringify({page:(document.querySelector('.page.active')||{}).id})"))
            js("document.querySelector('[data-page=\\\"overview\\\"]').click(); true")
            # 4) 更多菜单 → 今日小结（只有点了才出现）
            results["summary_hidden_before"] = json.loads(js(
                "JSON.stringify(document.querySelector('#summary-modal').hidden)"))
            js("document.querySelector('#act-more').click(); true")
            time.sleep(0.3)
            js("document.querySelector('[data-more=\\\"summary\\\"]').click(); true")
            time.sleep(0.4)
            results["summary_shown"] = json.loads(js(
                "JSON.stringify({hidden:document.querySelector('#summary-modal').hidden,"
                "title:document.querySelector('#summary-title').textContent})"))
            js("document.querySelector('#summary-stay').click(); true")
            time.sleep(0.3)
            results["summary_closed"] = json.loads(js(
                "JSON.stringify(document.querySelector('#summary-modal').hidden)"))
            # 5) 安静一会儿 → 侧栏显示安静中
            js("document.querySelector('#quiet-chip').click(); true")
            time.sleep(0.3)
            js("document.querySelector('[data-quiet=\\\"30m\\\"]').click(); true")
            time.sleep(0.8)
            results["quiet"] = json.loads(js(
                "JSON.stringify({chip:document.querySelector('#quiet-chip-text').textContent,"
                "inline:!document.querySelector('#ov-quiet').hidden})"))
            js("document.querySelector('#quiet-chip').click(); true")
            time.sleep(0.3)
            js("document.querySelector('[data-quiet=\\\"resume\\\"]').click(); true")
            time.sleep(0.6)
            results["errors"] = json.loads(js("JSON.stringify(window.__dafeimaoErrors || [])"))
        finally:
            try:
                window.destroy()
            except Exception:
                pass

    threading.Thread(target=run, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()

    print(json.dumps(results, ensure_ascii=False, indent=1))
    checks = [
        ("宿主桥已连接", results.get("host") == "webview2"),
        ("先放这里就地展开", (results.get("quick") or {}).get("page") == "page-overview"
         and (results.get("quick") or {}).get("panel") is True),
        ("先放这里存下后收起", (results.get("quick_saved") or {}).get("panel") is False),
        ("写张便笺能切页", (results.get("write") or {}).get("page") == "page-notes"),
        ("小结默认不弹", results.get("summary_hidden_before") is True),
        ("小结点了才出现", (results.get("summary_shown") or {}).get("hidden") is False),
        ("小结能关", results.get("summary_closed") is True),
        ("安静一会儿生效", "安静中" in ((results.get("quiet") or {}).get("chip") or "")),
        ("没有 JS 错误", not results.get("errors")),
    ]
    print("\n==== 结论 ====")
    for name, ok in checks:
        print(("OK  " if ok else "X   ") + name)
    return 0 if all(ok for _, ok in checks) else 3


if __name__ == "__main__":
    sys.exit(main())
