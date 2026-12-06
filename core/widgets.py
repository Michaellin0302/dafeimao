"""一些通用的小控件：扁平按钮、卡片、进度条、滚动区、气泡提示……"""
from __future__ import annotations

import tkinter as tk

from . import theme


class Card(tk.Frame):
    """圆角卡片。内容放在 .body，四周保留内边距。"""

    def __init__(self, master, padding=14, bg=None, **kw):
        try:
            parent_bg = master.cget("bg")
        except Exception:
            parent_bg = theme.BG
        super().__init__(master, bg=parent_bg, bd=0, highlightthickness=0, **kw)
        self._card_bg = bg or theme.CARD
        self._pad = theme.px(padding)
        self._radius = theme.px(18)
        self.canvas = tk.Canvas(self, bg=parent_bg, bd=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=self._card_bg, bd=0)
        self._win = self.canvas.create_window(self._pad, self._pad, anchor="nw", window=self.body)
        self.body.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.after_idle(self._sync)

    def _sync(self, _event=None):
        if not self.winfo_exists():
            return
        width = max(1, self.body.winfo_reqwidth())
        height = max(1, self.body.winfo_reqheight())
        self.canvas.configure(width=width + self._pad * 2, height=height + self._pad * 2)
        self.canvas.itemconfigure(self._win, width=width)
        self._draw()

    def _on_canvas(self, event):
        width = max(1, event.width - self._pad * 2)
        self.canvas.itemconfigure(self._win, width=width)
        self._draw()

    def _draw(self):
        w = max(1, self.canvas.winfo_width())
        h = max(1, self.canvas.winfo_height())
        r = min(self._radius, w // 2, h // 2)
        self.canvas.delete("card-bg")
        points = [
            r, 0, w - r, 0, w, r, w, h - r, w - r, h,
            r, h, 0, h - r, 0, r, r, 0,
        ]
        self.canvas.create_polygon(
            points, smooth=True, splinesteps=24,
            fill=self._card_bg, outline=theme.BORDER, width=1,
            tags="card-bg",
        )
        self.canvas.tag_lower("card-bg")


def _kind_colors(kind):
    """按当前主题动态取色，避免切换主题后按钮还停留在旧配色。"""
    accent = theme.ACCENT
    lum = 0.299 * int(accent[1:3], 16) + 0.587 * int(accent[3:5], 16) + 0.114 * int(accent[5:7], 16)
    on_accent = theme.BG if lum > 165 else theme.WHITE
    return {
        "primary": (accent, on_accent, theme.ACCENT_DARK),
        "soft": (theme.ACCENT_SOFT, accent, theme.BORDER),
        "ghost": (None, theme.TEXT_SUB, theme.CARD_SOFT),
        "danger": (theme.RED_SOFT, theme.RED, theme.BORDER),
        "success": (theme.GREEN_SOFT, theme.GREEN, theme.BORDER),
        "dark": (theme.TEXT, theme.BG, theme.TEXT_SUB),
    }.get(kind, (theme.ACCENT_SOFT, accent, theme.BORDER))



class FlatButton(tk.Label):
    """扁平按钮。比 ttk.Button 好控制颜色，也更符合整体风格。"""

    def __init__(
        self,
        master,
        text="",
        command=None,
        kind="soft",
        size=9,
        padx=12,
        pady=5,
        bg=None,
        bold=True,
        **kw,
    ):
        self._kind = kind
        self._base_bg = bg or theme.CARD
        base, fg, _hover = _kind_colors(kind)
        super().__init__(
            master,
            text=text,
            bg=base or self._base_bg,
            fg=fg,
            font=theme.f(size, "bold" if bold else "normal"),
            padx=padx,
            pady=pady,
            bd=0,
            cursor="hand2",
            **kw,
        )
        self._command = command
        self._enabled = True
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)

    # -- 外观 -------------------------------------------------------
    def _idle_colors(self):
        base, fg, hover = _kind_colors(self._kind)
        return base or self._base_bg, fg, hover

    def _enter(self, _event=None):
        if not self._enabled:
            return
        _base, _fg, hover = self._idle_colors()
        self.configure(bg=hover)

    def _leave(self, _event=None):
        if not self._enabled:
            return
        base, _fg, _hover = self._idle_colors()
        self.configure(bg=base or self._base_bg)

    def _click(self, _event=None):
        if self._enabled and self._command:
            self._command()

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        if enabled:
            base, fg, _hover = self._idle_colors()
            self.configure(bg=base or self._base_bg, fg=fg, cursor="hand2")
        else:
            self.configure(bg=self._base_bg, fg=theme.MUTED, cursor="arrow")

    def set_text(self, text: str):
        self.configure(text=text)


