"""今日小结：用户主动打开的情绪小结，不自动弹窗。"""
from __future__ import annotations

import time
from datetime import date

import tkinter as tk

from core import empathy, pet as pet_core, theme, widgets


class SummaryDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.store = app.store
        self.overrideredirect(True)
        self.configure(bg=theme.BORDER)
        self.attributes("-topmost", True)
        self.bind("<Escape>", lambda _e: self.close())

        outer = tk.Frame(self, bg=theme.CARD)
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        body = tk.Frame(outer, bg=theme.CARD)
        body.pack(fill="both", expand=True, padx=18, pady=14)

        head = tk.Frame(body, bg=theme.CARD)
        head.pack(fill="x")
        tk.Label(head, text="今日小结", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.f(13, "bold")).pack(side="left")
        close = tk.Label(head, text="×", bg=theme.CARD, fg=theme.MUTED,
                         font=theme.f(12), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.close())

        pet = self.store.pet
        born = float(pet.get("born") or time.time())
        days = max(1, int((time.time() - born) / 86400) + 1)
        done = sum(1 for t in self.store.todos if t.get("done"))
        memories = pet.get("memories") or []

        tk.Label(body, text=f"和 Leo 一起的第 {days} 天 · {date.today():%m 月 %d 日}",
                 bg=theme.CARD, fg=theme.MUTED, font=theme.f(8)).pack(anchor="w", pady=(4, 8))
        tk.Label(body, text=empathy.season_line(),
                 bg=theme.CARD, fg=theme.ACCENT, font=theme.f(9),
                 anchor="w", justify="left", wraplength=theme.px(360)).pack(fill="x")
        tk.Label(body,
                 text=f"今天完成了 {done} 件待办。",
                 bg=theme.CARD, fg=theme.TEXT_SUB, font=theme.f(9),
                 anchor="w", justify="left", wraplength=theme.px(380)).pack(fill="x", pady=(8, 0))
        tk.Label(body,
                 text=f"Leo 现在：Lv.{pet_core.level_from_exp(pet.get('exp', 0))} · {pet_core.mood_text(pet)}",
                 bg=theme.CARD, fg=theme.MUTED, font=theme.f(8)).pack(anchor="w", pady=(4, 0))

        tk.Frame(body, bg=theme.BORDER_SOFT, height=1).pack(fill="x", pady=10)
        tk.Label(body, text="记忆碎片", bg=theme.CARD, fg=theme.TEXT,
                 font=theme.f(9, "bold")).pack(anchor="w")
        if memories:
            for item in memories[-3:]:
                tk.Label(body, text=f"· {item.get('text', '')}", bg=theme.CARD,
                         fg=theme.TEXT_SUB, font=theme.f(8), anchor="w",
                         justify="left", wraplength=theme.px(380)).pack(fill="x", pady=(2, 0))
        else:
            tk.Label(body, text="还没有特别的记忆，慢慢来，不着急。", bg=theme.CARD,
                     fg=theme.MUTED, font=theme.f(8), anchor="w").pack(fill="x", pady=(2, 0))

        foot = tk.Frame(body, bg=theme.CARD)
        foot.pack(fill="x", pady=(12, 0))
        widgets.FlatButton(foot, "收工，明天见", kind="primary", size=8, padx=12, pady=5,
                           command=self.finish_day).pack(side="right")
        widgets.FlatButton(foot, "再坐一会儿", kind="ghost", size=8, padx=10, pady=5,
                           command=self.close).pack(side="right", padx=(0, 6))

        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = self.app.winfo_rootx() + (self.app.winfo_width() - w) // 2
        y = self.app.winfo_rooty() + max(theme.px(20), (self.app.winfo_height() - h) // 2)
        self.geometry(f"+{x}+{y}")

    def finish_day(self):
        self.close()
        self.app.finish_day()

    def close(self):
        try:
            self.destroy()
        except Exception:
            pass
