"""大肥猫 V2：pywebview（WebView2）主界面 + 本地 HTTP API + 独立桌宠进程。

启动顺序（对应 05_ARCHITECTURE.md「启动流程」）：
    1. 先出窗口（pywebview + 本地 HTML 骨架），不等数据
    2. 后台起动本地 HTTP API，页面自己带 token 去拿 state
    3. 数据拿不到时页面显示「重试」，不会用空列表冒充正常数据

宿主：只支持 pywebview / WebView2，不用浏览器壳。
    没有 WebView2 时给出明确的本地提示，而不是偷偷换一个浏览器。

窗口语义（09_REVIEW_DECISIONS.md）：
    关窗口 / 点「隐藏」= 收起主界面，程序、提醒、桌宠继续跑；
    再点一次启动（或桌宠菜单「打开大肥猫」）= 唤起；
    「退出大肥猫」才真的退出。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    # 打包后 __file__ 在临时解包目录里；资源和静态文件都按 _MEIPASS 找
    from core.config import resource_root

    ROOT = resource_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 直接 `python app_v2.py` 时也要能用：bootstrap 才负责把 vendor/ 挂进 sys.path，
# 但 README 里也写了可以直接跑这个文件。这里兜一层，找不到 vendor 时静默跳过，
# 让 bootstrap 路径的报错保持原样。
#
# 只在 Windows 上挂 vendor/：那是给离线安装准备的快照，里面是
# `_cffi_backend.cp314-win_amd64.pyd`、pythonnet 这类 Windows 二进制。
# 在 macOS / Linux 上挂进去只会让 import 失败或加载到错误的实现，
# 那边应该用 pip 装的 pywebview。
_VENDOR = ROOT / "vendor"
if _VENDOR.is_dir() and os.name == "nt":
    try:
        import webview  # noqa: F401
    except Exception:
        sys.path.insert(0, str(_VENDOR))

from core import config, single  # noqa: E402
from core.single import _pid_alive  # noqa: E402
from core.store import Store  # noqa: E402
from backend.actions import Actions  # noqa: E402
from backend.api import LocalApiServer  # noqa: E402

MAIN_SIZE = (1200, 780)

# 浏览器内核默认拦掉一批「危险端口」，6000 就在其中。
# 本地服务如果落到这些端口，WebView2 会报 ERR_UNSAFE_PORT 直接白屏，所以要主动避开。
UNSAFE_PORTS = {
    1, 7, 9, 11, 13, 15, 17, 19, 20, 21, 22, 23, 25, 37, 42, 43, 53, 69, 77, 79, 87, 95,
    101, 102, 103, 104, 109, 110, 111, 113, 115, 117, 119, 123, 135, 137, 138, 139, 143,
    161, 179, 389, 427, 465, 512, 513, 514, 515, 526, 530, 531, 532, 540, 548, 554, 556,
    563, 587, 601, 636, 989, 990, 993, 995, 1719, 1720, 1723, 2049, 3659, 4045, 4190,
    5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6679, 6697, 10080,
}


def log(message: str):
    """只往数据目录的 error.log 写，不打扰用户。"""
    try:
        with open(config.log_file(), "a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}\n")
    except Exception:
        pass


def debug_server_file() -> Path:
    """调试用：把端口和 token 写到数据目录，方便自动截图 / 排查。只在 --debug 时写。"""
    return config.data_dir() / "server.debug.json"


def write_json_atomic(path: Path, payload) -> None:
    """调试文件一律原子写：别人读到的永远是完整文件，不会读到「刚建好、还没写完」的半截内容。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass


def webview2_available() -> bool:
    """WebView2 运行时：注册表里的 pv 值，或者 webview 打包目录。"""
    if os.name != "nt":
        return False
    try:
        import winreg

        keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
        ]
        for hive, sub in keys:
            try:
                with winreg.OpenKey(hive, sub) as key:
                    value, _ = winreg.QueryValueEx(key, "pv")
                    if value and str(value) not in ("0.0.0.0", ""):
                        return True
            except OSError:
                continue
    except Exception:
        pass
    try:
        import importlib.util

        spec = importlib.util.find_spec("webview")
        if spec and spec.origin:
            runtime = Path(spec.origin).parent / "lib" / "Microsoft.Web.WebView2.Core.dll"
            return runtime.exists()
    except Exception:
        pass
    return False