class IconButton(tk.Label):
    """标题栏上的小图标按钮。"""

    def __init__(self, master, text, command=None, size=10, bg=None, **kw):
        self._bg = bg or theme.CARD
        super().__init__(
            master,
            text=text,
            bg=self._bg,
            fg=theme.MUTED,
            font=theme.f(size, "bold"),
            padx=7,
            pady=3,
            bd=0,
            cursor="hand2",
            **kw,
        )
        self._command = command
        self.bind("<Button-1>", lambda _e: self._command and self._command())
        self.bind("<Enter>", lambda _e: self.configure(bg=theme.BORDER_SOFT, fg=theme.TEXT))
        self.bind("<Leave>", lambda _e: self.configure(bg=self._bg, fg=theme.MUTED))


class ProgressBar(tk.Canvas):
    """圆角进度条。height 用设计稿像素，内部按屏幕缩放换算。"""

    def __init__(self, master, height=8, color=None, track=None, bg=None, width=40, **kw):
        self._bg = bg or theme.CARD
        super().__init__(
            master,
            height=theme.px(height),
            width=theme.px(width),
            bg=self._bg,
            bd=0,
            highlightthickness=0,
            **kw,
        )
        self._value = 0.0
        self._color = color or theme.ACCENT
        self._track = track or theme.BORDER
        self.bind("<Configure>", lambda _e: self._redraw())

    def set(self, value: float, color: str = None):
        self._value = max(0.0, min(1.0, float(value)))
        if color:
            self._color = color
        self._redraw()

    def _redraw(self):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2 or h <= 2:
            return
        r = h / 2
        theme.rounded_rect(self, 0, 0, w, h, r, fill=self._track, outline="")
        fill_w = max(h, w * self._value)
        if self._value > 0.001:
            theme.rounded_rect(self, 0, 0, fill_w, h, r, fill=self._color, outline="")


class ScrollFrame(tk.Frame):
    """可滚动容器：往 .inner 里放东西即可。"""

    def __init__(self, master, bg=None, **kw):
        self._bg = bg or theme.BG
        super().__init__(master, bg=self._bg, bd=0, **kw)
        self.canvas = tk.Canvas(self, bg=self._bg, bd=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=self._bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._scroll(-1))
        self.canvas.bind("<Button-5>", lambda e: self._scroll(1))

    def _on_inner(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._win, width=max(1, event.width - 2))

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        self._scroll(-1 if event.delta > 0 else 1)

    def _scroll(self, direction: int):
        first, last = self.canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        self.canvas.yview_scroll(direction * 2, "units")

    def to_top(self):
        self.canvas.yview_moveto(0.0)


class Segmented(tk.Frame):
    """分段筛选器。"""

    def __init__(self, master, options, command=None, bg=None, active=0, **kw):
        bg = bg or theme.CARD
        super().__init__(master, bg=bg, bd=0, **kw)
        self._command = command
        self._buttons = []
        self._active = active
        for index, text in enumerate(options):
            btn = FlatButton(
                self,
                text=text,
                kind="ghost",
                size=9,
                padx=10,
                pady=4,
                bg=bg,
                highlightthickness=1,
                highlightbackground=bg,
                command=lambda i=index: self.select(i),
            )
            btn.pack(side="left", padx=(0, 4))
            self._buttons.append(btn)
        self._paint()

    def _paint(self):
        for index, btn in enumerate(self._buttons):
            if index == self._active:
                btn._kind = "soft"
                btn.configure(bg=theme.ACCENT_SOFT, fg=theme.ACCENT,
                              highlightthickness=1, highlightbackground="#C7D8FA")
            else:
                btn._kind = "ghost"
                btn.configure(bg=btn._base_bg, fg=theme.TEXT_SUB,
                              highlightthickness=1, highlightbackground=btn._base_bg)

    def select(self, index: int, notify: bool = True):
        if not self._buttons:
            return
        self._active = max(0, min(len(self._buttons) - 1, index))
        self._paint()
        if notify and self._command:
            self._command(self._active)

    @property
    def value(self) -> int:
        return self._active


