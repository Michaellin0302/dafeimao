"""待办：快速添加、优先级、截止日、勾掉。"""
from __future__ import annotations

import time
from datetime import date, datetime

import tkinter as tk
from tkinter import messagebox

from core import countdown, reminders, theme, widgets

PRIORITIES = {
    3: ("高", theme.RED, theme.RED_SOFT),
    2: ("中", theme.AMBER, theme.AMBER_SOFT),
    1: ("低", theme.MUTED, theme.BORDER_SOFT),
}


class CheckBox(tk.Canvas):
    """画出来的圆形勾选框，比 tk.Checkbutton 顺眼。"""

    def __init__(self, master, checked=False, command=None, bg=None):
        self._bg = bg or theme.CARD
        super().__init__(master, width=theme.px(22), height=theme.px(22), bg=self._bg, bd=0,
                         highlightthickness=0, cursor="hand2")
        self._checked = bool(checked)
        self._command = command
        self.bind("<Button-1>", lambda _e: self._command and self._command())
        self._draw()

    def _draw(self):
        self.delete("all")
        if self._checked:
            self.create_oval(2, 2, 20, 20, fill=theme.GREEN, outline=theme.GREEN)
            self.create_text(11, 11, text="✓", fill=theme.WHITE, font=theme.f(9, "bold"))
        else:
            self.create_oval(2, 2, 20, 20, fill=theme.WHITE, outline="#C9D3E2", width=2)
        if theme.SCALE != 1.0:
            self.scale("all", 0, 0, theme.SCALE, theme.SCALE)


class PriorityPicker(tk.Label):
    def __init__(self, master, value=2, bg=None, command=None):
        self._bg = bg or theme.CARD
        self._value = value
        self._command = command
        self._menu = None
        super().__init__(master, bg=self._bg, font=theme.f(8, "bold"), padx=9, pady=4,
                         cursor="hand2", bd=0)
        self._paint()
        self.bind("<Button-1>", self._open)

    def _paint(self):
        label, fg, bg = PRIORITIES.get(self._value, PRIORITIES[2])
        self.configure(text=f"{label}优先", fg=fg, bg=bg)

    def _open(self, _event=None):
        if self._menu is not None:
            try:
                self._menu.close()
            except Exception:
                pass
        rows = []
        for value in (3, 2, 1):
            label, fg, _bg = PRIORITIES[value]
            rows.append({
                "type": "item", "dot": fg, "text": f"{label}优先级",
                "hint": "当前" if value == self._value else "",
                "command": lambda v=value: self.set_value(v),
            })
        menu = widgets.ContextMenu(self, width=168)
        menu.set_rows(rows)
        self._menu = menu
        menu.show(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + theme.px(4))

    def set_value(self, value, notify=True):
        self._value = int(value)
        self._paint()
        if notify and self._command:
            self._command(self._value)

    @property
    def value(self):
        return self._value