class Runtime:
    """把 Store / Actions / HTTP 串起来，并管主窗口和桌宠进程。"""

    def __init__(self, store_path=None):
        self.store = Store(store_path)
        self.actions = Actions(self.store)
        self.server = LocalApiServer(self.actions, host_api=self)
        self.url = ""
        self.window = None
        self.pet_process = None
        self.hidden = False
        self.quit_requested = False
        self.started_at = time.time()
        self._last_tick_save = 0.0     # 后台落盘节流（和 V1 的 8 秒节奏一致）
        self._ticker = None
        self._hide_check = None

    # 供 HTTP 层（桌宠 / 提醒窗）调用的宿主能力
    def quit(self):
        self.request_quit()
        return {"ok": True}

    # ------------------------------------------------------------ 起动
    def start_server(self) -> str:
        for _ in range(12):
            self.url = self.server.start()
            if self.server.port not in UNSAFE_PORTS:
                return self.url
            log(f"port {self.server.port} is blocked by WebView2; retrying")
            self.server.stop()
            self.server = LocalApiServer(self.actions, host_api=self)
        return self.url

    def page_url(self) -> str:
        return f"{self.url}/index.html?build=V2-R12#token={self.server.token}"

    def origin(self) -> str:
        return self.server.origin()

    def token(self) -> str:
        return self.server.token

    # ------------------------------------------------------------ 后台任务
    def ticker(self):
        """轻量后台任务：定时落盘。"""
        while not self.quit_requested:
            time.sleep(5)
            try:
                with self.server.lock:
                    # 桌宠状态跟着真实时间走：睡觉回精力、清醒时缓慢衰减，
                    # 旧存档里被喂食撑着但现在喂食已下线的低数值，会自己缓回来。
                    from core import pet as pet_core

                    delta = pet_core.decay(self.store.pet)
                    # 只有真变了才标脏；decay 内部 capped<3 时返回全 0，
                    # 每 5 秒无条件 mark_dirty + save 会把 data.json 和 data.bak
                    # 一直全量重写，纯属空转。
                    if any(abs(value) > 0 for key, value in delta.items()
                           if key in ("mood", "energy") and isinstance(value, (int, float))):
                        self.store.mark_dirty()
                    # 落盘节奏和 V1 对齐：攒够 8 秒再写，别每个 tick 都碰磁盘
                    if self.store.dirty and time.time() - self._last_tick_save >= 8:
                        self.store.save()
                        self._last_tick_save = time.time()
            except Exception as exc:  # 后台任务不能把主程序带崩
                log(f"ticker error: {exc!r}")

    def start_ticker(self):
        if self._ticker is None:
            self._ticker = threading.Thread(target=self.ticker, name="dafeimao-ticker", daemon=True)
            self._ticker.start()

    # ------------------------------------------------------------ 主窗口
    def show_main(self):
        self.hidden = False
        if self.window is None:
            return
        try:
            self.window.show()
            self.window.restore()
            self.window.on_top = bool(self.store.settings.get("always_on_top"))
        except Exception as exc:
            log(f"show_main failed: {exc!r}")

    def hide_main(self):
        self.hidden = True
        if self.window is None:
            return
        try:
            self.window.hide()
        except Exception as exc:
            log(f"hide_main failed: {exc!r}")

    def set_topmost(self, on: bool):
        if self.window is None:
            return
        try:
            self.window.on_top = bool(on)
        except Exception as exc:
            log(f"set_topmost failed: {exc!r}")

    def start_hide_watcher(self, guard):
        """再点一次「启动大肥猫」= 唤起已有窗口（而不是开第二个）。"""
        if guard is None or self._hide_check is not None:
            return

        def watch():
            while not self.quit_requested:
                time.sleep(1.2)
                try:
                    guard.heartbeat()
                    if guard.show_requested():
                        self.show_main()
                except Exception:
                    pass

        self._hide_check = threading.Thread(target=watch, name="dafeimao-revive", daemon=True)
        self._hide_check.start()

    def request_quit(self):
        self.quit_requested = True
        try:
            self.store.save(force=True)
        except Exception:
            pass
        self.stop_pet()
        self.server.stop()
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass

    # ------------------------------------------------------------ 桌宠
    def pet_command(self):
        # 用 --token=xxx 的等号写法：token 是 urlsafe 随机串，约有 1/60 的概率
        # 以 "-" 开头，分离写法会被 argparse 当成选项，导致宠物直接起不来。
        args = [f"--origin={self.origin()}", f"--token={self.token()}",
                f"--ready-file={self.store.path.parent / 'pet-runtime.json'}"]
        if getattr(sys, "frozen", False):
            # PyInstaller 打包后没有 Python 解释器，也没有 .py 文件：
            # 让 exe 自己以「桌宠模式」再起一个进程。
            return [sys.executable, "--pet-mode"] + args
        return [sys.executable, str(ROOT / "pet_app.py")] + args

    def kill_stale_pets(self):
        """清掉上一次残留的宠物进程（记录在 pet-runtime.json 里的 PID）。

        重复启动、调试用的 --serve、崩溃后都会留下孤儿宠物；不清掉的话
        屏幕上会同时出现两只猫。只认我们自己的记录，不扫系统进程。
        """
        runtime_file = self.store.path.parent / "pet-runtime.json"
        try:
            info = json.loads(runtime_file.read_text(encoding="utf-8"))
        except Exception:
            return
        pid = int(info.get("pid") or 0)
        if pid <= 0 or pid == os.getpid():
            return
        if not _pid_alive(pid):
            return
        try:
            os.kill(pid, 9)
            log(f"killed stale pet pid={pid} from {runtime_file.name}")
        except Exception as exc:
            log(f"kill stale pet pid={pid} failed: {exc!r}")

    def start_pet(self):
        if os.environ.get("DAIFEIMAO_NO_PET"):
            return
        if not self.store.settings.get("pet_visible", True) or self.store.pet.get("hidden"):
            return
        if self.pet_alive():
            return
        try:
            # 先清掉上一次残留的宠物，保证屏幕上只有一只
            self.kill_stale_pets()
            creation = 0x00000008 if os.name == "nt" else 0  # DETACHED_PROCESS
            (self.store.path.parent / "pet-runtime.json").unlink(missing_ok=True)
            error_path = self.store.path.parent / "pet-startup.log"
            with open(error_path, "a", encoding="utf-8") as errors:
                self.pet_process = subprocess.Popen(
                    self.pet_command(), cwd=str(ROOT), close_fds=True,
                    stdout=errors, stderr=errors,
                    creationflags=creation if os.name == "nt" else 0,
                )
            child = self.pet_process
            def watch_start():
                try:
                    code = child.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    return
                if code and self.pet_process is child and not self.quit_requested:
                    log(f"Pet exited during startup ({code}); see {error_path}")
                    if self.window:
                        log("Pet startup failed; status shown in sidebar. No modal browser alert.")
            threading.Thread(target=watch_start, daemon=True).start()
        except Exception as exc:
            log(f"pet start failed: {exc!r}")

    def stop_pet(self):
        if self.pet_process is None:
            return
        try:
            self.pet_process.terminate()
        except Exception:
            pass
        try:
            self.pet_process.wait(timeout=2)
        except Exception:
            pass
        self.pet_process = None

    def pet_status(self):
        wanted = bool(self.store.settings.get("pet_visible", True)) and not self.store.pet.get("hidden")
        alive = self.pet_alive()
        drawn = False
        try:
            ready = json.loads((self.store.path.parent / "pet-runtime.json").read_text(encoding="utf-8"))
            drawn = alive and ready.get("pid") == self.pet_process.pid and bool(ready.get("drawn"))
        except Exception:
            pass
        return {"ok": True, "wanted": wanted, "running": alive, "drawn": drawn}

    def pet_alive(self) -> bool:
        return self.pet_process is not None and self.pet_process.poll() is None

    def sync_pet(self):
        """设置里改了可见性，桌宠进程跟着起停。"""
        want = bool(self.store.settings.get("pet_visible", True)) and not self.store.pet.get("hidden")
        if want and not self.pet_alive():
            self.start_pet()
        elif not want and self.pet_alive():
            self.stop_pet()


