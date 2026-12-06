"""桌宠右键菜单里的「随手记」小输入框。

桌宠主窗口是 overrideredirect + layered 的纯绘制窗口，里面放不了输入控件，
所以新增待办 / 便笺时单独开一个小的无边框卡片，风格跟右键菜单保持一致。
"""
import tkinter as tk

from core.companion_menu import PALETTES


class QuickInput(tk.Toplevel):
    """一个输入框 + 确定/取消的无边框小窗。

    on_submit(text) 收到去掉首尾空白后的非空文本；返回 False 表示保存失败，
    这时窗口不关，让用户能改一改再试。
    """

    def __init__(self, master, title: str, hint: str, on_submit, theme='light',
                 font='yahei', multiline=False):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        self._on_submit = on_submit
        self._multiline = multiline

        if theme == 'system':
            try:
                import winreg
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                    theme = 'light' if winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] else 'dark'
            except OSError:
                theme = 'light'
        bg, ink, muted, border, hover, accent = PALETTES.get(theme, PALETTES['light'])
        self._bg, self._ink, self._border = bg, ink, border
        self.scale = max(1, master.winfo_fpixels('1i') / 96)
        px = lambda n: round(n * self.scale)
        family = 'KaiTi' if font == 'kaiti' else 'Microsoft YaHei'

        self.configure(bg=border)
        card = tk.Frame(self, bg=bg)
        card.pack(fill='both', expand=True, padx=1, pady=1)

        tk.Label(card, text=title, bg=bg, fg=ink, font=(family, 12, 'bold'),
                 anchor='w').pack(fill='x', padx=px(16), pady=(px(13), px(2)))
        tk.Label(card, text=hint, bg=bg, fg=muted, font=(family, 9),
                 anchor='w', justify='left').pack(fill='x', padx=px(16), pady=(0, px(9)))

        if multiline:
            self.entry = tk.Text(card, height=3, width=26, bg=bg, fg=ink, relief='flat',
                                 highlightthickness=1, highlightbackground=border,
                                 highlightcolor=accent, font=(family, 10), wrap='word',
                                 insertbackground=accent, padx=px(8), pady=px(6))
        else:
            self.entry = tk.Entry(card, width=28, bg=bg, fg=ink, relief='flat',
                                  highlightthickness=1, highlightbackground=border,
                                  highlightcolor=accent, font=(family, 10),
                                  insertbackground=accent)
        self.entry.pack(fill='x', padx=px(16), pady=(0, px(10)))

        bar = tk.Frame(card, bg=bg)
        bar.pack(fill='x', padx=px(12), pady=(0, px(10)))

        def button(text, command, primary):
            return tk.Button(
                bar, text=text, command=command, relief='flat', borderwidth=0,
                bg=accent if primary else bg,
                fg='#FFFFFF' if primary else muted,
                activebackground=accent if primary else hover,
                activeforeground='#FFFFFF' if primary else ink,
                font=(family, 10), padx=px(14), pady=px(4),
                cursor='hand2', highlightthickness=0)

        button('取消', self.close, False).pack(side='right', padx=(px(6), 0))
        button('保存', self._submit, True).pack(side='right')

        self.bind('<Escape>', lambda e: self.close())
        self.entry.bind('<Return>' if not multiline else '<Control-Return>',
                        lambda e: self._submit())
        self.bind('<FocusOut>', lambda e: master.after(120, self._close_if_unfocused))
        self.update_idletasks()
        self._width = max(px(280), self.winfo_reqwidth())

    def _text(self) -> str:
        if self._multiline:
            return self.entry.get('1.0', 'end').strip()
        return self.entry.get().strip()

    def _submit(self):
        text = self._text()
        if not text:
            return
        try:
            keep_open = self._on_submit(text) is False
        except Exception:
            keep_open = True
        if not keep_open:
            self.close()
        else:
            self.lift()
            self.entry.focus_set()

    def _close_if_unfocused(self):
        if not self.winfo_exists():
            return
        # 刚弹出来的头 400ms 不管焦点：菜单关闭时焦点会短暂落空，
        # 那时候如果立刻判「失去焦点就关」，窗口会刚出现就自己消失。
        import time as _t
        if _t.time() - getattr(self, '_shown_at', 0) < 0.4:
            return
        focus = self.focus_get()
        if focus is None or focus.winfo_toplevel() != self:
            self.close()

    def show(self, x, y):
        import time as _t
        self._shown_at = _t.time()
        self.update_idletasks()
        height = self.winfo_reqheight()
        left, top, right, bottom = 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()
        try:
            import ctypes as c
            from ctypes import wintypes as w
            class MonitorInfo(c.Structure):
                _fields_ = [('size', w.DWORD), ('monitor', w.RECT),
                            ('work', w.RECT), ('flags', w.DWORD)]
            u = c.windll.user32
            u.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
            u.MonitorFromPoint.restype = w.HANDLE
            u.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(MonitorInfo)]
            info = MonitorInfo()
            info.size = c.sizeof(info)
            if u.GetMonitorInfoW(u.MonitorFromPoint(w.POINT(int(x), int(y)), 2), c.byref(info)):
                left, top, right, bottom = info.work.left, info.work.top, info.work.right, info.work.bottom
        except (OSError, AttributeError):
            pass
        x = max(left + 8, min(int(x), right - self._width - 8))
        y = max(top + 8, min(int(y), bottom - height - 8))
        self.geometry(f'{self._width}x{height}{x:+d}{y:+d}')
        self.deiconify()
        self.lift()
        self.focus_force()
        self.entry.focus_set()
        try:
            import ctypes as c
            value = c.c_int(2)
            u = c.windll.user32
            u.GetAncestor.argtypes = [c.c_void_p, c.c_uint]
            u.GetAncestor.restype = c.c_void_p
            hwnd = u.GetAncestor(self.winfo_id(), 2)
            u.SetWindowPos.argtypes = [c.c_void_p, c.c_void_p, c.c_int, c.c_int,
                                       c.c_int, c.c_int, c.c_uint]
            u.SetWindowPos(hwnd, None, x, y, 0, 0, 0x0015)
            c.windll.dwmapi.DwmSetWindowAttribute(
                c.c_void_p(hwnd), 33, c.byref(value), c.sizeof(value))
        except (OSError, AttributeError):
            pass

    def close(self):
        if self.winfo_exists():
            self.destroy()
