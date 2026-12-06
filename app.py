"""大肥猫 —— 入口（V1 稳定版，只修不扩）。

一个安安静静陪你上班的小工具：
· 下班倒计时（可以缩成一个小标签贴在屏幕角落）
· 便笺 / 待办
· 桌宠（摸摸、陪玩、睡觉，不需要喂食）

2.1 起「小世界」（农场 / 鱼塘 / 金币 / 小卖部）整体下线。
"""
from __future__ import annotations

import os
import sys
import time
import traceback
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import tkinter as tk

from core import (config, countdown, empathy, hotkey,
                  pet as pet_core, reminders,
                  single, store as store_mod, theme, widgets)
from features import notes as notes_tab
from features import overview as overview_tab
from features import pet as pet_win
from features import settings as settings_tab
from features import summary as summary_ui
from features import todos as todos_tab

COMPACT_W, COMPACT_H = 392, 170
FULL_W, FULL_H = 1200, 780

NAV_ITEMS = [
    ("overview", "概览"),
    ("notes", "便笺"),
    ("todos", "待办"),
    ("settings", "设置"),
]

TAB_CLASSES = {
    "overview": overview_tab.OverviewTab,
    "notes": notes_tab.NotesTab,
    "todos": todos_tab.TodosTab,
    "settings": settings_tab.SettingsTab,
}


class NavItem(tk.Frame):
    def __init__(self, master, text, command):
        super().__init__(master, bg=theme.CARD)
        self._command = command
        self._active = False
        self.bar = tk.Frame(self, width=3, bg=theme.CARD)
        self.bar.pack(side="left", fill="y")
        self.label = tk.Label(
            self,
            text=text,
            bg=theme.CARD,
            fg=theme.TEXT_SUB,
            font=theme.f(10),
            anchor="w",
            padx=15,
            pady=9,
        )
        self.label.pack(side="left", fill="x", expand=True)
        for widget in (self, self.label):
            widget.bind("<Button-1>", lambda _e: self._command())
            widget.bind("<Enter>", self._hover_in)
            widget.bind("<Leave>", self._hover_out)

    def _hover_in(self, _event=None):
        if not self._active:
            self.configure(bg=theme.CARD_SOFT)
            self.label.configure(bg=theme.CARD_SOFT, fg=theme.TEXT)

    def _hover_out(self, _event=None):
        if not self._active:
            self.configure(bg=theme.CARD)
            self.label.configure(bg=theme.CARD, fg=theme.TEXT_SUB)

    def set_active(self, active: bool):
        self._active = active
        bg = theme.ACCENT_SOFT if active else theme.CARD
        self.configure(bg=bg)
        self.bar.configure(bg=theme.ACCENT if active else theme.CARD)
        self.label.configure(
            bg=bg,
            fg=theme.ACCENT if active else theme.TEXT_SUB,
            font=theme.f(10, "bold" if active else "normal"),
        )


class HeaderButton(tk.Label):
    """标题栏按钮，支持「激活」状态（比如置顶）。"""

    def __init__(self, master, text, command, width=3, size=9):
        super().__init__(
            master,
            text=text,
            bg=theme.CARD,
            fg=theme.TEXT_SUB,
            font=theme.f(size),
            padx=7,
            pady=4,
            width=width,
            bd=0,
            cursor="hand2",
        )
        self._command = command
        self._active = False
        self.bind("<Button-1>", lambda _e: self._command())
        self.bind("<Enter>", lambda _e: self._paint(hover=True))
        self.bind("<Leave>", lambda _e: self._paint(hover=False))

    def _paint(self, hover=False):
        if self._active:
            self.configure(bg=theme.ACCENT_SOFT, fg=theme.ACCENT)
        elif hover:
            self.configure(bg=theme.BORDER_SOFT, fg=theme.TEXT)
        else:
            self.configure(bg=theme.CARD, fg=theme.TEXT_SUB)

    def set_active(self, active: bool):
        self._active = active
        self._paint()


