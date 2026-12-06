"""设置页：作息、提醒、界面、桌宠、数据。"""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import date, time as dtime

import tkinter as tk
from tkinter import filedialog, messagebox

from core import config, countdown, pet as pet_core, store as store_mod, theme, widgets

WEEK_LABELS = [("一", 1), ("二", 2), ("三", 3), ("四", 4), ("五", 5), ("六", 6), ("日", 7)]


class SettingsTab(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.store = app.store
        self._day_buttons = {}
        self._remind_buttons = {}
        self._skin_buttons = {}
        self._theme_buttons = {}
        self._font_buttons = {}
        self.scroll = widgets.ScrollFrame(self, bg=theme.BG)
        self.scroll.pack(fill="both", expand=True)
        self.body = tk.Frame(self.scroll.inner, bg=theme.BG)
        self.body.pack(fill="both", expand=True, padx=(0, 8), pady=(0, 8))
        self._build()
        self.refresh()

    # ------------------------------------------------------------ 构建
    def _build(self):
        columns = tk.Frame(self.body, bg=theme.BG)
        columns.pack(fill="both", expand=True)
        left = tk.Frame(columns, bg=theme.BG)
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        right = tk.Frame(columns, bg=theme.BG)
        right.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self._build_schedule(left)
        self._build_reminders(left)
        self._build_ui_section(left)
        self._build_pet_section(right)
        self._build_data_section(right)
        self._build_about(right)

    def _section(self, parent, title, hint=""):
        card = widgets.Card(parent, padding=16)
        card.pack(fill="x", pady=(0, 12))
        head = tk.Frame(card.body, bg=theme.CARD)
        head.pack(fill="x")
        tk.Label(head, text=title, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.f(11, "bold")).pack(side="left")
        if hint:
            tk.Label(head, text=hint, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.f(8)).pack(side="left", padx=(10, 0), pady=(2, 0))
        return card.body

    def _row(self, parent, title, hint=""):
        row = tk.Frame(parent, bg=theme.CARD)
        row.pack(fill="x", pady=5)
        left = tk.Frame(row, bg=theme.CARD)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, bg=theme.CARD, fg=theme.TEXT,
                 font=theme.f(9), anchor="w").pack(fill="x")
        if hint:
            tk.Label(left, text=hint, bg=theme.CARD, fg=theme.MUTED,
                     font=theme.f(8), anchor="w").pack(fill="x")
        right = tk.Frame(row, bg=theme.CARD)
        right.pack(side="right")
        return right

    # ------------------------------------------------------------ 作息
    def _time_row(self, body, label, toggle=False):
        row = tk.Frame(body, bg=theme.CARD)
        row.pack(fill="x", pady=6)
        tk.Label(row, text=label, bg=theme.CARD, fg=theme.TEXT, font=theme.f(9),
                 width=3, anchor="w").pack(side="left")
        start = widgets.EntryBox(row, width=6)
        start.pack(side="left", padx=(4, 4), ipady=2)
        tk.Label(row, text="–", bg=theme.CARD, fg=theme.MUTED,
                 font=theme.f(9)).pack(side="left")
        end = widgets.EntryBox(row, width=6)
        end.pack(side="left", padx=(4, 0), ipady=2)
        if toggle:
            self.lunch_toggle = widgets.ToggleSwitch(row, value=True, command=self._toggle_lunch)
            self.lunch_toggle.pack(side="right", padx=(10, 0))
        for entry in (start, end):
            entry.bind("<FocusOut>", self._apply_times)
            entry.bind("<Return>", self._apply_times)
        return start, end

    def _build_schedule(self, parent):
        body = self._section(parent, "作息时间", "上午、午休、下午分开设置")
        self.entry_morning_start, self.entry_morning_end = self._time_row(body, "上午")
        self.entry_lunch_start, self.entry_lunch_end = self._time_row(body, "午休", toggle=True)
        self.entry_afternoon_start, self.entry_afternoon_end = self._time_row(body, "下午")

        tk.Label(body, text="格式 09:00；上午下班到下午上班之间算休息，不计入工时。",
                 bg=theme.CARD, fg=theme.MUTED, font=theme.f(8), anchor="w").pack(fill="x", pady=(2, 0))

        days = tk.Frame(body, bg=theme.CARD)
        days.pack(fill="x", pady=(8, 2))
        tk.Label(days, text="工作日", bg=theme.CARD, fg=theme.TEXT, font=theme.f(9)).pack(side="left")
        day_box = tk.Frame(days, bg=theme.CARD)
        day_box.pack(side="left", padx=(12, 0))
        for label, value in WEEK_LABELS:
            btn = widgets.FlatButton(day_box, label, kind="ghost", size=8, padx=9, pady=3,
                                     command=lambda v=value: self._toggle_day(v))
            btn.pack(side="left", padx=2)
            self._day_buttons[value] = btn

        override = tk.Frame(body, bg=theme.CARD)
        override.pack(fill="x", pady=(10, 0))
        tk.Label(override, text="今天", bg=theme.CARD, fg=theme.TEXT, font=theme.f(9)).pack(side="left")
        self.today_segment = widgets.Segmented(override, ["按正常", "今天休息", "今天加班"],
                                              active=0, bg=theme.CARD, command=self._set_override)
        self.today_segment.pack(side="left", padx=(12, 0))
        self.today_hint = tk.Label(override, text="", bg=theme.CARD, fg=theme.MUTED, font=theme.f(8))
        self.today_hint.pack(side="left", padx=(10, 0))

    # ------------------------------------------------------------ 提醒
    def _build_reminders(self, parent):
        body = self._section(parent, "下班提醒", "快下班的时候轻轻提醒一下")
        row = tk.Frame(body, bg=theme.CARD)
        row.pack(fill="x", pady=2)
        tk.Label(row, text="提前", bg=theme.CARD, fg=theme.TEXT, font=theme.f(9)).pack(side="left")
        chips = tk.Frame(row, bg=theme.CARD)
        chips.pack(side="left", padx=(12, 0))
        for minute in (30, 15, 10, 5, 1):
            btn = widgets.FlatButton(chips, f"{minute} 分钟", kind="ghost", size=8, padx=8, pady=3,
                                     command=lambda m=minute: self._toggle_remind(m))
            btn.pack(side="left", padx=2)
            self._remind_buttons[minute] = btn

    # ------------------------------------------------------------ 界面
    def _build_ui_section(self, parent):
        body = self._section(parent, "界面")
        row = self._row(body, "外观", "跟随系统 / 浅色 / 深色 / 暖纸，切换后重启生效")
        theme_box = tk.Frame(row, bg=theme.CARD)
        theme_box.pack(side="right")
        for key, label in (("system", "跟随系统"), ("light", "浅色"),
                           ("dark", "深色"), ("warm", "暖纸")):
            btn = widgets.FlatButton(theme_box, label, kind="ghost", size=8, padx=7, pady=2,
                                     command=lambda k=key: self._set_theme(k))
            btn.pack(side="left", padx=(0, 3))
            self._theme_buttons[key] = btn

        row = self._row(body, "字体", "楷体 / 文楷 / 小赖 / 雅黑，切换后重启生效")
        font_box = tk.Frame(row, bg=theme.CARD)
        font_box.pack(side="right")
        for key, (label, _families) in theme.FONT_CHOICES.items():
            btn = widgets.FlatButton(font_box, label, kind="ghost", size=8, padx=6, pady=2,
                                     command=lambda k=key: self._set_font(k))
            btn.pack(side="left", padx=(0, 3))
            self._font_buttons[key] = btn

        row = self._row(body, "窗口置顶", "一直待在最前面，不会被工作窗口挡住")
        self.pin_toggle = widgets.ToggleSwitch(row, value=True, command=self._toggle_pin)
        self.pin_toggle.pack(side="right")

        row = self._row(body, "启动时收成小标签", "打开程序时只显示倒计时那一小块")
        self.start_compact = widgets.ToggleSwitch(row, value=True, command=self._toggle_start_compact)
        self.start_compact.pack(side="right")

        row = self._row(body, "显示桌宠", "让团子在桌面上待着")
        self.pet_visible = widgets.ToggleSwitch(row, value=True, command=self._toggle_pet_visible)
        self.pet_visible.pack(side="right")

    # ------------------------------------------------------------ 桌宠
    def _build_pet_section(self, parent):
        body = self._section(parent, "桌宠", "摸摸它、陪它玩，慢慢升级")
        row = self._row(body, "名字", "最多 8 个字")
        self.name_entry = widgets.EntryBox(row, width=10)
        self.name_entry.pack(side="right", ipady=2)
        self.name_entry.bind("<Return>", self._apply_name)
        self.name_entry.bind("<FocusOut>", self._apply_name)

        skins = tk.Frame(body, bg=theme.CARD)
        skins.pack(fill="x", pady=(10, 2))
        tk.Label(skins, text="皮肤", bg=theme.CARD, fg=theme.TEXT, font=theme.f(9)).pack(anchor="w")
        skin_box = tk.Frame(skins, bg=theme.CARD)
        skin_box.pack(fill="x", pady=(6, 0))
        for skin_id, info in pet_core.SKINS.items():
            btn = widgets.FlatButton(skin_box, info["name"], kind="ghost", size=8, padx=10, pady=3,
                                     command=lambda s=skin_id: self._set_skin(s))
            btn.pack(side="left", padx=(0, 6))
            self._skin_buttons[skin_id] = btn

        self.pet_info = tk.Label(body, text="", bg=theme.CARD, fg=theme.MUTED,
                                 font=theme.f(8), anchor="w")
        self.pet_info.pack(fill="x", pady=(10, 0))

    # ------------------------------------------------------------ 数据
    def _build_data_section(self, parent):
        body = self._section(parent, "数据", "所有东西都存在本机的一个 JSON 里")
        path = str(self.store.path)
        short = path if len(path) <= 52 else "…" + path[-48:]
        path_label = tk.Label(body, text=short, bg=theme.CARD, fg=theme.TEXT_SUB, font=theme.f(8),
                              anchor="w", wraplength=theme.px(330), justify="left")
        path_label.pack(fill="x", pady=(2, 8))
        widgets.Tooltip(path_label, path)
        row = tk.Frame(body, bg=theme.CARD)
        row.pack(fill="x")
        widgets.FlatButton(row, "打开数据文件夹", kind="soft", size=8, padx=10, pady=4,
                           command=self.app.open_data_folder).pack(side="left")
        widgets.FlatButton(row, "导出备份", kind="ghost", size=8, padx=10, pady=4,
                           command=self._export).pack(side="left", padx=(8, 0))
        widgets.FlatButton(row, "导入备份", kind="ghost", size=8, padx=10, pady=4,
                           command=self._import).pack(side="left", padx=(8, 0))
        widgets.FlatButton(row, "恢复默认", kind="danger", size=8, padx=10, pady=4,
                           command=self._reset).pack(side="right")

    def _build_about(self, parent):
        body = self._section(parent, "关于")
        tk.Label(
            body,
            text=f"大肥猫 v{config.VERSION} · {config.TAGLINE}\n"
                 "数据只保存在本机，不联网、不上传。\n"
                 "快捷键：Ctrl+Shift+H 隐藏窗口；再按一次回来。",
            bg=theme.CARD, fg=theme.TEXT_SUB, font=theme.f(9), justify="left", anchor="w",
        ).pack(fill="x")
        self.hotkey_label = tk.Label(body, text="", bg=theme.CARD, fg=theme.MUTED,
                                     font=theme.f(8), anchor="w")
        self.hotkey_label.pack(fill="x", pady=(8, 0))

    # ------------------------------------------------------------ 刷新
    def on_show(self):
        self.refresh()

    def refresh(self):
        settings = self.app.settings
        times = countdown.settings_times(settings)
        self.entry_morning_start.set_value(countdown.fmt_hm(times["morning_start"]))
        self.entry_morning_end.set_value(countdown.fmt_hm(times["morning_end"]))
        self.entry_lunch_start.set_value(countdown.fmt_hm(times["lunch_start"]))
        self.entry_lunch_end.set_value(countdown.fmt_hm(times["lunch_end"]))
        self.entry_afternoon_start.set_value(countdown.fmt_hm(times["afternoon_start"]))
        self.entry_afternoon_end.set_value(countdown.fmt_hm(times["afternoon_end"]))
        lunch_on = bool(settings.get("lunch_enabled", True))
        self.lunch_toggle.set(lunch_on)
        for entry in (self.entry_lunch_start, self.entry_lunch_end):
            entry.configure(state="normal" if lunch_on else "disabled")

        workdays = settings.get("workdays") or []
        for value, btn in self._day_buttons.items():
            active = value in workdays
            btn._kind = "soft" if active else "ghost"
            btn.configure(bg=theme.ACCENT_SOFT if active else theme.CARD,
                          fg=theme.ACCENT if active else theme.MUTED)

        reminders = settings.get("remind_minutes") or []
        for minute, btn in self._remind_buttons.items():
            active = minute in reminders
            btn._kind = "soft" if active else "ghost"
            btn.configure(bg=theme.ACCENT_SOFT if active else theme.CARD,
                          fg=theme.ACCENT if active else theme.MUTED)

        self.pin_toggle.set(bool(settings.get("always_on_top", False)))
        current_theme = settings.get("theme", "system")
        for key, btn in self._theme_buttons.items():
            if key == current_theme:
                btn.configure(fg=theme.ACCENT)
            else:
                btn.configure(fg=theme.TEXT_SUB)
        current_font = settings.get("font", "kaiti")
        for key, btn in self._font_buttons.items():
            if key == current_font:
                btn.configure(fg=theme.ACCENT)
            else:
                btn.configure(fg=theme.TEXT_SUB)
        self.start_compact.set(bool(settings.get("start_compact", True)))
        self.pet_visible.set(self.app.pet_window is not None and self.app.pet_window.visible)

        today = date.today().isoformat()
        override = (settings.get("overrides") or {}).get(today)
        self.today_segment.select({"off": 1, "work": 2}.get(override, 0), notify=False)
        normal = countdown.is_workday(date.today(), {"workdays": workdays, "overrides": {}})
        self.today_hint.configure(
            text=("本来今天要上班" if normal else "本来今天休息") +
                 ("，已设为休息" if override == "off" else "，已设为加班" if override == "work" else "")
        )

        pet = self.store.pet
        self.name_entry.set_value(pet.get("name", "团子"))
        level, cur, need = pet_core.level_progress(pet.get("exp", 0))
        self.pet_info.configure(
            text=f"Lv.{level} · 经验 {int(cur)}/{int(need)} · 被摸 {pet.get('affection', 0)} 次"
        )
        available = pet_core.skins_available(pet.get("exp", 0))
        for skin_id, btn in self._skin_buttons.items():
            unlocked = skin_id in available
            current = pet.get("skin") == skin_id
            btn._kind = "soft" if current else "ghost"
            btn.configure(
                bg=theme.ACCENT_SOFT if current else theme.CARD,
                fg=theme.ACCENT if current else (theme.TEXT if unlocked else theme.MUTED),
            )
            btn.set_enabled(unlocked)
            btn.set_text(pet_core.SKINS[skin_id]["name"] +
                         ("" if unlocked else f" · Lv.{pet_core.SKIN_UNLOCK[skin_id]}"))

        self.hotkey_label.configure(
            text=f"全局热键：{self.app.hotkey.describe()}"
        )

    # ------------------------------------------------------------ 应用
    def _mark(self):
        self.app.mark_dirty(400)
        self.app._paint_clock(self.app.state)

    def _apply_times(self, _event=None):
        settings = self.app.settings
        morning_start = countdown.parse_hm(self.entry_morning_start.get_value(), dtime(9, 0))
        morning_end = countdown.parse_hm(self.entry_morning_end.get_value(), dtime(12, 0))
        lunch_start = countdown.parse_hm(self.entry_lunch_start.get_value(), dtime(12, 0))
        lunch_end = countdown.parse_hm(self.entry_lunch_end.get_value(), dtime(13, 30))
        afternoon_start = countdown.parse_hm(self.entry_afternoon_start.get_value(), dtime(13, 30))
        afternoon_end = countdown.parse_hm(self.entry_afternoon_end.get_value(), dtime(18, 0))

        if not morning_start < morning_end:
            self.app.toast("上午下班要晚于上午上班", "warn", 3500)
            self.refresh()
            return
        if not afternoon_start < afternoon_end:
            self.app.toast("下午下班要晚于下午上班", "warn", 3500)
            self.refresh()
            return
        if morning_end > afternoon_start:
            self.app.toast("上午下班不要晚于下午上班", "warn", 3500)
            self.refresh()
            return
        if settings.get("lunch_enabled", True) and not (
            morning_end <= lunch_start < lunch_end <= afternoon_start
        ):
            self.app.toast("午休要安排在上下午之间", "warn", 3500)
            self.refresh()
            return

        settings["morning_start"] = countdown.fmt_hm(morning_start)
        settings["morning_end"] = countdown.fmt_hm(morning_end)
        settings["lunch_start"] = countdown.fmt_hm(lunch_start)
        settings["lunch_end"] = countdown.fmt_hm(lunch_end)
        settings["afternoon_start"] = countdown.fmt_hm(afternoon_start)
        settings["afternoon_end"] = countdown.fmt_hm(afternoon_end)
        self._mark()
        self.refresh()
        self.app.refresh_current()

    def _toggle_lunch(self, value):
        self.app.settings["lunch_enabled"] = bool(value)
        for entry in (self.entry_lunch_start, self.entry_lunch_end):
            entry.configure(state="normal" if value else "disabled")
        self._mark()

    def _toggle_day(self, value):
        workdays = list(self.app.settings.get("workdays") or [])
        if value in workdays:
            if len(workdays) == 1:
                self.app.toast("至少留一个工作日", "warn", 2500)
                return
            workdays.remove(value)
        else:
            workdays.append(value)
            workdays.sort()
        self.app.settings["workdays"] = workdays
        self._mark()
        self.refresh()

    def _set_override(self, index):
        today = date.today().isoformat()
        overrides = self.app.settings.setdefault("overrides", {})
        if index == 0:
            overrides.pop(today, None)
        elif index == 1:
            overrides[today] = "off"
        else:
            overrides[today] = "work"
        # 只保留最近 90 天的例外记录
        if len(overrides) > 90:
            for key in sorted(overrides.keys())[:-90]:
                overrides.pop(key, None)
        self._mark()
        self.refresh()
        self.app.refresh_current()

    def _toggle_pin(self, value):
        self.app.settings["always_on_top"] = bool(value)
        self.app.attributes("-topmost", bool(value))
        self.app._refresh_pin_button()
        self._mark()

    def _set_theme(self, name):
        self.app.settings["theme"] = name
        self._mark()
        self.refresh()
        self.app.toast("主题已保存，下次启动大肥猫生效", "ok", 3500)

    def _set_font(self, name):
        self.app.settings["font"] = name
        self._mark()
        self.refresh()
        self.app.toast("字体已保存，下次启动大肥猫生效", "ok", 3500)

    def _toggle_start_compact(self, value):
        self.app.settings["start_compact"] = bool(value)
        self._mark()

    def _toggle_pet_visible(self, value):
        if value:
            self.app.show_pet()
        else:
            self.app.hide_pet()
        self._mark()

    def _toggle_remind(self, minute):
        reminders = list(self.app.settings.get("remind_minutes") or [])
        if minute in reminders:
            reminders.remove(minute)
        else:
            reminders.append(minute)
            reminders.sort()
        self.app.settings["remind_minutes"] = reminders
        self._mark()
        self.refresh()

    def _apply_name(self, _event=None):
        name = self.name_entry.get_value()
        if not name:
            self.name_entry.set_value(self.store.pet.get("name", "团子"))
            return
        self.store.pet["name"] = pet_core.set_name(self.store.pet, name)
        self.app.pet_say("我记住啦", 2500)
        self._mark()

    def _set_skin(self, skin_id):
        if skin_id not in pet_core.skins_available(self.store.pet.get("exp", 0)):
            return
        self.store.pet["skin"] = skin_id
        if self.app.pet_window is not None:
            self.app.pet_window.apply_skin(skin_id)
        self._mark()
        self.refresh()

    # ------------------------------------------------------------ 数据操作
    def _export(self):
        path = filedialog.asksaveasfilename(
            parent=self,
            title="导出备份",
            defaultextension=".json",
            initialfile=f"dafeimao-backup-{time.strftime('%Y%m%d')}.json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        try:
            self.app.save_now()
            shutil.copy2(str(self.store.path), path)
            self.app.toast(f"已导出到 {path}", "ok", 5000)
        except Exception as exc:
            self.app.toast(f"导出失败：{exc}", "danger", 5000)

    def _import(self):
        path = filedialog.askopenfilename(parent=self, title="选择备份文件",
                                          filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            raw = json.loads(open(path, "r", encoding="utf-8").read())
            if not isinstance(raw, dict) or "settings" not in raw:
                raise ValueError("这不像是大肥猫的备份")
        except Exception as exc:
            self.app.toast(f"导入失败：{exc}", "danger", 5000)
            return
        if not messagebox.askyesno("导入备份", "导入会覆盖当前所有数据，确定吗？", parent=self):
            return
        try:
            backup = self.store.path.with_name(f"data.before-import-{int(time.time())}.json")
            if self.store.path.exists():
                shutil.copy2(str(self.store.path), str(backup))
            shutil.copy2(path, str(self.store.path))
            messagebox.showinfo("导入完成", "数据已导入，请重启大肥猫后生效。", parent=self)
        except Exception as exc:
            self.app.toast(f"导入失败：{exc}", "danger", 5000)

    def _reset(self):
        if not messagebox.askyesno("恢复默认", "所有便笺、待办和团子都会重置，确定吗？", parent=self):
            return
        self.store.data = store_mod.default_data()
        self.store.save(force=True)
        messagebox.showinfo("已恢复默认", "数据已重置，请重启大肥猫。", parent=self)