class Tooltip:
    """鼠标悬停气泡。"""

    def __init__(self, widget, text: str, delay: int = 600):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._after = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self._after = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self._after:
            try:
                self.widget.after_cancel(self._after)
            except Exception:
                pass
            self._after = None

    def _show(self):
        if self._tip or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 10
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except Exception:
            return
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.configure(bg=theme.TEXT)
        label = tk.Label(
            tip,
            text=self.text,
            bg=theme.TEXT,
            fg=theme.WHITE,
            font=theme.f(9),
            padx=8,
            pady=4,
            justify="left",
        )
        label.pack()
        tip.geometry(f"+{x}+{y}")
        tip.attributes("-topmost", True)
        self._tip = tip

    def _hide(self, _event=None):
        self._cancel()
        if self._tip:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


class EntryBox(tk.Entry):
    """带占位提示的输入框。"""

    def __init__(
        self,
        master,
        placeholder="",
        size=10,
        width=18,
        bg=None,
        on_enter=None,
        on_change=None,
        **kw,
    ):
        self._bg = bg or theme.CARD
        self._placeholder = placeholder
        self._showing_ph = False
        self.var = tk.StringVar()
        super().__init__(
            master,
            textvariable=self.var,
            font=theme.f(size),
            bg=self._bg,
            fg=theme.TEXT,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.ACCENT,
            insertbackground=theme.TEXT,
            width=width,
            **kw,
        )
        self._normal_fg = theme.TEXT
        self.bind("<FocusIn>", self._focus_in)
        self.bind("<FocusOut>", self._focus_out)
        if on_enter:
            self.bind("<Return>", lambda _e: on_enter())
        if on_change:
            self.var.trace_add("write", lambda *_a: on_change())
        if placeholder:
            self._show_placeholder()

    def _show_placeholder(self):
        if not self.var.get():
            self._showing_ph = True
            self.configure(fg=theme.MUTED)
            self.var.set(self._placeholder)

    def _focus_in(self, _event=None):
        if self._showing_ph:
            self._showing_ph = False
            self.var.set("")
            self.configure(fg=self._normal_fg)

    def _focus_out(self, _event=None):
        if not self.var.get().strip():
            self._show_placeholder()

    def get_value(self) -> str:
        if self._showing_ph:
            return ""
        return self.var.get().strip()

    def set_value(self, text: str):
        self._showing_ph = False
        self.configure(fg=self._normal_fg)
        self.var.set(text)
        if not text:
            self.after(10, self._show_placeholder)

    def clear(self):
        self.set_value("")


