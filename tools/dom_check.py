"""用 WebView2 里真实渲染的 DOM 验证「提醒卡 / 安静 / 首页状态」。

做法：pywebview 打开真实 index.html，用 evaluate_js 读回 DOM，
不依赖看截图猜。用法：python -X utf8 tools/dom_check.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app_v2  # noqa: E402

READ_JS = """
JSON.stringify({
  state: document.body.dataset.state,
  host: document.body.dataset.host || '',
  toasts: [...document.querySelectorAll('#reminder-toasts .reminder-card')].map(c => ({
     kicker: (c.querySelector('.toast-kicker')||{}).textContent,
     title: (c.querySelector('h3')||{}).textContent,
     quiet: c.classList.contains('quiet-hold')
  })),
  quietChip: (document.querySelector('#quiet-chip-text')||{}).textContent,
  actionsDisabled: {
     hide: document.querySelector('#act-hide').disabled,
     top: document.querySelector('#act-top').disabled,
  },
  tasks: [...document.querySelectorAll('#ov-task-list .task-text')].map(n => n.textContent),
})
"""


def main() -> int:
    home = ROOT / ".probe_dom_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    seed = ROOT / ".probe_reminder_seed.json"
    if seed.exists():
        shutil.copy2(seed, home / "data.json")
    os.environ["DAIFEIMAO_HOME"] = str(home)
    os.environ["DAIFEIMAO_NO_PET"] = "1"

    import webview

    runtime = app_v2.Runtime()
    runtime.start_server()
    result = {}
    window = webview.create_window("大肥猫 · DOM 自检", runtime.page_url(),
                                   width=1216, height=819, background_color="#EEF4FB")

    def run():
        try:
            time.sleep(2.6)
            result["先看到"] = json.loads(window.evaluate_js(READ_JS))
            # 点「安静一会儿」里的 30 分钟
            window.evaluate_js("document.querySelector('#quiet-chip').click(); true")
            time.sleep(0.4)
            window.evaluate_js("document.querySelector('[data-quiet=\\\"30m\\\"]').click(); true")
            time.sleep(1.2)
            result["安静后"] = json.loads(window.evaluate_js(READ_JS))
            # 恢复
            window.evaluate_js("document.querySelector('#quiet-chip').click(); true")
            time.sleep(0.4)
            window.evaluate_js("document.querySelector('[data-quiet=\\\"resume\\\"]').click(); true")
            time.sleep(1.2)
            result["恢复后"] = json.loads(window.evaluate_js(READ_JS))
        except Exception as exc:
            import traceback

            result["error"] = traceback.format_exc()
        finally:
            try:
                window.destroy()
            except Exception:
                pass

    threading.Thread(target=run, daemon=True).start()
    webview.start(debug=False, private_mode=False)
    runtime.request_quit()
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0 if "error" not in result else 3


if __name__ == "__main__":
    sys.exit(main())