# ----------------------------------------------------------------- 窗口
def run_webview(runtime: Runtime, guard=None) -> bool:
    try:
        import webview
    except Exception as exc:
        log(f"pywebview import failed: {exc!r}")
        return False

    # 起动计时：05_ARCHITECTURE.md 要求「窗口 <1s、可点击 <2s」
    marks = {"start": runtime.started_at}

    def mark(name):
        marks[name] = round(time.time() - runtime.started_at, 3)
        log(f"t+{marks[name]:.3f}s {name}")

    mark("server")
    if os.environ.get("DAIFEIMAO_PERF"):
        try:
            write_json_atomic(config.data_dir() / "perf.json", marks)
        except Exception:
            pass

    window = webview.create_window(
        "大肥猫",
        runtime.page_url(),
        width=MAIN_SIZE[0],
        height=MAIN_SIZE[1],
        resizable=True,
        min_size=(720, 520),
        frameless=False,
        easy_drag=False,
        background_color="#EEF4FB",
    )
    mark("window_created")
    class Bridge:
        """给页面用的宿主能力（窗口控制）；业务数据永远走本地 HTTP。"""

        def minimize(self):
            runtime.hide_main()
            return {"ok": True}

        def hide(self):
            runtime.hide_main()
            return {"ok": True, "message": "大肥猫收起来了，再点一次启动就能回来。"}

        def show(self):
            runtime.show_main()
            return {"ok": True}

        def topmost(self, on):
            runtime.set_topmost(on)
            return {"ok": True}

        def quit(self):
            runtime.request_quit()
            return {"ok": True}

        def pet_recover(self):
            runtime.stop_pet()
            with runtime.server.lock:
                result = runtime.actions.pet_recover()
            runtime.start_pet()
            return result

        def pet_status(self):
            return runtime.pet_status()

        def pet_toggle(self):
            runtime.sync_pet()
            return {"ok": True, "visible": runtime.pet_alive()}

        def bridge_state(self):
            return {"ok": True, "host": "webview2", "minimize": True, "topmost": True}

    bridge = Bridge()
    window.expose(bridge.minimize, bridge.hide, bridge.show, bridge.topmost,
                  bridge.quit, bridge.pet_toggle, bridge.pet_recover, bridge.pet_status, bridge.bridge_state)
    runtime.window = window
    from core.hang_diagnostics import start as start_hang_diagnostics
    start_hang_diagnostics(runtime)

    def on_closing():
        if runtime.quit_requested:
            return True
        # 关窗口 = 收起，不退出：提醒和桌宠还在跑
        # Return from the native close event before invoking window operations.
        threading.Thread(target=runtime.hide_main, daemon=True, name="hide-after-close").start()
        return False

    window.events.closing += on_closing
    runtime.start_ticker()
    runtime.start_hide_watcher(guard)
    runtime.set_topmost(bool(runtime.store.settings.get("always_on_top")))
    runtime.start_pet()
    profile = config.data_dir() / "webview-R12"
    profile.mkdir(parents=True, exist_ok=True)
    _recover_stale_webview_profile(profile)
    webview.start(debug=bool(os.environ.get("DAIFEIMAO_DEBUG")), private_mode=False,
                  storage_path=str(profile))
    return True