class App(tk.Tk):
    def __init__(self, guard, shot=None, shot_pet=None, tab=None, mode=None):
        config.enable_dpi_awareness()
        super().__init__()
        theme.load_bundled_font()
        theme.init(self)
        self.report_callback_exception = self._on_callback_exception
        self._set_window_icon()

        self.guard = guard
        self.store = store_mod.Store()
        if config.LEO_EDITION and not self.store.pet.get("leo_seen"):
            self.store.pet.update({"skin": "leo", "name": "Leo", "leo_seen": True})
            self.store.mark_dirty()
        self.settings = self.store.settings
        if not self.store.data.get("ui_v2"):
            self.settings["font"] = "yahei"
            self.store.data["ui_v2"] = True
            self.store.mark_dirty()
        if not self.store.data.get("ui_v2_light"):
            self.settings["theme"] = "light"
            self.store.data["ui_v2_light"] = True
            self.store.mark_dirty()
        theme.apply_theme(self.settings.get("theme", "light"))
        theme.apply_font(self.settings.get("font", "yahei"))
        self.state = countdown.compute(datetime.now(), self.settings)
        self.pet_window = None
        self._session_start = time.time()

        self._mode = "compact"
        self._tabs = {}
        self._nav = {}
        self._current_tab = None
        self._hidden = False
        self._pet_was_visible = False
        self._drag_origin = None
        self._dragged = False
        self._toast_until = 0.0
        self._save_after = None
        self._last_save = 0.0
        self._last_pet_tick = 0.0
        self._fired = {}
        self._destroyed = False
        self._shots = {"main": shot, "pet": shot_pet}
        self._last_phase = self.state.phase
        self._flash_until = 0.0
        self._hidden_overlays = []
        self._summary = None
        self._rest_day = None
        self._nap_active = False
        self._nap_day = None
        self._nap_was_hidden = False
        self.signal_color = theme.ACCENT
        self._breathe_job = None
        self._breathe_on = False
        self._breathe_phase = 0
        self._tick_job = None
        self._slow_job = None
        self._closing = False

        self.title(config.APP_NAME + (" · Leo" if config.LEO_EDITION else ""))
        self.overrideredirect(True)
        self.configure(bg=theme.BORDER)
        if self.settings.get("always_on_top", False):
            self.attributes("-topmost", True)

        self._build_shell()
        self._build_header()
        self._build_status()
        self._build_holder()

        self.hotkey = hotkey.HotkeyManager("ctrl+shift+h", hotkey_id=1)
        self.quit_hotkey = hotkey.HotkeyManager("ctrl+shift+q", hotkey_id=2)
        self.bind("<Control-Shift-H>", lambda _e: self.toggle_hide())
        self.bind("<Control-Shift-h>", lambda _e: self.toggle_hide())
        self.bind("<Control-Shift-Q>", lambda _e: self.force_close())
        self.bind("<Control-Shift-q>", lambda _e: self.force_close())
        self.bind("<Map>", lambda _e: self.after(60, self._repaint))
        initial_mode = mode
        if not initial_mode:
            initial_mode = "compact" if self.settings.get("start_compact", True) else (
                self.store.ui.get("mode") or "compact"
            )
        self.set_mode(initial_mode, persist=False)
        if tab:
            self.set_mode("full", persist=False)
            self.show_tab(tab)
        elif initial_mode == "full":
            self.show_tab(self.store.ui.get("tab") or "overview")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(400, self._after_start)
        self.after(200, self._tick)
        self.after(1500, self._slow_tick)
        if self._shots["main"] or self._shots["pet"]:
            self.after(1400, self._take_shots)

    # ------------------------------------------------------------ 搭建界面
    def _build_shell(self):
        self.outer = tk.Frame(self, bg=theme.BORDER)
        self.outer.pack(fill="both", expand=True)
        self.shell = tk.Frame(self.outer, bg=theme.BG)
        self.shell.pack(fill="both", expand=True, padx=1, pady=1)

    def _build_header(self):
        self.header = tk.Frame(self.shell, bg=theme.CARD, height=theme.px(46))
        self.header.pack(fill="x")
        self.header.pack_propagate(False)

        left = tk.Frame(self.header, bg=theme.CARD)
        left.pack(side="left", fill="y", padx=(16, 0))

        logo = tk.Canvas(left, width=theme.px(26), height=theme.px(26), bg=theme.CARD,
                         highlightthickness=0)
        logo.pack(side="left", pady=theme.px(10))
        theme.rounded_rect(logo, 1, 1, 25, 25, 8, fill=theme.ACCENT, outline="")
        logo.create_text(13, 13, text="桌", fill=theme.WHITE, font=theme.f(11, "bold"))
        logo.scale("all", 0, 0, theme.SCALE, theme.SCALE)

        title = tk.Label(left, text="大肥猫", bg=theme.CARD, fg=theme.TEXT,
                         font=theme.f(11, "bold"))
        title.pack(side="left", padx=(8, 6))
        self.tagline = tk.Label(left, text="今天也慢慢来", bg=theme.CARD, fg=theme.MUTED,
                                font=theme.f(8))
        self.tagline.pack(side="left", pady=(2, 0))

        right = tk.Frame(self.header, bg=theme.CARD)
        right.pack(side="right", fill="y", padx=(0, 8))

        self.btn_close = HeaderButton(right, "×", self.on_close, width=2)
        self.btn_close.pack(side="right", pady=11)
        self.btn_hide = HeaderButton(right, "隐藏", self.toggle_hide, width=3)
        self.btn_hide.pack(side="right", pady=11, padx=(2, 0))
        widgets.Tooltip(self.btn_hide, "隐藏窗口和桌宠，按 Ctrl+Shift+H 回来")
        self.btn_pin = HeaderButton(right, "置顶", self.toggle_pin, width=3)
        self.btn_pin.pack(side="right", pady=11, padx=(2, 0))
        self.btn_mode = HeaderButton(right, "收起", self.toggle_mode, width=3)
        self.btn_mode.pack(side="right", pady=11, padx=(2, 0))

        self.mini = tk.Label(right, text="", bg=theme.CARD, fg=theme.ACCENT,
                             font=theme.f(9, "bold"))
        self.mini.pack(side="right", padx=(0, 12), pady=11)

        for widget in (self.header, left, logo, title, self.tagline, self.mini):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)

        tk.Frame(self.shell, bg=theme.BORDER_SOFT, height=1).pack(fill="x")
        self.header_sep = self.shell.winfo_children()[-1]

        self._refresh_pin_button()

    def _build_status(self):
        self.status = tk.Frame(self.shell, bg=theme.CARD, height=theme.px(26))
        self.status.pack(fill="x", side="bottom")
        self.status.pack_propagate(False)
        border = tk.Frame(self.status, bg=theme.BORDER_SOFT, height=1)
        border.pack(fill="x", side="top")

        self.status_left = tk.Label(
            self.status, text="准备就绪", bg=theme.CARD, fg=theme.TEXT_SUB,
            font=theme.f(8), anchor="w",
        )
        self.status_left.pack(side="left", padx=14)

        self.status_right = tk.Label(
            self.status, text="Ctrl+Shift+H 隐藏 · 数据", bg=theme.CARD, fg=theme.MUTED,
            font=theme.f(8), anchor="e", cursor="hand2",
        )
        self.status_right.pack(side="right", padx=14)
        self.status_right.bind("<Button-1>", lambda _e: self.open_data_folder())
        widgets.Tooltip(self.status_right, "点击打开数据文件夹")

    def _build_holder(self):
        self.holder = tk.Frame(self.shell, bg=theme.BG)
        self.holder.pack(fill="both", expand=True)
        self._build_full()
        self._build_compact()

    def _build_full(self):
        self.full = tk.Frame(self.holder, bg=theme.BG)

        self.full_top = tk.Frame(self.full, bg=theme.BG, height=theme.px(38))
        self.full_top.pack(fill="x")
        self.full_top.pack_propagate(False)
        actions = tk.Frame(self.full_top, bg=theme.BG)
        actions.pack(side="right", padx=(0, 24))
        for text, command in (("置顶", self.toggle_pin), ("隐藏", self.toggle_hide),
                              ("更多", lambda: self.show_tab("settings")), ("×", self.on_close)):
            label = tk.Label(actions, text=text, bg=theme.BG, fg=theme.TEXT_SUB,
                             font=theme.f(9), cursor="hand2")
            label.pack(side="left", padx=(0, 18))
            label.bind("<Button-1>", lambda _e, c=command: c())
        for widget in (self.full_top, actions):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)

        self.sidebar = tk.Frame(self.full, bg=theme.CARD, width=theme.px(190))
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        brand = tk.Frame(self.sidebar, bg=theme.CARD)
        brand.pack(fill="x", pady=(10, 12), padx=(22, 12))
        try:
            self._sidebar_icon = tk.PhotoImage(file=str(config.app_root() / "assets" / "icon.png"))
            self._sidebar_icon = self._sidebar_icon.subsample(27, 27)
            tk.Label(brand, image=self._sidebar_icon, bg=theme.CARD).pack(side="left", padx=(0, 10))
        except Exception:
            pass
        brand_text = tk.Frame(brand, bg=theme.CARD)
        brand_text.pack(side="left", fill="x")
        tk.Label(brand_text, text="大肥猫", bg=theme.CARD, fg=theme.TEXT,
                 font=("楷体", -theme.px(30))).pack(anchor="w")
        tk.Label(brand_text, text="今天也慢慢来", bg=theme.CARD, fg=theme.MUTED,
                 font=theme.f(8)).pack(anchor="w", pady=(2, 0))

        for key, label in NAV_ITEMS:
            item = NavItem(self.sidebar, label, lambda k=key: self.show_tab(k))
            item.pack(fill="x", padx=(0, 8), pady=1)
            self._nav[key] = item

        bottom = tk.Frame(self.sidebar, bg=theme.CARD)
        bottom.pack(side="bottom", fill="x", padx=14, pady=14)
        self.pet_toggle = widgets.FlatButton(
            bottom, "藏起桌宠", kind="ghost", size=8, padx=8, pady=4,
            command=self.toggle_pet_window,
        )
        self.pet_toggle.pack(fill="x")
        tk.Label(bottom, text=f"v{config.VERSION}", bg=theme.CARD, fg=theme.MUTED,
                 font=theme.f(8)).pack(anchor="w", pady=(8, 0))

        self.content = tk.Frame(self.full, bg=theme.BG)
        self.content.pack(side="left", fill="both", expand=True,
                          padx=theme.px(16), pady=theme.px(12))
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

    def _build_compact(self):
        self.compact = tk.Frame(self.holder, bg=theme.CARD)
        inner = tk.Frame(self.compact, bg=theme.CARD)
        inner.pack(fill="both", expand=True, padx=theme.px(18), pady=(theme.px(2), theme.px(10)))

        top = tk.Frame(inner, bg=theme.CARD)
        top.pack(fill="x")
        self.c_title = tk.Label(top, text="距离下班", bg=theme.CARD, fg=theme.TEXT_SUB,
                                font=theme.f(9), anchor="w")
        self.c_title.pack(side="left")
        self.c_date = tk.Label(top, text="", bg=theme.CARD, fg=theme.MUTED,
                               font=theme.f(8), anchor="e")
        self.c_date.pack(side="right")

        mid = tk.Frame(inner, bg=theme.CARD)
        mid.pack(fill="x", pady=(1, 0))
        self.c_clock = tk.Label(mid, text="00:00:00", bg=theme.CARD, fg=theme.ACCENT,
                                font=theme.digits(31), anchor="w")
        self.c_clock.pack(side="left")

        actions = tk.Frame(mid, bg=theme.CARD)
        actions.pack(side="right", pady=(10, 0))
        widgets.FlatButton(
            actions, "打开面板", kind="primary", size=9, padx=12, pady=5,
            command=self.open_from_compact,
        ).pack(side="right")
        self.c_todo = tk.Label(actions, text="", bg=theme.CARD, fg=theme.MUTED,
                               font=theme.f(8), anchor="e")
        self.c_todo.pack(side="right", padx=(0, 8))

        self.c_bar = widgets.ProgressBar(inner, height=6, bg=theme.CARD)
        self.c_bar.pack(fill="x", pady=(4, 0))
        self.c_sub = tk.Label(inner, text="", bg=theme.CARD, fg=theme.MUTED,
                              font=theme.f(8), anchor="w")
        self.c_sub.pack(fill="x", pady=(5, 0))

        for widget in (self.compact, inner, top, mid, self.c_title, self.c_date,
                       self.c_clock, self.c_sub):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)

    # ------------------------------------------------------------ 模式切换
    def set_mode(self, mode: str, persist: bool = True):
        mode = "full" if mode == "full" else "compact"
        if self._mode != mode:
            self._save_pos()
        self._mode = mode

        if mode == "compact":
            self.full.pack_forget()
            self.header.pack(fill="x", before=self.holder)
            self.header_sep.pack(fill="x", before=self.holder)
            self.compact.pack(fill="both", expand=True)
            self.status.pack_forget()
            self.btn_mode.configure(text="展开")
            self.btn_mode._command = self.toggle_mode
            self.mini.pack_forget()
            self.tagline.pack_forget()
            self.geometry(self._geometry_for("compact"))
        else:
            self.header.pack_forget()
            self.header_sep.pack_forget()
            self.status.pack_forget()
            self.compact.pack_forget()
            self.full.pack(fill="both", expand=True)
            self.btn_mode.configure(text="收起")
            self.mini.pack(side="right", padx=(0, 12), pady=11)
            self.tagline.pack(side="left", pady=(2, 0))
            self.geometry(self._geometry_for("full"))
            if self._current_tab is None:
                self.show_tab(self.store.ui.get("tab") or "overview")

        self.attributes("-topmost", bool(self.settings.get("always_on_top", False)))
        self.store.ui["mode"] = mode
        if persist:
            self.mark_dirty()
        self.after(30, self._repaint)

    def _geometry_for(self, mode: str) -> str:
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        if mode == "compact":
            width, height = theme.px(COMPACT_W), theme.px(COMPACT_H)
            saved = self.store.ui.get("compact_pos")
            if saved:
                x, y = int(saved.get("x", 0)), int(saved.get("y", 0))
            else:
                x, y = sw - width - theme.px(32), theme.px(96)
        else:
            width, height = theme.px(FULL_W), theme.px(FULL_H)
            height = min(height, sh - theme.px(40))
            saved = self.store.ui.get("full_pos")
            if saved:
                x, y = int(saved.get("x", 0)), int(saved.get("y", 0))
            else:
                x, y = (sw - width) // 2, max(theme.px(24), (sh - height) // 2 - theme.px(20))
        x = max(-8, min(x, sw - width + 8))
        y = max(0, min(y, sh - theme.px(60)))
        return f"{width}x{height}+{x}+{y}"

    def _save_pos(self):
        if not self.winfo_exists():
            return
        if self._mode == "compact":
            self.store.ui["compact_pos"] = {"x": self.winfo_x(), "y": self.winfo_y()}
        else:
            self.store.ui["full_pos"] = {"x": self.winfo_x(), "y": self.winfo_y()}
        self.store.mark_dirty()

    def toggle_mode(self):
        self.set_mode("full" if self._mode == "compact" else "compact")

    def open_from_compact(self):
        self.set_mode("full")
        self.show_tab(self.store.ui.get("tab") or "overview")

    # ------------------------------------------------------------ 拖动窗口
    def _drag_start(self, event):
        self._drag_origin = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())
        self._dragged = False

    def _drag_move(self, event):
        if not self._drag_origin:
            return
        self._dragged = True
        x = event.x_root - self._drag_origin[0]
        y = max(0, event.y_root - self._drag_origin[1])
        self.geometry(f"+{x}+{y}")

    def _drag_end(self, _event=None):
        self._drag_origin = None
        if self._dragged:
            self._save_pos()
            self.store.save()

    # ------------------------------------------------------------ 页面
    def show_tab(self, key: str):
        if key not in TAB_CLASSES:
            key = "overview"
        if self._mode != "full":
            self.set_mode("full")
        old_tab = self._tabs.get(self._current_tab)
        if old_tab is not None and old_tab is not self._tabs.get(key) and hasattr(old_tab, "on_hide"):
            try:
                old_tab.on_hide()
            except Exception:
                self._log_exception()
        if key not in self._tabs:
            tab = TAB_CLASSES[key](self.content, self)
            tab.grid(row=0, column=0, sticky="nsew")
            self._tabs[key] = tab
        for other in self._tabs.values():
            other.grid_remove()
        tab = self._tabs[key]
        tab.grid()
        tab.tkraise()
        self._current_tab = key
        for name, item in self._nav.items():
            item.set_active(name == key)
        self.store.ui["tab"] = key
        if hasattr(tab, "on_show"):
            try:
                tab.on_show()
            except Exception:
                self._log_exception()

    def refresh_current(self):
        tab = self._tabs.get(self._current_tab)
        if tab and hasattr(tab, "on_show"):
            tab.on_show()

    # ------------------------------------------------------------ 定时器
    def _set_window_icon(self):
        path = config.app_root() / "assets" / "icon.ico"
        if not path.exists():
            return
        try:
            self.iconbitmap(str(path))
        except Exception:
            pass

    def _after_start(self):
        self._update_badges()
        if getattr(self.store, "notice", ""):
            self.toast(self.store.notice, "warn", 9000)
        if self.settings.get("pet_visible", True) and not self.store.pet.get("hidden"):
            self.show_pet()
        if self.state.phase == "morning":
            self.pet_say(empathy.morning_line(), 5000)
        self.guard.heartbeat()
        if not self.hotkey.ok:
            self.after(900, self._report_hotkey)
        if self._shots["main"] or self._shots["pet"]:
            return

    def _report_hotkey(self):
        if not self.hotkey.ok:
            self.toast("全局热键没注册上（可能被别的软件占用），窗口内 Ctrl+Shift+H 仍可用", "warn", 9000)

    def _tick(self):
        if self._destroyed:
            return
        try:
            now = datetime.now()
            state = countdown.compute(now, self.settings)
            self.state = state
            self._paint_clock(state)
            self._maybe_remind(state, now)
            self._micro_rest(state, now)
            self._check_todo_reminders(now)
            self._update_nap(state, now)
            if self._last_phase in ("morning", "lunch", "midday", "afternoon") and state.phase == "after":
                self.toast("下班啦，今天辛苦了", "ok", 9000)
                if self._mode == "compact":
                    self._flash_compact("下班啦，收拾一下走吧")
                if self.pet_window is not None and self.pet_window.visible:
                    self.pet_window.say("下班啦！", 6000)
            self._last_phase = state.phase
            if self.quit_hotkey.poll():
                self.force_close()
                return
            if self.hotkey.poll():
                self.toggle_hide()
        except Exception:
            self._log_exception()
        self._tick_job = self.after(500, self._tick)

    def _slow_tick(self):
        if self._destroyed:
            return
        try:
            self._decay_pet()
            self.guard.heartbeat()
            if self.guard.show_requested():
                self.show_all()
            if time.time() > self._toast_until:
                self._restore_status()
            if self.store.dirty and time.time() - self._last_save > 8:
                self.save_now()
            self._update_badges()
            tab = self._tabs.get(self._current_tab)
            if tab is not None and hasattr(tab, "soft_tick"):
                tab.soft_tick()
        except Exception:
            self._log_exception()
        self._slow_job = self.after(4000, self._slow_tick)

    def _decay_pet(self):
        if time.time() - self._last_pet_tick < 12:
            return
        self._last_pet_tick = time.time()
        pet_core.decay(self.store.pet)
        self.store.mark_dirty()

    def _paint_clock(self, state):
        color = self._signal_for(state)
        self.signal_color = color
        self.c_title.configure(text=state.title)
        self.c_clock.configure(text=state.clock, fg=color)
        self.c_bar.set(state.progress, color)
        if time.time() >= self._flash_until:
            self.c_sub.configure(text=state.sub, fg=theme.MUTED)
        self.c_date.configure(text=countdown.day_label(date.today()))
        self.mini.configure(text=f"{state.title} {state.clock}", fg=color)
        self._update_breathe(color == "#7ED321")
        tab = self._tabs.get("overview")
        if tab is not None and self._current_tab == "overview":
            tab.tick(state)

    def _signal_for(self, state):
        if state.phase == "after":
            return "#D0021B"
        if state.phase in ("morning", "lunch", "midday", "afternoon"):
            if state.day_remaining <= 600:
                return "#7ED321"
            if state.day_remaining <= 3600:
                return "#F5A623"
        return "#4A90E2"

    def _update_breathe(self, active):
        if active and self._breathe_job is None:
            self._breathe_on = True
            self._breathe_phase = 0
            self._breathe()
        elif not active and self._breathe_job is not None:
            try:
                self.after_cancel(self._breathe_job)
            except Exception:
                pass
            self._breathe_job = None
            self._breathe_on = False

    def _breathe(self):
        if self._destroyed or not self._breathe_on:
            self._breathe_job = None
            return
        color = theme.lighten("#7ED321", 0.18 if self._breathe_phase else 0.0)
        try:
            self.c_clock.configure(fg=color)
        except Exception:
            pass
        self._breathe_phase ^= 1
        self._breathe_job = self.after(650, self._breathe)

    def _update_nap(self, state, now):
        lunch = state.phase == "lunch"
        ending = lunch and state.remaining <= 300
        if lunch and not ending and not self._nap_active:
            day = now.date().isoformat()
            if self._nap_day == day:
                return
            self._nap_day = day
            self._nap_active = True
            self._nap_was_hidden = self._hidden
            if not self._hidden:
                self.withdraw()
            self.show_pet()
            self.store.pet["sleeping"] = True
            self.mark_dirty(300)
            self.pet_say("午休啦，你在陪团子睡觉，请勿敲击键盘。", 12000)
        elif self._nap_active and (not lunch or ending):
            self._nap_active = False
            self.store.pet["sleeping"] = False
            if not self._nap_was_hidden:
                try:
                    self.deiconify()
                    self.lift()
                except Exception:
                    pass
                self.after(50, self._repaint)
            self.mark_dirty(300)
            self.pet_say("午休快结束啦，准备一下下午的工作吧。", 8000)

    def _maybe_remind(self, state, now):
        if state.phase in ("rest", "before", "after"):
            return
        key = now.date().isoformat()
        fired = self._fired.setdefault(key, set())
        thresholds = self.settings.get("remind_minutes") or []
        minute = countdown.next_reminder(state.day_remaining, thresholds, fired, window_seconds=180)
        if not minute:
            return
        fired.add(minute)
        self._remind(minute)

    def _micro_rest(self, state, now):
        if state.phase != "afternoon" or now.hour != 15:
            return
        day = now.date().isoformat()
        if self._rest_day == day:
            return
        self._rest_day = day
        self.pet_say(empathy.micro_rest_line(), 9000)
        self.toast("一分钟微休息：伸个懒腰就好", "info", 6000)

    def _remind(self, minute: int):
        text = f"还有 {minute} 分钟下班"
        self.toast(text + "，收个尾吧", "warn", 7000)
        if self._mode == "compact":
            self._flash_compact(f"还有 {minute} 分钟下班", 10)
        if self.pet_window is not None and self.pet_window.visible:
            self.pet_window.say(f"还有 {minute} 分钟就下班啦！", 6000)

    def _check_todo_reminders(self, now):
        """到点的待办：不响铃，让团子说一句；团子藏着时退回状态栏。"""
        due = reminders.due_todos(self.store.todos, now)
        if not due:
            return
        if self._hidden:
            self.show_all()
        for todo in due:
            todo["reminded"] = True
            todo["reminded_at"] = time.time()
        self.mark_dirty(600)
        labels = [str(todo.get("text", ""))[:18] for todo in due]
        if len(labels) == 1:
            msg = f"待办提醒：{labels[0]}"
        else:
            msg = f"待办提醒：{labels[0]} 等 {len(labels)} 项"
        if len(due) == 1 and reminders.is_late(due[0].get("remind_at"), now):
            msg += "（补提醒）"
        self.toast(msg, "warn", 9000)
        self.pet_say(msg, 9000)
        if self._mode == "compact":
            self._flash_compact(msg, 12)
        tab = self._tabs.get("todos")
        if tab is not None and self._current_tab == "todos":
            try:
                tab.refresh()
            except Exception:
                pass

    def _flash_compact(self, text: str, seconds: float = 8):
        self._flash_until = time.time() + seconds
        if hasattr(self, "c_sub"):
            self.c_sub.configure(text=text, fg=theme.AMBER)

    # ------------------------------------------------------------ 状态栏 / 提示
    def toast(self, text: str, kind: str = "info", ms: int = 5000):
        colors = {"info": theme.TEXT_SUB, "ok": theme.GREEN, "warn": theme.AMBER,
                  "danger": theme.RED}
        self.status_left.configure(text=text, fg=colors.get(kind, theme.TEXT_SUB))
        self._toast_until = time.time() + ms / 1000.0

    def _restore_status(self):
        if self.store.dirty:
            self.status_left.configure(text="有改动待保存…", fg=theme.MUTED)
        else:
            stamp = time.strftime("%H:%M", time.localtime(self._last_save)) if self._last_save else "--:--"
            self.status_left.configure(text=f"已保存 · {stamp}", fg=theme.MUTED)

    def mark_dirty(self, delay: int = 1200):
        self.store.mark_dirty()
        self.status_left.configure(text="保存中…", fg=theme.MUTED)
        self._toast_until = 0.0
        if self._save_after:
            try:
                self.after_cancel(self._save_after)
            except Exception:
                pass
        self._save_after = self.after(delay, self.save_now)

    def save_now(self):
        self.store.save()
        self._last_save = time.time()
        self._save_after = None
        if time.time() > self._toast_until:
            self._restore_status()

    def open_data_folder(self):
        try:
            os.startfile(str(config.data_dir()))
        except Exception:
            self.toast(f"数据在：{config.data_dir()}", "info", 6000)

    # ------------------------------------------------------------ 桌宠
    def show_pet(self):
        if self.pet_window is None:
            self.pet_window = pet_win.PetWindow(self)
        self.pet_window.show()
        self.settings["pet_visible"] = True
        self.store.pet["hidden"] = False
        self._refresh_pet_button()
        self.mark_dirty()

    def hide_pet(self):
        if self.pet_window is not None:
            self.pet_window.hide()
        self.settings["pet_visible"] = False
        self.store.pet["hidden"] = True
        self._refresh_pet_button()
        self.mark_dirty()

    def toggle_pet_window(self):
        if self.pet_window is not None and self.pet_window.visible:
            self.hide_pet()
        else:
            self.show_pet()

    def pet_say(self, text: str, ms: int = 4000):
        if self.pet_window is not None and self.pet_window.visible:
            self.pet_window.say(text, ms)

    def remember(self, key: str, text: str):
        if pet_core.remember(self.store.pet, key, text):
            self.mark_dirty(400)

    def show_summary(self):
        if self._summary is not None and self._summary.winfo_exists():
            self._summary.lift()
            self._summary.focus_force()
            return
        self._summary = summary_ui.SummaryDialog(self)

    def finish_day(self):
        self._summary = None
        self.set_mode("compact")
        self.pet_say("明天见，Leo 会在这里等你。", 8000)
        self.toast("今天辛苦了，收工吧", "ok", 6000)

    def _refresh_pet_button(self):
        if hasattr(self, "pet_toggle"):
            visible = self.pet_window is not None and self.pet_window.visible
            self.pet_toggle.set_text("藏起桌宠" if visible else "叫出桌宠")

    # ------------------------------------------------------------ 置顶 / 隐身
    def toggle_pin(self):
        value = not bool(self.settings.get("always_on_top", False))
        self.settings["always_on_top"] = value
        self.attributes("-topmost", value)
        self._refresh_pin_button()
        self.mark_dirty(400)
        self.toast("已置顶，不会被其他窗口挡住" if value else "已取消置顶")

    def _refresh_pin_button(self):
        if hasattr(self, "btn_pin"):
            self.btn_pin.set_active(bool(self.settings.get("always_on_top", False)))

    # ------------------------------------------------------------ 重绘
    def _repaint(self):
        if self._destroyed:
            return
        try:
            self.update_idletasks()
        except Exception:
            pass

    def hide_all(self):
        if self._hidden:
            return
        self._hidden = True
        self._pet_was_visible = bool(self.pet_window is not None and self.pet_window.visible)
        self._save_pos()
        self.store.save()
        self._hidden_overlays = []
        for child in self.winfo_children():
            if not isinstance(child, tk.Toplevel) or child is self.pet_window:
                continue
            try:
                if child.winfo_exists() and child.winfo_viewable():
                    child.withdraw()
                    self._hidden_overlays.append(child)
            except Exception:
                pass
        if self.pet_window is not None:
            self.pet_window.close_menu()
            self.pet_window.boss_hide()
        tab = self._tabs.get(self._current_tab)
        if tab is not None and hasattr(tab, "on_hide"):
            try:
                tab.on_hide()
            except Exception:
                pass
        self.withdraw()

    def show_all(self):
        was_hidden = self._hidden
        self._hidden = False
        try:
            self.deiconify()
            self.attributes("-topmost", bool(self.settings.get("always_on_top", False)))
            self.lift()
            self.focus_force()
        except Exception:
            pass
        self.after(50, self._repaint)
        for child in self._hidden_overlays:
            try:
                if child.winfo_exists():
                    child.deiconify()
                    child.lift()
            except Exception:
                pass
        self._hidden_overlays = []
        if self._pet_was_visible and self.pet_window is not None:
            self.pet_window.boss_show()
        self._pet_was_visible = False
        if was_hidden:
            tab = self._tabs.get(self._current_tab)
            if tab is not None and hasattr(tab, "on_show"):
                try:
                    tab.on_show()
                except Exception:
                    pass
            self.toast("我回来了", "ok", 2500)

    def toggle_hide(self):
        if self._hidden:
            self.show_all()
        else:
            self.hide_all()

    # ------------------------------------------------------------ 待办完成
    def set_todo_done(self, todo, done=True):
        if bool(todo.get("done")) == bool(done):
            return ""
        todo["done"] = bool(done)
        todo["done_at"] = time.time() if done else None
        self.mark_dirty(400)
        self._update_badges()
        return "完成了。"

    # ------------------------------------------------------------ 徽标
    def _update_badges(self):
        undone = sum(1 for todo in self.store.todos if not todo.get("done"))
        self.c_todo.configure(text=f"待办 {undone}" if undone else "")

    def online_label(self) -> str:
        seconds = self.store.stats().get("online", 0) + (time.time() - self._session_start)
        if seconds < 60:
            return "刚打开"
        minutes = int(seconds // 60)
        if minutes < 60:
            return f"{minutes} 分钟"
        return f"{minutes // 60} 小时 {minutes % 60} 分"

    # ------------------------------------------------------------ 收尾
    def force_close(self):
        """紧急退出：释放可能卡住输入焦点的菜单/对话框，再正常保存退出。"""
        try:
            self.grab_release()
        except Exception:
            pass
        for child in list(self.winfo_children()):
            if isinstance(child, tk.Toplevel):
                try:
                    child.grab_release()
                except Exception:
                    pass
                try:
                    child.destroy()
                except Exception:
                    pass
        self.on_close()

    def on_close(self):
        if self._closing:
            return
        self._closing = True
        self._breathe_on = False
        for job in (self._breathe_job, self._tick_job, self._slow_job):
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
        self._breathe_job = self._tick_job = self._slow_job = None
        for tab in self._tabs.values():
            if hasattr(tab, "flush"):
                try:
                    tab.flush()
                except Exception:
                    pass
        for child in self.winfo_children():
            if isinstance(child, tk.Toplevel) and hasattr(child, "_save"):
                try:
                    child._save()
                except Exception:
                    pass
        try:
            stats = self.store.stats()
            stats["online"] = stats.get("online", 0) + int(max(0, time.time() - self._session_start))
            self._save_pos()
            self.store.save(force=True)
        except Exception:
            pass
        try:
            self.hotkey.stop()
        except Exception:
            pass
        try:
            self.quit_hotkey.stop()
        except Exception:
            pass
        try:
            self.guard.release()
        except Exception:
            pass
        self._destroyed = True
        try:
            self.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------ 异常与截图
    def _append_error(self, text):
        try:
            log = config.data_dir() / "error.log"
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}]\n")
                handle.write(text)
        except Exception:
            pass

    def _log_exception(self):
        self._append_error(traceback.format_exc())

    def _on_callback_exception(self, exc, value, tb):
        """Tk 回调异常统一记日志，避免异常直接冒到主循环导致闪退。"""
        self._append_error("".join(traceback.format_exception(exc, value, tb)))
        try:
            self.toast("程序遇到一个小异常，已记录到 error.log", "warn", 6000)
        except Exception:
            pass

    def _take_shots(self):
        try:
            self.update_idletasks()
            self.update()
            if self._shots["main"]:
                self._grab(self, self._shots["main"])
            if self._shots["pet"]:
                if self.pet_window is None:
                    self.show_pet()
                self.pet_window.update_idletasks()
                self.pet_window.update()
                time.sleep(0.35)
                self._grab(self.pet_window, self._shots["pet"], key=pet_win.TRANSPARENT)
        except Exception:
            self._log_exception()
        finally:
            self.after(300, self.on_close)

    def _grab(self, window, path, key=None):
        """截取窗口本身。

        优先用 PrintWindow（Pillow 11+ 的 window 参数），这样即使窗口被别的
        置顶窗口挡住也能拍到；旧版本 Pillow 则退回按屏幕坐标裁剪。
        key 是透明色，截图时替换成浅色背景，方便预览。
        """
        from PIL import ImageGrab

        window.update_idletasks()
        window.update()
        try:
            image = ImageGrab.grab(window=window.winfo_id())
            if key:
                image = image.convert("RGBA")
                rgb = tuple(int(key[i:i + 2], 16) for i in (1, 3, 5))
                px = image.load()
                for y in range(image.height):
                    for x in range(image.width):
                        r, g, b, _a = px[x, y]
                        if (r, g, b) == rgb:
                            px[x, y] = (247, 249, 253, 255)
                image = image.convert("RGB")
            image.save(path)
            return
        except Exception:
            pass
        x, y = window.winfo_rootx(), window.winfo_rooty()
        w, h = window.winfo_width(), window.winfo_height()
        full = ImageGrab.grab()
        scale = full.width / max(1, self.winfo_screenwidth())
        box = (
            int(x * scale),
            int(y * scale),
            int((x + w) * scale),
            int((y + h) * scale),
        )
        full.crop(box).save(path)


def _arg_value(args, flag):
    if flag in args:
        index = args.index(flag)
        if index + 1 < len(args):
            return args[index + 1]
    return None


def main() -> int:
    args = sys.argv[1:]
    guard = single.SingleInstance(config.data_dir())
    if not guard.acquire():
        return 0
    try:
        app = App(
            guard,
            shot=_arg_value(args, "--shot"),
            shot_pet=_arg_value(args, "--shot-pet"),
            tab=_arg_value(args, "--tab"),
            mode=_arg_value(args, "--mode"),
        )
        if "--silent" in args:
            app.withdraw()
    except Exception:
        log = config.data_dir() / "error.log"
        try:
            with open(log, "a", encoding="utf-8") as handle:
                handle.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] 启动失败\n")
                handle.write(traceback.format_exc())
        except Exception:
            pass
        try:
            from tkinter import messagebox

            messagebox.showerror(config.APP_NAME, f"启动失败，详情见：\n{log}")
        except Exception:
            pass
        guard.release()
        return 1
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
