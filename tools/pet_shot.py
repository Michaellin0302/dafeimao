"""抓一张桌宠窗口的截图（开发自检用）。"""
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
sys.path.insert(0, str(ROOT / "tools"))
import screengrab  # noqa: E402


def post(origin, token, action, body):
    request = urllib.request.Request(
        f"{origin}/api/{action}?token={token}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    home = ROOT / ".probe_petshot_home"
    shutil.rmtree(home, ignore_errors=True)
    time.sleep(0.3)
    home.mkdir(parents=True, exist_ok=True)
    # 固定一个靠屏幕中间偏左的位置，方便裁图
    (home / "data.json").write_text(json.dumps({"settings": {"pet_pos": {"x": 620, "y": 380}}}),
                                    encoding="utf-8") if False else None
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
        origin, token = info["origin"], info["token"]
        post(origin, token, "pet/move", {"x": 640, "y": 360})
        pet = subprocess.Popen([sys.executable, "pet_app.py", f"--origin={origin}", f"--token={token}"],
                               cwd=str(ROOT), env=env,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2.5)
        # 把桌宠窗口拉到最前（自检环境里有别的窗口可能盖住它）
        ps = (
            "Add-Type @'\n"
            "using System; using System.Runtime.InteropServices;\n"
            "public class ZJ { [DllImport(\"user32.dll\")] public static extern bool SetForegroundWindow(IntPtr h);\n"
            " [DllImport(\"user32.dll\")] public static extern IntPtr FindWindow(string c, string t);\n"
            " [DllImport(\"user32.dll\")] public static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f); }\n"
            "'@\n"
            "$h=[ZJ]::FindWindow($null, '团子')\n"
            "if ($h -ne [IntPtr]::Zero) { [ZJ]::SetWindowPos($h, [IntPtr](-1), 640, 360, 224, 252, 0x0040) | Out-Null }\n"
        )
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, timeout=20)
        time.sleep(0.6)
        # 摸一下，让它有气泡
        post(origin, token, "pet/pat", {})
        time.sleep(1.0)
        out = ROOT / "docs" / "v2_screenshots" / "pet_window.png"
        ok = screengrab.capture(out, 620, 340, 280, 280)
        print("captured:", ok, out)
    finally:
        for proc in (pet, server):
            if proc:
                proc.terminate()


if __name__ == "__main__":
    main()