def _recover_stale_webview_profile(profile: Path) -> None:
    """上一次进程被强杀时，WebView2 的子进程可能还占着用户数据目录。

    这种状态下新实例会卡在窗口初始化（表现为「进程在、窗口不出现、
    再点启动说已在运行」）。这里检测到占用却没有同应用的活进程时，
    把 profile 改名让 WebView2 重建，而不是让用户永远打不开。
    """
    runtime_file = profile / "EBWebView" / "Last Version"
    if not runtime_file.exists():
        return
    # 只有在我们自己这个应用还有别的活实例时才算「正常占用」，否则视为残留。
    lock = config.data_dir() / "v2_instance" / "instance.lock"
    try:
        info = json.loads(lock.read_text(encoding="utf-8"))
        pid = int(info.get("pid") or 0)
        if pid and pid != os.getpid() and _pid_alive(pid):
            return
    except Exception:
        pass
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        profile.rename(profile.with_name(f"{profile.name}-stale-{stamp}"))
        log(f"stale webview profile moved aside: {profile}")
    except Exception as exc:
        log(f"cannot move stale webview profile: {exc!r}")


def prime_thread_pool() -> None:
    """预热托管线程池（不阻塞启动）。

    WebView2 的 .NET 侧创建窗口、加载页面都要走 CLR 线程池；刚开机第一次点击时
    线程要现场创建，冷启动会多出一秒左右。提前放几个空任务上去把线程拉起来，
    用户第一次打开就快一些。失败不影响主流程。
    """
    if os.name != "nt":
        return

    def worker():
        try:
            import clr  # noqa: F401  pythonnet 由 pywebview 带进来
            import System.Threading

            for _ in range(4):
                System.Threading.ThreadPool.QueueUserWorkItem(
                    System.Threading.WaitCallback(lambda _state: None)
                )
        except Exception as exc:
            log(f"thread pool prime skipped: {exc!r}")

    threading.Thread(target=worker, name="dafeimao-prime", daemon=True).start()


def _tidy_streams():
    """用 pythonw 启动时 stdout/stderr 是 None，任何 print 都会抛 AttributeError
    把主循环带崩（表现为「窗口一闪就没了」）。这里先兜一层。"""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


def main(argv=None) -> int:
    _tidy_streams()
    try:
        return _main(argv)
    except Exception:
        log("fatal:\n" + traceback.format_exc())
        raise


