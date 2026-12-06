"""UI 改动自检：真实 WebView2 里核对这一轮的 4 个修复。

1. 便笺颜色是柔和粉彩（不是刺眼的高饱和）
2. 概览不再有示意图，只剩真实状态行
3. 设置页能滚动到底
4. 「先放这里」是就地记录，不再跳到便笺页

用法：python -X utf8 tools/ui_fixes_check.py
"""
from __future__ import annotations

import json
import os
import re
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

PASTEL = {"#FBF3DC", "#E8F0FA", "#EAF2E7", "#FBEDEB", "#F1EDF8"}


def main() -> int:
    home = ROOT / ".probe_fixes_home"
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
    window = webview.create_window("大肥猫 · 修复自检", runtime.page_url(),
                                   width=1216, height=819, background_color="#EEF4FB")

    def run():
        def js(code):
            return window.evaluate_js(code)

        def wait_ready(timeout=25.0):
            """等页面真的渲染完（body[data-state] 变成 ready），别用固定 sleep 赌。"""
            deadline = time.time() + timeout
            while time.time() < deadline:
                try:
                    raw = js("document.body.dataset.state || ''")
                except Exception:
                    time.sleep(0.2)
                    continue
                if raw in ("ready", "empty"):
                    return True
                time.sleep(0.15)
            return False

        try:
            if not wait_ready():
                results["errors"] = ["页面一直没有进入 ready"]
                return
            # 1) 便笺粉彩
            js("document.querySelector('[data-page=\\\"notes\\\"]').click(); true")
            time.sleep(0.5)
            js("document.querySelector('#note-new') ? document.querySelector('#note-new').click() : 0; true")
            time.sleep(1.0)
            results["note_colors"] = json.loads(js("""
                JSON.stringify({
                  swatches: [...document.querySelectorAll('#note-colors .dot')]
                    .map(d => getComputedStyle(d).backgroundColor),
                  count: document.querySelectorAll('#note-colors .dot').length,
                  paper: getComputedStyle(document.querySelector('#note-editor')).getPropertyValue('--paper').trim()
                })
            """))
            results["note_selected"] = json.loads(js("""
                JSON.stringify({
                  editorVisible: !document.querySelector('#note-editor').hidden,
                  emptyVisible: !document.querySelector('#editor-empty').hidden,
                  activeItems: document.querySelectorAll('#notes-list .note-item.active').length,
                  totalItems: document.querySelectorAll('#notes-list .note-item').length,
                  title: document.querySelector('#note-title').value
                })
            """))
            # 2) 概览无示意图
            js("document.querySelector('[data-page=\\\"overview\\\"]').click(); true")
            time.sleep(0.4)
            results["overview"] = json.loads(js("""
                JSON.stringify({
                  miniPreview: document.querySelectorAll('#ov-preview, .mini-preview').length,
                  moodCard: !!document.querySelector('#page-overview .world-card'),
                  moodToggle: !!document.querySelector('#mood-toggle'),
                  moodOptions: document.querySelectorAll('#mood-options [data-mood]:not(.mood-clear)').length
                })
            """))
            # 3) 侧栏页面 + 设置页可滚动
            results["nav"] = json.loads(js("""
                JSON.stringify([...document.querySelectorAll('.nav-item')].map(n => n.dataset.page))
            """))
            js("document.querySelector('[data-page=\\\"settings\\\"]').click(); true")
            time.sleep(0.4)
            results["settings"] = json.loads(js("""
                (() => {
                  const page = document.querySelector('#page-settings');
                  const style = getComputedStyle(page);
                  const about = document.querySelector('.about-card');
                  page.scrollTop = 99999;
                  const after = page.scrollTop;
                  const aboutVisible = about ? about.getBoundingClientRect().bottom <= window.innerHeight + 4 : null;
                  return JSON.stringify({
                    overflowY: style.overflowY,
                    scrollable: page.scrollHeight > page.clientHeight,
                    scrolledBy: after,
                    aboutReachable: aboutVisible,
                    aboutVersion: (document.querySelector('#about-version')||{}).textContent
                  });
                })()
            """))
            js("document.querySelector('#page-settings').scrollTop = 0; true")
            # 4) 先放这里：就地记录
            js("document.querySelector('[data-page=\\\"overview\\\"]').click(); true")
            time.sleep(0.3)
            js("document.querySelector('#ov-quick').click(); true")
            time.sleep(0.3)
            results["quick_open"] = json.loads(js("""
                JSON.stringify({
                  panel: !document.querySelector('#quick-capture').hidden,
                  page: (document.querySelector('.page.active')||{}).id,
                  focused: document.activeElement && document.activeElement.id
                })
            """))
            js("document.querySelector('#quick-input').value = '临时想到的一句话'; true")
            js("document.querySelector('#quick-save').click(); true")
            time.sleep(1.2)
            results["quick_saved"] = json.loads(js("""
                JSON.stringify({
                  panel: !document.querySelector('#quick-capture').hidden,
                  page: (document.querySelector('.page.active')||{}).id,
                  toast: (document.querySelector('#toastbar-text')||{}).textContent
                })
            """))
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

    checks = []
    colors = results.get("note_colors") or {}
    # 浏览器给回来的可能是 "rgb(251, 243, 220)" 或 "rgb(251 243 220)"，统一成十六进制再比
    swatches = []
    for value in colors.get("swatches", []):
        numbers = [int(part) for part in re.findall(r"\d+", value)]
        if len(numbers) == 3:
            swatches.append("#{:02X}{:02X}{:02X}".format(*numbers))
    checks.append(("便笺 5 个粉彩色点", colors.get("count") == 5))
    checks.append(("色点颜色匹配粉彩表", bool(swatches) and all(s in PASTEL for s in swatches)))
    checks.append(("编辑器背景已染色", bool(colors.get("paper")) and colors.get("paper") != "var(--card)"))
    selected = results.get("note_selected") or {}
    checks.append(("有便笺时自动选中一张", selected.get("editorVisible") is True
                   and selected.get("emptyVisible") is False))
    checks.append(("列表里只有一项高亮", selected.get("activeItems") == 1))
    if swatches:
        print("色点实际值：", swatches)

    overview = results.get("overview") or {}
    checks.append(("概览不再有示意图", overview.get("miniPreview") == 0))
    checks.append(("概览右侧是心情卡", overview.get("moodCard") is True
                   and overview.get("moodToggle") is True))
    checks.append(("心情卡有 5 个表情可选", overview.get("moodOptions") == 5))

    settings = results.get("settings") or {}
    checks.append(("设置页可滚动", settings.get("scrollable") is True))
    checks.append(("滚到底能看到关于卡", settings.get("aboutReachable") is True))

    quick_open = results.get("quick_open") or {}
    quick_saved = results.get("quick_saved") or {}
    checks.append(("先放这里就地展开", quick_open.get("panel") is True))
    checks.append(("先放这里不跳页", quick_open.get("page") == "page-overview"))
    checks.append(("存下后收起", quick_saved.get("panel") is False))
    checks.append(("存下后仍在概览", quick_saved.get("page") == "page-overview"))
    checks.append(("没有 JS 错误", not results.get("errors")))

    print("\n==== 结论 ====")
    for name, ok in checks:
        print(("OK  " if ok else "X   ") + name)
    return 0 if all(ok for _, ok in checks) else 3


if __name__ == "__main__":
    sys.exit(main())