class ToggleSwitch(tk.Canvas):
    """小开关。比 tk.Checkbutton 好看一点。"""

    def __init__(self, master, value: bool = False, command=None, bg=None, width=42, height=22):
        self._bg = bg or theme.CARD
        self._base_w, self._base_h = width, height
        super().__init__(
            master,
            width=theme.px(width),
            height=theme.px(height),
            bg=self._bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self._value = bool(value)
        self._command = command
        self.bind("<Button-1>", self._toggle)
        self._draw()

    def _toggle(self, _event=None):
        self.set(not self._value, notify=True)

    def set(self, value: bool, notify: bool = False):
        self._value = bool(value)
        self._draw()
        if notify and self._command:
            self._command(self._value)

    def get(self) -> bool:
        return self._value

    def _draw(self):
        self.delete("all")
        w, h = self._base_w, self._base_h
        r = h / 2
        track = theme.ACCENT if self._value else "#D8DFEA"
        self.create_oval(0, 0, h, h, fill=track, outline="")
        self.create_oval(w - h, 0, w, h, fill=track, outline="")
        self.create_rectangle(r, 0, w - r, h, fill=track, outline="")
        cx = w - r if self._value else r
        self.create_oval(cx - r + 3, 3, cx + r - 3, h - 3, fill=theme.WHITE, outline="")
        if theme.SCALE != 1.0:
            self.scale("all", 0, 0, theme.SCALE, theme.SCALE)


def divider(master, padx=0, pady=10, bg=None):
    line = tk.Frame(master, height=1, bg=bg or theme.BORDER_SOFT)
    line.pack(fill="x", padx=padx, pady=pady)
    return line


def pill(master, text, fg=None, bg=None, size=8):
    return tk.Label(
        master,
        text=text,
        bg=bg or theme.ACCENT_SOFT,
        fg=fg or theme.ACCENT,
        font=theme.f(size, "bold"),
        padx=8,
        pady=2,
        bd=0,
    )


def heading(master, text, sub=None, bg=None):
    """小标题 + 说明。"""
    bg = bg or theme.CARD
    box = tk.Frame(master, bg=bg)
    tk.Label(box, text=text, bg=bg, fg=theme.TEXT, font=theme.f(11, "bold"), anchor="w").pack(
        side="left"
    )
    if sub:
        tk.Label(box, text=sub, bg=bg, fg=theme.MUTED, font=theme.f(9), anchor="w").pack(
            side="left", padx=(8, 0), pady=(2, 0)
        )
    return box


def empty_hint(master, text, bg=None):
    return tk.Label(
        master,
        text=text,
        bg=bg or theme.CARD,
        fg=theme.MUTED,
        font=theme.f(9),
        anchor="w",
        justify="left",
    )


class ContextMenu(tk.Toplevel):
    """自己画的右键菜单。

    原生 tk.Menu 在 Windows 上是一块灰扑扑的系统菜单，和整体风格不搭；
    这里用无边框小卡片 + 悬停高亮 + 右侧提示，顺手也支持「标题 / 说明 / 分隔线」。
    """

    def __init__(self, master, width: int = 236):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=theme.BORDER)
        self._base_width = width
        self._pos = (0, 0)
        self._root_bind = None
        self._root = None
        self._outer = tk.Frame(self, bg=theme.BORDER)
        self._outer.pack(fill="both", expand=True)
        self._card = tk.Frame(self._outer, bg=theme.CARD)
        self._card.pack(fill="both", expand=True, padx=1, pady=1)
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<Button-1>", self._click_away)

    # ------------------------------------------------------------ 内容
    def set_rows(self, rows):
        for child in self._card.winfo_children():
            child.destroy()
        for row in rows:
            kind = row.get("type")
            if kind == "header":
                self._add_header(row)
            elif kind == "separator":
                tk.Frame(self._card, bg=theme.BORDER_SOFT, height=1).pack(
                    fill="x", padx=theme.px(10), pady=theme.px(5)
                )
            elif kind == "note":
                tk.Label(
                    self._card, text=row.get("text", ""), bg=theme.CARD, fg=theme.MUTED,
                    font=theme.f(8), anchor="w", justify="left",
                    wraplength=theme.px(self._base_width - 24),
                    padx=theme.px(12), pady=theme.px(6),
                ).pack(fill="x")
            else:
                self._add_item(row)
        if self.winfo_viewable():
            self._fit()

    def _add_header(self, row):
        box = tk.Frame(self._card, bg=theme.CARD_SOFT)
        box.pack(fill="x")
        line = tk.Frame(box, bg=theme.CARD_SOFT)
        line.pack(fill="x", padx=theme.px(12), pady=(theme.px(9), theme.px(8)))
        if row.get("dot"):
            tk.Label(line, text="●", bg=theme.CARD_SOFT, fg=row["dot"],
                     font=theme.f(9)).pack(side="left", padx=(0, 7))
        tk.Label(line, text=row.get("title", ""), bg=theme.CARD_SOFT, fg=theme.TEXT,
                 font=theme.f(10, "bold"), anchor="w").pack(side="left")
        if row.get("meta"):
            tk.Label(line, text=row["meta"], bg=theme.CARD_SOFT, fg=theme.MUTED,
                     font=theme.f(8), anchor="e").pack(side="right")

    def _add_item(self, row):
        enabled = row.get("enabled", True)
        frame = tk.Frame(self._card, bg=theme.CARD, cursor="hand2" if enabled else "arrow")
        frame.pack(fill="x")
        inner = tk.Frame(frame, bg=theme.CARD)
        inner.pack(fill="x", padx=theme.px(12), pady=theme.px(6))

        text_fg = theme.TEXT if enabled else theme.MUTED
        labels = []

        if row.get("dot"):
            dot = tk.Label(inner, text="●", bg=theme.CARD, fg=row["dot"], font=theme.f(8))
            dot.pack(side="left", padx=(0, 7))
            labels.append(dot)
        text = tk.Label(inner, text=row.get("text", ""), bg=theme.CARD, fg=text_fg,
                        font=theme.f(9), anchor="w")
        text.pack(side="left")
        labels.append(text)
        if row.get("arrow"):
            arrow = tk.Label(inner, text="›", bg=theme.CARD, fg=theme.MUTED, font=theme.f(11))
            arrow.pack(side="right", padx=(6, 2))
            labels.append(arrow)
        if row.get("hint"):
            hint = tk.Label(inner, text=row["hint"], bg=theme.CARD, fg=theme.MUTED,
                            font=theme.f(8), anchor="e")
            hint.pack(side="right")
            labels.append(hint)

        if not enabled:
            return

        def paint(bg):
            for widget in [frame, inner] + labels:
                widget.configure(bg=bg)
            if bg == theme.ACCENT_SOFT:
                text.configure(fg=theme.ACCENT)

        def enter(_event=None):
            paint(theme.ACCENT_SOFT)

        def leave(_event=None):
            paint(theme.CARD)
            text.configure(fg=text_fg)

        for widget in [frame, inner] + labels:
            widget.bind("<Enter>", enter)
            widget.bind("<Leave>", leave)
            widget.bind("<Button-1>", lambda _e, r=row: self._activate(r))

    # ------------------------------------------------------------ 显示
    def show(self, x, y):
        self._pos = (x, y)
        self._fit()
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(10, self._bind_root)
        self.after(theme.px(20), self._take_focus)

    def _bind_root(self):
        if not self.winfo_exists():
            return
        root = self.master
        while root.master is not None:
            root = root.master
        self._root = root
        self._root_bind = root.bind("<Button-1>", self._root_click, add="+")

    def _root_click(self, event):
        if str(event.widget).startswith(str(self)):
            return
        self.close()

    def _take_focus(self):
        try:
            # 不要 grab_set：菜单一旦被遮挡/丢焦点，主窗口会像死机一样点不动。
            self.focus_force()
            self.lift()
        except Exception:
            pass

    def _fit(self):
        if not self.winfo_exists():
            return
        self.update_idletasks()
        width = theme.px(self._base_width)
        height = self._card.winfo_reqheight() + 2
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x, y = self._pos
        x = max(theme.px(8), min(x, sw - width - theme.px(8)))
        y = max(theme.px(8), min(y, sh - height - theme.px(12)))
        self._pos = (x, y)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _activate(self, row):
        command = row.get("command")
        keep = False
        if command is not None:
            try:
                keep = command() == "keep"
            except Exception:
                keep = False
        if keep:
            self.after_idle(self._fit)
        else:
            self.close()

    def _click_away(self, event):
        width, height = self.winfo_width(), self.winfo_height()
        if event.x < 0 or event.y < 0 or event.x >= width or event.y >= height:
            self.close()

    def close(self):
        if self._root_bind is not None and self._root is not None:
            try:
                self._root.unbind("<Button-1>", self._root_bind)
            except Exception:
                pass
            self._root_bind = None
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