def _main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="大肥猫 V2")
    parser.add_argument("--no-pet", action="store_true")
    parser.add_argument("--store", default="", help="自定义数据文件（测试用）")
    parser.add_argument("--smoke", action="store_true", help="起服务、跑一次 state、打印结果后退出")
    parser.add_argument("--serve", action="store_true",
                        help="只跑本地服务，不打开窗口（调试 / 自动测试用）")
    parser.add_argument("--pet", action="store_true",
                        help="配合 --serve 使用：同时拉起桌宠（默认不拉，避免重复）")
    parser.add_argument("--pet-mode", action="store_true",
                        help="内部用：以桌宠进程运行（打包后 exe 复用自身）")
    # 供 --pet-mode 透传；平常不会用到
    parser.add_argument("--origin", default="", help=argparse.SUPPRESS)
    parser.add_argument("--token", default="", help=argparse.SUPPRESS)
    parser.add_argument("--ready-file", dest="ready_file", default="",
                        help=argparse.SUPPRESS)
    parser.add_argument("--screenshot", default="",
                        help="启动后用 WebView2 自己截一张图再退出（自检用）")
    parser.add_argument("--click", default="",
                        help="截图前先在页面里执行一段 JS（自检用）")
    args = parser.parse_args(argv)

    if args.pet_mode:
        # 打包后 exe 复用自身来跑桌宠：把剩下的参数原样交给 pet_app。
        # 必须在建 Runtime / 抢单实例锁之前分流，否则会起第二个服务。
        import pet_app
        passthrough = []
        for key in ("origin", "token", "ready_file"):
            value = getattr(args, key, "") or ""
            if value:
                passthrough.append(f"--{key.replace('_', '-')}={value}")
        return pet_app.main(passthrough)

    if args.no_pet:
        os.environ["DAIFEIMAO_NO_PET"] = "1"
    if os.name == "nt":
        config.enable_dpi_awareness()

    guard = None
    if not (args.smoke or args.serve):
        from core.v2_instance import V2Instance
        guard = V2Instance(config.data_dir() / "v2_instance", ROOT)
        if not guard.prepare_upgrade():
            return 0
        if not guard.acquire():
            log("Current build already running; requested show")
            return 0

    store_path = Path(args.store) if args.store else None
    try:
        runtime = Runtime(store_path)
    except Exception as exc:
        log(f"store init failed: {exc!r}")
        traceback.print_exc()
        return 2

    runtime.start_server()
    log(f"server ready on {runtime.origin()} host=webview2")
    if os.environ.get("DAIFEIMAO_DEBUG"):
        try:
            write_json_atomic(debug_server_file(), {
                "origin": runtime.origin(),
                "token": runtime.token(),
                "page": runtime.page_url(),
                "pid": os.getpid(),
                "host": "webview2",
            })
        except Exception:
            pass

    if args.smoke:
        state = runtime.actions.state()
        print("state status:", state.get("status"))
        print("version:", state.get("version"), "schema:", state.get("schema"))
        print("clock:", state.get("clock", {}).get("title"), state.get("clock", {}).get("clock"))
        runtime.server.stop()
        return 0

    if args.serve:
        runtime.start_ticker()
        # --serve 是给自检/截图用的后台服务：默认不拉宠物，避免屏幕上出现第二只猫。
        # 需要宠物的工具会自己单独启动 pet_app.py。
        if args.pet:
            runtime.start_pet()
        print("page:", runtime.page_url(), flush=True)
        try:
            while not runtime.quit_requested:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        runtime.request_quit()
        return 0

    if not webview2_available():
        log("WebView2 runtime not found")
        _explain_missing_webview2()
        runtime.server.stop()
        return 3


    if args.screenshot:
        os.environ["DAIFEIMAO_SCREENSHOT"] = args.screenshot
        os.environ["DAIFEIMAO_CLICK"] = args.click

    try:
        ok = run_webview(runtime, guard)
    finally:
        guard.release()
    if not ok:
        log("webview failed to start")
        _explain_windows_error()
        runtime.server.stop()
        return 4
    runtime.request_quit()
    return 0


def _explain_missing_webview2():
    message = (
        "大肥猫需要 Windows 自带的 WebView2 运行库。\n\n"
        "大多数 Windows 10/11 已经自带；如果没有，请让 IT 或管理员安装一次\n"
        "「Microsoft Edge WebView2 Runtime」，装好后再打开大肥猫即可。\n"
        "（装好之前，大肥猫的数据不会被改动。）"
    )
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "大肥猫 · 缺少 WebView2", 0x10)
    except Exception:
        print(message, file=sys.stderr)


def _explain_windows_error():
    message = (
        "大肥猫的主界面没能启动。\n\n"
        "数据没有被改动，可以再看一眼括号里提示的错误信息：\n"
        + traceback.format_exc()[-600:]
    )
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, "大肥猫 · 启动失败", 0x10)
    except Exception:
        print(message, file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
