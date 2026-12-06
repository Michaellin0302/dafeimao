"""右上角按钮命中测试：看每个页面上「置顶 / 隐藏 / 更多」是否真的能点到。

用户反馈：除了概览，其他页面右上角按钮点不动，而且按钮和页面自己的链接叠在一起。

做法：真实 WebView2 窗口里切页，对每个按钮中心做 elementFromPoint，
       返回实际命中的元素；命中不是按钮本身就说明被盖住了。

用法：python -X utf8 tools/head_check.py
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

import app_v2  # noqa: E402

CHECK_JS = r"""
(() => {
  const ids = ['act-top', 'act-hide', 'act-more'];
  const out = {};
  for (const id of ids) {
    const el = document.getElementById(id);
    if (!el) { out[id] = {missing: true}; continue; }
    const r = el.getBoundingClientRect();
    const cx = Math.round(r.left + r.width / 2);
    const cy = Math.round(r.top + r.height / 2);
    const hit = document.elementFromPoint(cx, cy);
    out[id] = {
      rect: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)],
      hit: hit ? (hit.tagName + '#' + (hit.id || '') + '.' + (hit.className || '')).slice(0, 70) : null,
      ok: hit === el || (hit && el.contains(hit)),
      visible: r.width > 0 && r.height > 0,
    };
  }
  // 页面自己的动作区（返回顶部 / 去设置 …）位置，用于判断是否重叠
  const act = document.querySelector('.page.active .page-actions');
  const actRect = act ? act.getBoundingClientRect() : null;
  return JSON.stringify({
    state: document.body.dataset.state,
    page: (document.querySelector('.page.active') || {}).id || '',
    buttons: out,
    pageActions: actRect ? [Math.round(actRect.left), Math.round(actRect.top),
                            Math.round(actRect.width), Math.round(actRect.height)] : null,
    navTexts: [...document.querySelectorAll('.nav-item')].map(n => n.textContent.trim()),
  });
})()
"""


def main() -> int:
    home = ROOT / ".probe_head_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    window = webview.create_window("大肥猫-头部检查", runtime.page_url(),
                                   width=1200, height=780, x=60, y=40,
                                   background_color="#EEF4FB")
    problems = []

    def run():
        deadline = time.time() + 25
        while time.time() < deadline:
            try:
                if window.evaluate_js("document.body.dataset.state || ''") in ("ready", "empty"):
                    break
            except Exception:
                pass
            time.sleep(0.2)

        # 只测侧栏里的五页；都带 page-title，右上角动作条不该被页面内容盖住
        pages = ["overview", "notes", "todos", "settings"]

        for page in pages:
            switched = window.evaluate_js(
                f"(window.__zjSetPage && (window.__zjSetPage('{page}'), true)) || false")
            if not switched:
                selector = "document.querySelector('.nav-item[data-page=\"%s\"]')" % page
                window.evaluate_js(f"{selector} && {selector}.click(); true")
            time.sleep(0.6)
            raw = window.evaluate_js(CHECK_JS)
            info = json.loads(raw)
            if info["page"] != f"page-{page}":
                print(f"SKIP {page:18} 没能切到该页（当前 {info['page']}）")
                problems.append((page, ["switch-failed"], info))
                continue
            bad = [k for k, v in info["buttons"].items()
                   if not v.get("ok") or not v.get("visible")]
            status = "OK " if not bad else "BAD"
            print(f"{status} {info['page']:18} 按钮命中 "
                  f"{ {k: v.get('hit') for k, v in info['buttons'].items()} }")
            if bad:
                problems.append((page, bad, info))

        window.destroy()

    threading.Thread(target=run, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()

    print()
    if problems:
        print("==== 有问题的页面 ====")
        for page, bad, info in problems:
            print(f"  {page}: {bad}")
        return 3
    print("==== 全部页面右上角按钮都可点 ====")
    return 0


if __name__ == "__main__":
    sys.exit(main())
