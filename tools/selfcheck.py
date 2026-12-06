"""大肥猫 V2 一键自检：把验收标准逐条跑一遍，输出通过/未通过。

用法（在 大肥猫/ 目录下）：
    python -X utf8 tools/selfcheck.py            # 不打开窗口的快速检查
    python -X utf8 tools/selfcheck.py --with-ui  # 再跑真实 WebView2 窗口（会弹窗）

对应 10_UI_DIRECTION.md「V2.0 范围 · Must」和 05_ARCHITECTURE.md「测试」。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def run(title: str, args: list, timeout: int = 300, gap: float = 0.0):
    if gap:
        # WebView2 的窗口类检查连着跑会互相抢实例（Main window failed to start），
        # 每次开窗前留一点空档，让上一个进程彻底退出。
        time.sleep(gap)
    started = time.time()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               DAIFEIMAO_NO_PET="1")
    proc = subprocess.run([PY, "-X", "utf8"] + args, cwd=str(ROOT), env=env,
                          capture_output=True, text=True, timeout=timeout)
    seconds = round(time.time() - started, 1)
    ok = proc.returncode == 0
    print(f"[{'OK ' if ok else 'FAIL'}] {title}  ({seconds}s)")
    if not ok:
        tail = (proc.stdout or "")[-2500:]
        err = (proc.stderr or "")[-1500:]
        if tail:
            print(tail)
        if err:
            print(err)
    return ok, proc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-ui", action="store_true", help="包含真实窗口检查（会弹窗）")
    args = parser.parse_args()

    results = []
    print("==== 大肥猫 V2 自检 ====\n")

    for pattern, name in (
        ("test_core.py", "逻辑测试（倒计时/待办/提醒/迁移）"),
        ("test_v2.py", "V2 回归测试（数据状态/动作/提醒/文案/API）"),
    ):
        results.append(run(name, ["-m", "unittest", "discover", "-s", "tests", "-p", pattern]))

    results.append(run("前端自检（编码 / node --check / 路由 / 宿主桥）", ["tools/jscheck.py"]))
    results.append(run("提醒卡行为（到点 / 安静暂存 / 恢复 / 稍后 / 完成）", ["tools/reminder_check.py"]))
    results.append(run("桌宠独立进程（位置记忆 / 安静 / 交互）", ["tools/pet_check.py"]))

    if args.with_ui:
        # 这几个会开真实 WebView2 窗口，彼此之间留空档，避免抢实例
        results.append(run("真实 WebView2 窗口（五页无 JS 错误）",
                           ["tools/webview_check.py", "--page", "overview"], gap=2.0))
        results.append(run("主界面按钮（小结/安静/Teams/先放这里）",
                           ["tools/click_check.py"], gap=2.0))
        results.append(run("本轮 UI 修复（便笺粉彩 / 心情卡 / Teams 页 / 先放这里）",
                           ["tools/ui_fixes_check.py"], gap=2.0))
        results.append(run("启动性能（可点击 < 2s）",
                           ["tools/perf_check.py", "--runs", "2"], gap=2.0))

    passed = sum(1 for ok, _ in results if ok)
    total = len(results)
    print(f"\n==== {passed}/{total} 组通过 ====")
    if passed != total:
        print("未通过的组见上面输出；不要在这些没修好之前宣称完成。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
