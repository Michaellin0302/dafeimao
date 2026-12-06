"""提醒卡自检：提醒到点、安静模式暂存、恢复后补提醒、稍后/完成。

全程只走 HTTP 接口，不打开窗口。
用法：python -X utf8 tools/reminder_check.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def post(origin, token, action, body):
    request = urllib.request.Request(
        f"{origin}/api/{action}?token={token}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def get(origin, token, action):
    with urllib.request.urlopen(f"{origin}/api/{action}?token={token}", timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_server(home, proc, timeout=25):
    deadline = time.time() + timeout
    path = home / "server.debug.json"
    while time.time() < deadline:
        if proc.poll() is not None:
            return None
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
        time.sleep(0.05)
    return None


def main() -> int:
    home = ROOT / ".probe_reminder_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, DAIFEIMAO_HOME=str(home), PYTHONUTF8="1",
               DAIFEIMAO_NO_PET="1", DAIFEIMAO_DEBUG="1")
    server = subprocess.Popen([sys.executable, "app_v2.py", "--serve", "--no-pet"],
                              cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    results = []
    try:
        info = wait_server(home, server)
        if not info:
            print("服务没有起来")
            return 1
        origin, token = info["origin"], info["token"]

        # 造三条「马上就到点」的提醒：直接写数据文件再让服务重新读不现实，
        # 所以用接口建档，然后把 remind_at 改到过去（模拟电脑睡了一觉）。
        for index in range(3):
            res = post(origin, token, "todo/add", {
                "text": f"到点的事 {index + 1}",
                "remind_time": (datetime.now() + timedelta(minutes=2)).strftime("%H:%M"),
            })
            if not res.get("ok"):
                print("add failed:", res)
                return 2

        state = get(origin, token, "state")
        print("提醒条数:", len(state["todos"]), "| due:", len(state["reminders"]["due"]))

        # 把提醒时间拨到过去，再重启服务读同一个数据文件（真实场景：重启后补提醒）
        data_path = home / "data.json"
        raw = json.loads(data_path.read_text(encoding="utf-8"))
        past = (datetime.now() - timedelta(minutes=25)).strftime("%Y-%m-%d %H:%M")
        for todo in raw["todos"]:
            todo["remind_at"] = past
            todo["reminded"] = False
        data_path.write_text(json.dumps(raw, ensure_ascii=False, indent=1), encoding="utf-8")
        server.terminate()
        server.wait(timeout=5)
        # 等旧实例的调试文件被清掉，避免读到上一个端口
        debug_path = home / "server.debug.json"
        debug_path.unlink(missing_ok=True)
        time.sleep(0.3)
        server = subprocess.Popen([sys.executable, "app_v2.py", "--serve", "--no-pet"],
                                  cwd=str(ROOT), env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        info = wait_server(home, server)
        if not info:
            print("第二次启动失败")
            return 4
        origin, token = info["origin"], info["token"]

        state = get(origin, token, "state")
        due = state["reminders"]["due"]
        print("拨到过去后 due:", len(due), [r["text"] for r in due])
        results.append(("到点会出现在 due 里", len(due) == 3))

        # 安静模式：due 清空，pending 保留（不丢）
        post(origin, token, "quiet", {"mode": "minutes", "minutes": 30})
        state = get(origin, token, "state")
        print("安静中 due:", len(state["reminders"]["due"]), "| pending:", len(state["reminders"]["pending"]),
              "| quiet_held:", state["reminders"]["quiet_held"])
        results.append(("安静时 due 为空", len(state["reminders"]["due"]) == 0))
        results.append(("安静时 pending 保留", len(state["reminders"]["pending"]) == 3))

        # 恢复：全部回来
        post(origin, token, "quiet", {"mode": "resume"})
        state = get(origin, token, "state")
        print("恢复后 due:", len(state["reminders"]["due"]))
        results.append(("恢复后提醒回来", len(state["reminders"]["due"]) == 3))

        # 稍后 10 分钟
        target = state["reminders"]["due"][0]
        post(origin, token, "todo/snooze", {"id": target["id"], "minutes": 10})
        state = get(origin, token, "state")
        still = [r for r in state["reminders"]["due"] if r["id"] == target["id"]]
        print("稍后 10 分钟后仍在 due?", bool(still))
        results.append(("稍后 10 分钟会把提醒推到以后", not still))

        # 完成：从 due 里消失
        second = state["reminders"]["due"][0]
        post(origin, token, "todo/toggle", {"id": second["id"]})
        state = get(origin, token, "state")
        print("完成后 due:", len(state["reminders"]["due"]))
        results.append(("完成后不再提醒", all(r["id"] != second["id"] for r in state["reminders"]["due"])))

        # 关闭提醒卡：只标记已提醒，不改待办
        third = state["reminders"]["due"][0]
        post(origin, token, "todo/dismiss", {"id": third["id"]})
        state = get(origin, token, "state")
        todo = next(t for t in state["todos"] if t["id"] == third["id"])
        print("关闭后 still open?", not todo["done"], "| due:", len(state["reminders"]["due"]))
        results.append(("关闭提醒卡不改待办状态", not todo["done"]))
        results.append(("关闭后不再弹这张卡", all(r["id"] != third["id"] for r in state["reminders"]["due"])))

        problems = [name for name, ok in results if not ok]
        print("\n==== 结论 ====")
        for name, ok in results:
            print(("OK  " if ok else "X   ") + name)
        return 0 if not problems else 3
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()


if __name__ == "__main__":
    sys.exit(main())
