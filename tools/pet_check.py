"""桌宠自检：起本地服务 + 真实桌宠进程，检查窗口存在、位置记忆、交互接口。

用法：python -X utf8 tools/pet_check.py
会短暂弹出桌宠窗口（无主界面），属于正常现象。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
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


def main() -> int:
    home = ROOT / ".probe_pet_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, DAIFEIMAO_HOME=str(home), PYTHONUTF8="1",
               DAIFEIMAO_NO_PET="1", DAIFEIMAO_DEBUG="1")

    server = subprocess.Popen([sys.executable, "app_v2.py", "--serve", "--no-pet"],
                              cwd=str(ROOT), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pet = None
    try:
        info = None
        for _ in range(400):
            path = home / "server.debug.json"
            if path.exists():
                try:
                    info = json.loads(path.read_text(encoding="utf-8"))
                    break
                except Exception:
                    pass
            time.sleep(0.05)
        if not info:
            print("服务没有起来")
            return 1
        origin, token = info["origin"], info["token"]

        pet_env = dict(env, DAIFEIMAO_NO_PET="1")
        pet = subprocess.Popen([sys.executable, "pet_app.py", f"--origin={origin}", f"--token={token}"],
                               cwd=str(ROOT), env=pet_env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(3.0)
        alive = pet.poll() is None
        print("pet process alive:", alive)

        state = get(origin, token, "pet/state")
        print("pet state:", json.dumps(state, ensure_ascii=False))

        moved = post(origin, token, "pet/move", {"x": 310, "y": 240})
        print("pet/move:", json.dumps(moved, ensure_ascii=False))

        patted = post(origin, token, "pet/pat", {})
        print("pet/pat ok:", patted.get("ok"), "| line:", patted.get("line"))

        quiet = post(origin, token, "quiet", {"mode": "minutes", "minutes": 30})
        print("quiet active:", quiet.get("state", {}).get("quiet", {}).get("active"))
        say = get(origin, token, "pet/say")
        print("pet/say during quiet:", json.dumps(say, ensure_ascii=False))
        post(origin, token, "quiet", {"mode": "resume"})

        open_main = post(origin, token, "open_main", {})
        print("open_main:", json.dumps(open_main, ensure_ascii=False))

        if not alive:
            out, err = pet.communicate(timeout=5)
            print("PET STDOUT:", out[-1500:])
            print("PET STDERR:", err[-1500:])

        time.sleep(0.5)
        if pet.poll() is not None:
            out, err = pet.communicate(timeout=5)
            print("pet exited rc:", pet.returncode)
            print("PET STDOUT:", out[-1500:])
            print("PET STDERR:", err[-1500:])
            return 3

        ok = alive and moved.get("ok") and patted.get("ok") and say.get("quiet") is True
        print("RESULT:", "OK" if ok else "FAIL")
        return 0 if ok else 4
    finally:
        for proc in (pet, server):
            if proc is None:
                continue
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        log = home / "error.log"
        if log.exists():
            print("---- error.log ----")
            print(log.read_text(encoding="utf-8")[-1500:])


if __name__ == "__main__":
    sys.exit(main())
