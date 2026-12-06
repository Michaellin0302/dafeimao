"""全局热键：Ctrl + Shift + H 一键隐身。

在独立线程里 RegisterHotKey + GetMessage，主线程只轮询一个计数器，
这样不会和 Tk 的消息循环打架，也不需要额外的窗口句柄。
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
from typing import Optional

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "shift": MOD_SHIFT,
         "alt": MOD_ALT, "win": MOD_WIN}

# Windows 虚拟键码 → macOS 物理键码。
# 只映射常用字母数字，够覆盖「Ctrl+Shift+H」这类组合；
# 遇到没映射的键会明确报「暂不支持」，而不是静默失效。
_VK_TO_MAC = {
    0x41: 0,   # A
    0x42: 11,  # B
    0x43: 8,   # C
    0x44: 2,   # D
    0x45: 14,  # E
    0x46: 3,   # F
    0x47: 5,   # G
    0x48: 4,   # H
    0x49: 34,  # I
    0x4A: 38,  # J
    0x4B: 40,  # K
    0x4C: 37,  # L
    0x4D: 46,  # M
    0x4E: 45,  # N
    0x4F: 31,  # O
    0x50: 35,  # P
    0x51: 12,  # Q
    0x52: 15,  # R
    0x53: 1,   # S
    0x54: 17,  # T
    0x55: 32,  # U
    0x56: 9,   # V
    0x57: 13,  # W
    0x58: 7,   # X
    0x59: 16,  # Y
    0x5A: 6,   # Z
}


def _parse(combo: str):
    mods = 0
    key = ""
    for token in combo.lower().replace(" ", "").split("+"):
        if token in _MODS:
            mods |= _MODS[token]
        elif token:
            key = token
    vk = 0
    if len(key) == 1:
        vk = ord(key.upper())
    elif key.startswith("f") and key[1:].isdigit():
        vk = 0x6F + int(key[1:])          # F1 = 0x70
    return mods, vk


class HotkeyManager:
    """注册一个系统级热键；不支持的系统上 ok 会一直是 False。"""

    def __init__(self, combo: str = "ctrl+shift+h", hotkey_id: int = 1):
        self.combo = combo
        self.hotkey_id = int(hotkey_id)
        self.ok = False
        self.error = ""
        self._count = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._tid: Optional[int] = None
        self._thread: Optional[threading.Thread] = None
        self._monitor = None
        self._runloop = None
        if os.name == "nt":
            self._thread = threading.Thread(target=self._run, name="moyu-hotkey", daemon=True)
            self._thread.start()
        elif sys.platform == "darwin":
            self._start_mac()
        else:
            self.error = "当前系统不支持全局热键"

    # ------------------------------------------------------------ macOS
    def _start_mac(self):
        """macOS 用 Quartz 事件监听实现。

        注意两点：
        - 监听全局按键需要「辅助功能」权限；没授权时 EventTap 创建失败，
          这里只记错误、让热键自动不可用，不影响其它功能。
        - 回调在 Quartz 自己的线程里跑，所以只累加计数，主线程 poll 取。
        """
        try:
            import Quartz
        except ImportError:
            self.error = "当前环境没有 pyobjc，全局热键不可用"
            return
        try:
            mods, vk = _parse(self.combo)
            if not vk:
                self.error = "热键格式不对"
                return
            keycode = _VK_TO_MAC.get(vk)
            if keycode is None:
                self.error = "这个热键在 macOS 上暂不支持"
                return
            flags = 0
            if mods & MOD_CONTROL:
                flags |= Quartz.kCGEventFlagMaskControl
            if mods & MOD_SHIFT:
                flags |= Quartz.kCGEventFlagMaskShift
            if mods & MOD_ALT:
                flags |= Quartz.kCGEventFlagMaskAlternate
            if mods & MOD_WIN:
                flags |= Quartz.kCGEventFlagMaskCommand

            def handler(proxy, event_type, event, refcon):
                try:
                    if event_type == Quartz.kCGEventKeyDown:
                        key = Quartz.CGEventGetIntegerValueField(
                            event, Quartz.kCGKeyboardEventKeycode)
                        have = Quartz.CGEventGetFlags(event)
                        if key == keycode and (have & flags) == flags:
                            with self._lock:
                                self._count += 1
                except Exception:
                    pass
                return event

            self._monitor = Quartz.CGEventTapCreate(
                Quartz.kCGSessionEventTap,
                Quartz.kCGHeadInsertEventTap,
                Quartz.kCGEventTapOptionListenOnly,
                Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown),
                handler, None)
            if not self._monitor:
                self.error = "需要「辅助功能」权限才能用全局热键"
                return
            source = Quartz.CFMachPortCreateRunLoopSource(None, self._monitor, 0)
            self._runloop = Quartz.CFRunLoopGetCurrent()
            Quartz.CFRunLoopAddSource(self._runloop, source, Quartz.kCFRunLoopDefaultMode)
            Quartz.CGEventTapEnable(self._monitor, True)
            self.ok = True

            def loop():
                Quartz.CFRunLoopRun()

            self._thread = threading.Thread(target=loop, name="moyu-hotkey", daemon=True)
            self._thread.start()
        except Exception as exc:
            self.error = f"热键启动失败：{exc}"

    # ------------------------------------------------------------ 线程
    def _run(self):
        try:
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
        except Exception as exc:                      # pragma: no cover
            self.error = str(exc)
            return
        self._tid = kernel32.GetCurrentThreadId()
        mods, vk = _parse(self.combo)
        if not vk:
            self.error = "热键格式不对"
            return
        if not user32.RegisterHotKey(None, self.hotkey_id, mods, vk):
            self.error = "热键被其他程序占用了"
            return
        self.ok = True
        try:
            from ctypes import wintypes

            msg = wintypes.MSG()
            while not self._stop.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret == 0 or ret == -1:
                    break
                if msg.message == WM_HOTKEY:
                    with self._lock:
                        self._count += 1
        except Exception as exc:                      # pragma: no cover
            self.error = str(exc)
        finally:
            try:
                user32.UnregisterHotKey(None, self.hotkey_id)
            except Exception:
                pass
            self.ok = False

    # ------------------------------------------------------------ 主线程
    def poll(self) -> bool:
        with self._lock:
            if self._count:
                self._count -= 1
                return True
        return False

    def stop(self):
        self._stop.set()
        if sys.platform == "darwin":
            try:
                if self._runloop is not None:
                    import Quartz
                    Quartz.CFRunLoopStop(self._runloop)
                if self._monitor is not None:
                    import Quartz
                    Quartz.CGEventTapEnable(self._monitor, False)
            except Exception:
                pass
            self.ok = False
            return
        if os.name != "nt":
            return
        try:
            if self._tid:
                ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        except Exception:
            pass

    def describe(self) -> str:
        if self.ok:
            return self.combo.replace("ctrl", "Ctrl").replace("shift", "Shift").replace("+h", "+H")
        return self.error or "热键未启用"
