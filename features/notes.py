"""便笺：左边一列，右边一张纸，自动保存。"""
from __future__ import annotations

import time
import uuid

import tkinter as tk
from tkinter import messagebox

from core import theme, widgets


def _stamp(ts) -> str:
    try:
        return time.strftime("%m-%d %H:%M", time.localtime(float(ts)))
    except Exception:
        return ""


class NotesTab(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=theme.BG)
        self.app = app
        self.store = app.store
        self.current_id = None
        self._save_after = None
        self._loading = False
        self._list_rows = {}

        outer = tk.Frame(self, bg=theme.BG)
        outer.pack(fill="both", expand=True)

        left = tk.Frame(outer, bg=theme.CARD, width=238,
                        highlightthickness=1, highlightbackground=theme.BORDER)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        head = tk.Frame(left, bg=theme.CARD)
        head.pack(fill="x", padx=14, pady=(14, 8))
        tk.Label(head, text="便笺", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.f(11, "bold")).pack(side="left")
        widgets.FlatButton(head, "＋ 新建", kind="soft", size=8, padx=8, pady=2,
                           command=self.new_note).pack(side="right")

        self.list_scroll = widgets.ScrollFrame(left, bg=theme.CARD)
        self.list_scroll.pack(fill="both", expand=True, padx=(8, 4), pady=(0, 10))
        self.list_inner = self.list_scroll.inner

        self.editor = tk.Frame(outer, bg=theme.CARD,
                               highlightthickness=1, highlightbackground=theme.BORDER)
        self.editor.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self._build_editor()
        self.refresh_list()

    # ------------------------------------------------------------ 编辑器
    def _build_editor(self):
        head = tk.Frame(self.editor, bg=theme.CARD)
        head.pack(fill="x", padx=16, pady=(14, 0))

        self.title_var = tk.StringVar()
        self.title_entry = tk.Entry(
            head, textvariable=self.title_var, font=theme.f(14, "bold"),
            bg=theme.CARD, fg=theme.TEXT, relief="flat", bd=0,
            highlightthickness=0, insertbackground=theme.TEXT,
        )
        self.title_entry.pack(fill="x")
        self.title_var.trace_add("write", lambda *_a: self._on_title())

        tools = tk.Frame(self.editor, bg=theme.CARD)
        tools.pack(fill="x", padx=16, pady=(6, 8))

        self._color_buttons = {}
        for key, tint, accent in theme.NOTE_COLORS:
            dot = tk.Canvas(tools, width=20, height=20, bg=theme.CARD, bd=0,
                            highlightthickness=0, cursor="hand2")
            dot.pack(side="left", padx=(0, 4))
            dot.bind("<Button-1>", lambda _e, k=key: self.set_color(k))
            self._color_buttons[key] = dot
        self._paint_color_dots()

        self.float_btn = widgets.FlatButton(tools, "浮窗", kind="ghost", size=8, padx=8, pady=3,
                                            command=self.float_note)
        self.float_btn.pack(side="right")
        self.delete_btn = widgets.FlatButton(tools, "删除", kind="danger", size=8, padx=8, pady=3,
                                             command=self.delete_note)
        self.delete_btn.pack(side="right", padx=(0, 6))

        wrap = tk.Frame(self.editor, bg=theme.CARD)
        wrap.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self.text = tk.Text(
            wrap, bg=theme.CARD, fg=theme.TEXT, font=theme.f(10),
            relief="flat", bd=0, highlightthickness=0, wrap="word",
            insertbackground=theme.TEXT, selectbackground=theme.ACCENT_SOFT,
            selectforeground=theme.TEXT, padx=8, pady=6, spacing1=2, spacing3=5,
            undo=True, height=10, width=40,
        )
        self.text.pack(fill="both", expand=True)
        self.text.bind("<<Modified>>", self._on_modified)

        foot = tk.Frame(self.editor, bg=theme.CARD)
        foot.pack(fill="x", side="bottom", padx=16, pady=(0, 10), before=wrap)
        self.foot_left = tk.Label(foot, text="", bg=theme.CARD, fg=theme.MUTED, font=theme.f(8))
        self.foot_left.pack(side="left")
        self.foot_right = tk.Label(foot, text="", bg=theme.CARD, fg=theme.MUTED, font=theme.f(8))
        self.foot_right.pack(side="right")

    # ------------------------------------------------------------ 列表
    def refresh_list(self):
        for child in self.list_inner.winfo_children():
            child.destroy()
        self._list_rows = {}
        notes = sorted(self.store.notes, key=lambda n: n.get("updated", 0), reverse=True)
        if not notes:
            widgets.empty_hint(self.list_inner, "还没有便笺\n点右上角「新建」写一张",
                               bg=theme.CARD).pack(anchor="w", padx=8, pady=14)
        for note in notes:
            self._make_row(note)
        if self.current_id is None and notes:
            self.select(note_id=notes[0]["id"])
        elif self.current_id and not any(n["id"] == self.current_id for n in notes):
            self.current_id = notes[0]["id"] if notes else None
            if self.current_id:
                self.select(note_id=self.current_id)
        self._paint_rows()
        self._paint_color_dots()
        self._update_editor_state()

    def _make_row(self, note):
        row = tk.Frame(self.list_inner, bg=theme.CARD, cursor="hand2")
        row.pack(fill="x", padx=4, pady=1)
        _tint, accent = theme.NOTE_TINT.get(note.get("color"), theme.NOTE_COLORS[0][1:])
        bar = tk.Frame(row, width=3, bg=accent)
        bar.pack(side="left", fill="y")
        content = tk.Frame(row, bg=theme.CARD)
        content.pack(side="left", fill="x", expand=True, padx=(8, 6), pady=7)
        title = note.get("title") or "无标题"
        title_label = tk.Label(content, text=title, bg=theme.CARD, fg=theme.TEXT,
                               font=theme.f(9, "bold"), anchor="w")
        title_label.pack(fill="x")
        body = (note.get("body") or "").replace("\n", " ").strip()
        preview = (body[:18] + ("…" if len(body) > 18 else "")) if body else "空白便笺"
        preview_label = tk.Label(content, text=preview, bg=theme.CARD, fg=theme.MUTED,
                                 font=theme.f(8), anchor="w")
        preview_label.pack(fill="x")
        tk.Label(content, text=_stamp(note.get("updated")), bg=theme.CARD, fg=theme.MUTED,
                 font=theme.f(7)).pack(anchor="w", pady=(2, 0))
        for widget in (row, content, title_label, preview_label):
            widget.bind("<Button-1>", lambda _e, nid=note.get("id"): self.select(note_id=nid))
        self._list_rows[note.get("id")] = (row, content, title_label, preview_label)

    def _paint_rows(self):
        for note_id, (row, content, title_label, preview_label) in self._list_rows.items():
            selected = note_id == self.current_id
            bg = theme.ACCENT_SOFT if selected else theme.CARD
            for widget in (row, content, title_label, preview_label):
                widget.configure(bg=bg)
            title_label.configure(fg=theme.ACCENT if selected else theme.TEXT)

    def _update_editor_state(self):
        has_note = self.current_id is not None
        state = "normal" if has_note else "disabled"
        note = self._find(self.current_id) if self.current_id else None
        tint = theme.NOTE_TINT.get((note or {}).get("color", ""), ("#FFFFFF", ""))[0] if note else theme.CARD
        self.text.configure(state=state, bg=tint)
        self.title_entry.configure(state=state)
        for dot in self._color_buttons.values():
            dot.configure(cursor="hand2" if has_note else "arrow")
        for button in (self.float_btn, self.delete_btn):
            button.set_enabled(has_note)

    def _paint_color_dots(self):
        note = self._find(self.current_id) if self.current_id else None
        active = (note or {}).get("color", "yellow")
        for key, tint, accent in theme.NOTE_COLORS:
            dot = self._color_buttons.get(key)
            if dot is None:
                continue
            dot.delete("all")
            if key == active:
                dot.create_oval(1, 1, 19, 19, outline=accent)
                dot.create_oval(4, 4, 16, 16, fill=tint, outline=accent)
            else:
                dot.create_oval(4, 4, 16, 16, fill=tint, outline="#D5DBE6")

    # ------------------------------------------------------------ 选择 / 编辑
    def select(self, note_id):
        if note_id == self.current_id:
            self._paint_rows()
            return
        self.save_current(immediate=True)
        note = self._find(note_id)
        if note is None:
            return
        self.current_id = note_id
        self._loading = True
        self.title_var.set(note.get("title", ""))
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", note.get("body", ""))
        self.text.edit_modified(False)
        self._loading = False
        self.foot_right.configure(text=f"{len(note.get('body', ''))} 字")
        self.foot_left.configure(text=f"编辑于 {_stamp(note.get('updated'))}")
        self._paint_rows()
        self._paint_color_dots()
        self._update_editor_state()

    def _find(self, note_id):
        for note in self.store.notes:
            if note.get("id") == note_id:
                return note
        return None

    def _on_title(self):
        if self._loading or not self.current_id:
            return
        note = self._find(self.current_id)
        if note is None:
            return
        note["title"] = self.title_var.get()
        note["updated"] = time.time()
        self._schedule_save()
        self._refresh_row_text(note)
        self.app.mark_dirty()

    def _on_modified(self, _event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self._loading or not self.current_id:
            return
        note = self._find(self.current_id)
        if note is None:
            return
        body = self.text.get("1.0", "end-1c")
        note["body"] = body
        note["updated"] = time.time()
        self.foot_right.configure(text=f"{len(body)} 字")
        self._schedule_save()
        self._refresh_row_text(note)
        self.app.mark_dirty()

    def _refresh_row_text(self, note):
        row = self._list_rows.get(note.get("id"))
        if not row:
            return
        _row, _content, title_label, preview_label = row
        title_label.configure(text=note.get("title") or "无标题")
        body = (note.get("body") or "").replace("\n", " ").strip()
        preview_label.configure(
            text=(body[:18] + ("…" if len(body) > 18 else "")) if body else "空白便笺"
        )

    def _schedule_save(self):
        if self._save_after:
            try:
                self.after_cancel(self._save_after)
            except Exception:
                pass
        self._save_after = self.after(700, lambda: self.save_current(immediate=True))

    def save_current(self, immediate=False):
        if self._save_after:
            try:
                self.after_cancel(self._save_after)
            except Exception:
                pass
            self._save_after = None
        if not self.current_id:
            return
        note = self._find(self.current_id)
        if note is None:
            return
        self.foot_left.configure(text=f"已保存 · {time.strftime('%H:%M')}")
        if immediate:
            self.app.save_now()

    def flush(self):
        self.save_current(immediate=True)

    # ------------------------------------------------------------ 操作
    def new_note(self):
        self.save_current(immediate=True)
        now = time.time()
        note = {
            "id": uuid.uuid4().hex[:8],
            "title": "新便笺",
            "body": "",
            "color": "yellow",
            "created": now,
            "updated": now,
        }
        self.store.notes.append(note)
        self.current_id = note["id"]
        self.app.mark_dirty(300)
        self.refresh_list()
        self.select(note_id=note["id"])
        self.title_entry.focus_set()
        self.title_entry.select_range(0, "end")

    def delete_note(self):
        note = self._find(self.current_id) if self.current_id else None
        if note is None:
            return
        if not messagebox.askyesno(
            "删除便笺", f"「{note.get('title') or '无标题'}」删掉就找不回来了，确定吗？", parent=self
        ):
            return
        self.store.notes.remove(note)
        self.current_id = None
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.title_var.set("")
        self.app.mark_dirty(300)
        self.refresh_list()

    def set_color(self, key):
        note = self._find(self.current_id) if self.current_id else None
        if note is None:
            return
        note["color"] = key
        bg, _fg = theme.NOTE_TINT.get(key, (theme.CARD, theme.TEXT))
        self.text.configure(bg=bg)
        self._paint_color_dots()
        self.app.mark_dirty()
        self.refresh_list()

    def float_note(self):
        note = self._find(self.current_id) if self.current_id else None
        if note is None:
            return
        NoteWindow(self, self.app, note)

    def on_show(self):
        self.refresh_list()


class NoteWindow(tk.Toplevel):
    """把一张便笺贴在桌面上。"""

    def __init__(self, master, app, note):
        super().__init__(master)
        self.app = app
        self.store = app.store
        self.note_id = note.get("id")
        self._save_after = None
        self._drag = None

        bg, fg = theme.NOTE_TINT.get(note.get("color"), ("#FFF6D8", "#B58A12"))
        self.overrideredirect(True)
        self.configure(bg=theme.BORDER)
        self.attributes("-topmost", True)

        outer = tk.Frame(self, bg=bg)
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        head = tk.Frame(outer, bg=bg)
        head.pack(fill="x", padx=10, pady=(8, 0))
        self.title_label = tk.Label(head, text=note.get("title") or "无标题", bg=bg, fg=fg,
                                    font=theme.f(10, "bold"), anchor="w")
        self.title_label.pack(side="left", fill="x", expand=True)
        close = tk.Label(head, text="×", bg=bg, fg=fg, font=theme.f(11), cursor="hand2", padx=4)
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.close())

        self.text = tk.Text(outer, bg=bg, fg=theme.TEXT, font=theme.f(9),
                            relief="flat", bd=0, highlightthickness=0, wrap="word",
                            padx=10, pady=6, insertbackground=theme.TEXT, undo=True,
                            height=8, width=30)
        self.text.pack(fill="both", expand=True, padx=2, pady=(4, 8))
        self.text.insert("1.0", note.get("body", ""))
        self.text.bind("<<Modified>>", self._modified)

        for widget in (self, outer, head, self.title_label):
            widget.bind("<Button-1>", self._start)
            widget.bind("<B1-Motion>", self._move)

        width, height = theme.px(300), theme.px(250)
        try:
            x = app.winfo_rootx() + app.winfo_width() - width - theme.px(24)
            y = app.winfo_rooty() + theme.px(80)
        except Exception:
            x, y = 200, 200
        self.geometry(f"{width}x{height}+{x}+{y}")
        self.after(50, self._raise)

    def _raise(self):
        try:
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _start(self, event):
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _move(self, event):
        if not self._drag:
            return
        x = event.x_root - self._drag[0]
        y = max(0, event.y_root - self._drag[1])
        self.geometry(f"+{x}+{y}")

    def _modified(self, _event=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self._save_after:
            try:
                self.after_cancel(self._save_after)
            except Exception:
                pass
        self._save_after = self.after(700, self._save)

    def _save(self):
        for note in self.store.notes:
            if note.get("id") == self.note_id:
                note["body"] = self.text.get("1.0", "end-1c")
                note["updated"] = time.time()
                break
        self.app.mark_dirty(300)

    def close(self):
        self._save()
        self.app.save_now()
        self.destroy()