class TodosTab(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.store = app.store
        self._filter = 1  # 默认只看未完成
        self._build()
        self.refresh()

    # ------------------------------------------------------------ 界面
    def _build(self):
        top = widgets.Card(self, padding=14)
        top.pack(fill="x")
        row = tk.Frame(top.body, bg=theme.CARD)
        row.pack(fill="x")

        self.entry = widgets.EntryBox(row, placeholder="今天要做点什么？", on_enter=self.add_todo)
        self.entry.pack(side="left", fill="x", expand=True, ipady=4)
        self.priority = PriorityPicker(row, value=2)
        self.priority.pack(side="left", padx=(8, 0))
        self.due = widgets.EntryBox(row, placeholder="截止 今天/周五", width=11,
                                    on_enter=self.add_todo)
        self.due.pack(side="left", padx=(8, 0), ipady=4)
        self.add_btn = widgets.FlatButton(row, "添加", kind="primary", padx=14, pady=5,
                                          command=self.add_todo)
        self.add_btn.pack(side="left", padx=(8, 0))

        remind_row = tk.Frame(top.body, bg=theme.CARD)
        remind_row.pack(fill="x", pady=(8, 0))
        tk.Label(remind_row, text="提醒", bg=theme.CARD, fg=theme.TEXT_SUB,
                 font=theme.f(8)).pack(side="left")
        self.remind_date = widgets.EntryBox(
            remind_row, placeholder="日期 明天/11-05", width=15, on_enter=self.add_todo,
        )
        self.remind_date.pack(side="left", padx=(8, 0), ipady=3)
        self.remind_time = widgets.EntryBox(
            remind_row, placeholder="时间 18:30", width=9, on_enter=self.add_todo,
        )
        self.remind_time.pack(side="left", padx=(6, 0), ipady=3)
        tk.Label(remind_row, text="留空不提醒 · 到点由团子提醒，不响铃",
                 bg=theme.CARD, fg=theme.MUTED, font=theme.f(8)).pack(side="left", padx=(10, 0))

        hint = tk.Label(top.body, text="截止日可以直接写：今天 / 明天 / 周五 / 11-08，不写也行；"
                                       "提醒精确到分钟",
                        bg=theme.CARD, fg=theme.MUTED, font=theme.f(8), anchor="w")
        hint.pack(fill="x", pady=(8, 0))

        bar = tk.Frame(self, bg=theme.BG)
        bar.pack(fill="x", pady=(12, 6))
        self.segment = widgets.Segmented(
            bar, ["未完成", "全部", "已完成"], active=0, bg=theme.BG,
            command=self._on_filter, )
        self.segment.pack(side="left")
        self.count_label = tk.Label(bar, text="", bg=theme.BG, fg=theme.MUTED, font=theme.f(8))
        self.count_label.pack(side="right")

        self.scroll = widgets.ScrollFrame(self, bg=theme.BG)
        self.scroll.pack(fill="both", expand=True)
        self.list_inner = self.scroll.inner

        foot = tk.Frame(self, bg=theme.BG)
        foot.pack(fill="x", pady=(8, 0))
        self.foot_label = tk.Label(foot, text="", bg=theme.BG, fg=theme.MUTED, font=theme.f(8))
        self.foot_label.pack(side="left")
        widgets.FlatButton(foot, "清除已完成", kind="ghost", size=8, padx=8, pady=3,
                           bg=theme.BG, command=self.clear_done).pack(side="right")

    # ------------------------------------------------------------ 数据
    def _visible_todos(self):
        todos = self.store.todos
        if self._filter == 1:
            todos = [t for t in todos if not t.get("done")]
        elif self._filter == 2:
            todos = [t for t in todos if t.get("done")]
        else:
            todos = list(todos)
        todos.sort(key=lambda t: (1 if t.get("done") else 0, t.get("order", 0)))
        return todos

    def _on_filter(self, index):
        self._filter = index
        self.refresh()

    def on_show(self):
        self.refresh()

    def add_todo(self):
        text = self.entry.get_value()
        if not text:
            self.app.toast("先写点什么吧", "warn", 2500)
            self.entry.focus_set()
            return
        due_raw = self.due.get_value()
        due = None
        if due_raw:
            due = countdown.parse_date_input(due_raw, date.today())
            if not due:
                self.app.toast("日期看不懂，可以写 今天 / 明天 / 周五 / 11-08", "warn", 4000)
                return
        try:
            remind_at = reminders.parse_optional_reminder(
                self.remind_date.get_value(), self.remind_time.get_value()
            )
        except ValueError as exc:
            self.app.toast(str(exc), "warn", 4500)
            return
        if remind_at and reminders.to_datetime(remind_at) <= datetime.now():
            self.app.toast("提醒时间要晚于现在", "warn", 3500)
            return
        orders = [float(t.get("order", 0)) for t in self.store.todos]
        order = (min(orders) - 1) if orders else 0
        todo = {
            "id": __import__("uuid").uuid4().hex[:8],
            "text": text,
            "done": False,
            "priority": self.priority.value,
            "due": due,
            "created": time.time(),
            "done_at": None,
            "order": order,
            "remind_at": remind_at,
            "reminded": False,
        }
        self.store.todos.append(todo)
        self.entry.clear()
        self.due.clear()
        self.remind_date.clear()
        self.remind_time.clear()
        self._filter = 1
        self.segment.select(0, notify=False)
        self.app.mark_dirty(400)
        self.app._update_badges()
        self.refresh()
        self.app.toast("记下了，到点让团子提醒你" if remind_at else "记下了", "ok", 2000)

    def toggle(self, todo):
        was_done = bool(todo.get("done"))
        msg = self.app.set_todo_done(todo, not was_done)
        if not todo["done"]:
            moment = reminders.to_datetime(todo.get("remind_at"))
            if moment is not None and moment > datetime.now():
                todo["reminded"] = False
        if msg:
            self.app.toast(msg, "ok", 4200)
        self.refresh()

    def delete(self, todo):
        if todo in self.store.todos:
            self.store.todos.remove(todo)
            self.app.mark_dirty(400)
            self.app._update_badges()
            self.refresh()

    def move(self, todo, delta):
        ordered = self._visible_todos()
        if todo not in ordered:
            return
        index = ordered.index(todo)
        target = index + delta
        if not (0 <= target < len(ordered)):
            return
        other = ordered[target]
        todo["order"], other["order"] = other.get("order", 0), todo.get("order", 0)
        self.app.mark_dirty(400)
        self.refresh()

    def clear_done(self):
        done = [t for t in self.store.todos if t.get("done")]
        if not done:
            self.app.toast("没有已完成的待办")
            return
        if not messagebox.askyesno("清除已完成", f"要清掉 {len(done)} 条已完成的待办吗？", parent=self):
            return
        self.store.todos = [t for t in self.store.todos if not t.get("done")]
        self.app.mark_dirty(400)
        self.app._update_badges()
        self.refresh()

    def edit(self, todo):
        TodoDialog(self, todo, on_save=lambda: self._after_edit())

    def _after_edit(self):
        self.app.mark_dirty(400)
        self.refresh()

    # ------------------------------------------------------------ 列表
    def refresh(self):
        for child in self.list_inner.winfo_children():
            child.destroy()
        todos = self._visible_todos()
        done_all = sum(1 for t in self.store.todos if t.get("done"))
        total = len(self.store.todos)
        self.count_label.configure(text=f"{len(todos)} 条")
        self.foot_label.configure(text=f"已完成 {done_all} / {total}")

        if not todos:
            text = {
                0: "还没有待办。上面写一条试试。",
                1: "未完成的都清空了，今天很可以。",
                2: "还没有完成的待办。",
            }[self._filter]
            box = tk.Frame(self.list_inner, bg=theme.BG)
            box.pack(fill="x", pady=40)
            tk.Label(box, text=text, bg=theme.BG, fg=theme.MUTED, font=theme.f(9)).pack()
            return

        for todo in todos:
            self._make_row(todo)

    def _make_row(self, todo):
        done = bool(todo.get("done"))
        card = tk.Frame(self.list_inner, bg=theme.CARD, highlightthickness=1,
                        highlightbackground=theme.BORDER)
        card.pack(fill="x", pady=(0, 6), padx=(0, 2))

        mark = CheckBox(card, checked=done, bg=theme.CARD, command=lambda: self.toggle(todo))
        mark.pack(side="left", padx=(12, 2), pady=10)

        right = tk.Frame(card, bg=theme.CARD)
        right.pack(side="right", padx=(0, 8))
        for text, command, kind in (
            ("↑", lambda: self.move(todo, -1), "ghost"),
            ("↓", lambda: self.move(todo, 1), "ghost"),
            ("改", lambda: self.edit(todo), "ghost"),
            ("×", lambda: self.delete(todo), "danger"),
        ):
            btn = widgets.FlatButton(right, text, kind=kind, size=8, padx=5, pady=2, command=command)
            btn.pack(side="left", padx=1)

        main = tk.Frame(card, bg=theme.CARD)
        main.pack(side="left", fill="x", expand=True, pady=9)
        text_label = tk.Label(main, text=todo.get("text", ""), bg=theme.CARD,
                              fg=theme.MUTED if done else theme.TEXT,
                              font=theme.f(10), anchor="w", justify="left",
                              wraplength=theme.px(520))
        text_label.pack(fill="x")
        text_label.bind("<Double-Button-1>", lambda _e: self.edit(todo))

        tags = tk.Frame(main, bg=theme.CARD)
        tags.pack(fill="x", pady=(3, 0))
        label, fg, bg = PRIORITIES.get(int(todo.get("priority") or 2), PRIORITIES[2])
        tk.Label(tags, text=f"{label}优先", bg=bg, fg=fg, font=theme.f(7, "bold"),
                 padx=6, pady=1).pack(side="left")
        due_text, due_kind = countdown.due_label(todo.get("due"), date.today())
        if due_text:
            color = {"overdue": theme.RED, "today": theme.AMBER, "tomorrow": theme.ACCENT}.get(
                due_kind, theme.MUTED
            )
            tk.Label(tags, text=f"截止 {due_text}", bg=theme.CARD, fg=color,
                     font=theme.f(7)).pack(side="left", padx=(8, 0))
        if todo.get("remind_at"):
            remind_text = reminders.format_reminder(todo.get("remind_at"))
            if remind_text:
                if todo.get("reminded"):
                    text, color = f"已提醒 {remind_text}", theme.MUTED
                else:
                    text, color = f"提醒 {remind_text}", theme.ACCENT
                tk.Label(tags, text=text, bg=theme.CARD, fg=color,
                         font=theme.f(7)).pack(side="left", padx=(8, 0))
        if done and todo.get("done_at"):
            tk.Label(tags, text="已完成", bg=theme.CARD, fg=theme.GREEN,
                     font=theme.f(7)).pack(side="left", padx=(8, 0))


class TodoDialog(tk.Toplevel):
    def __init__(self, master, todo, on_save):
        super().__init__(master)
        self.app = getattr(master, "app", None)
        self.todo = todo
        self.on_save = on_save
        self.overrideredirect(True)
        self.configure(bg=theme.BORDER)
        self.attributes("-topmost", True)

        outer = tk.Frame(self, bg=theme.CARD)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        head = tk.Frame(outer, bg=theme.CARD)
        head.pack(fill="x", padx=16, pady=(12, 0))
        tk.Label(head, text="编辑待办", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.f(10, "bold")).pack(side="left")

        body = tk.Frame(outer, bg=theme.CARD)
        body.pack(fill="x", padx=16, pady=(10, 0))
        self.text = widgets.EntryBox(body, placeholder="要做的事", width=34)
        self.text.pack(fill="x", ipady=4)
        self.text.set_value(todo.get("text", ""))

        row = tk.Frame(body, bg=theme.CARD)
        row.pack(fill="x", pady=(8, 0))
        self.priority = PriorityPicker(row, value=int(todo.get("priority") or 2))
        self.priority.pack(side="left")
        self.due = widgets.EntryBox(row, placeholder="截止 今天/周五", width=11)
        self.due.pack(side="left", padx=(8, 0), ipady=4)
        if todo.get("due"):
            self.due.set_value(todo.get("due"))

        remind_row = tk.Frame(body, bg=theme.CARD)
        remind_row.pack(fill="x", pady=(8, 0))
        tk.Label(remind_row, text="提醒", bg=theme.CARD, fg=theme.TEXT_SUB,
                 font=theme.f(8)).pack(side="left")
        self.remind_date = widgets.EntryBox(remind_row, placeholder="日期 11-05", width=14)
        self.remind_date.pack(side="left", padx=(8, 0), ipady=4)
        self.remind_time = widgets.EntryBox(remind_row, placeholder="时间 18:30", width=9)
        self.remind_time.pack(side="left", padx=(6, 0), ipady=4)
        moment = reminders.to_datetime(todo.get("remind_at"))
        if moment is not None:
            self.remind_date.set_value(f"{moment:%Y-%m-%d}")
            self.remind_time.set_value(f"{moment:%H:%M}")

        self.error = tk.Label(body, text="", bg=theme.CARD, fg=theme.RED,
                              font=theme.f(8), anchor="w")
        self.error.pack(fill="x", pady=(6, 0))

        foot = tk.Frame(outer, bg=theme.CARD)
        foot.pack(fill="x", padx=16, pady=(14, 14))
        widgets.FlatButton(foot, "取消", kind="ghost", padx=12, pady=5,
                           command=self.destroy).pack(side="right")
        widgets.FlatButton(foot, "保存", kind="primary", padx=14, pady=5,
                           command=self.save).pack(side="right", padx=(0, 8))

        width, height = theme.px(400), theme.px(270)
        self.geometry(f"{width}x{height}")
        try:
            parent = master.winfo_toplevel()
            x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
            self.geometry(f"+{max(0, x)}+{max(0, y)}")
        except Exception:
            pass
        self.attributes("-topmost", True)
        # 不抢全局 grab：万一把弹窗拖到后面，主窗口仍然能点“×”退出。
        self.after(50, self._raise)
        self.after(200, self._raise)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.bind("<Return>", lambda _e: self.save())

    def _raise(self):
        try:
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _set_error(self, text: str):
        self.error.configure(text=text)

    def save(self):
        text = self.text.get_value()
        if not text:
            self._set_error("待办内容不能为空")
            return
        due_raw = self.due.get_value()
        due = None
        if due_raw:
            due = countdown.parse_date_input(due_raw, date.today())
            if not due:
                self._set_error("截止日期看不懂，可以写 今天 / 周五 / 11-08")
                return
        try:
            remind_at = reminders.parse_optional_reminder(
                self.remind_date.get_value(), self.remind_time.get_value()
            )
        except ValueError as exc:
            self._set_error(str(exc))
            return
        old_remind = self.todo.get("remind_at")
        if (remind_at and remind_at != old_remind
                and reminders.to_datetime(remind_at) <= datetime.now()):
            self._set_error("提醒时间要晚于现在")
            return
        self.todo["text"] = text
        self.todo["priority"] = self.priority.value
        self.todo["due"] = due
        if remind_at != old_remind:
            self.todo["reminded"] = False
        self.todo["remind_at"] = remind_at
        self.on_save()
        self.destroy()
