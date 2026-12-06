"""Small themed companion menu; Tk and Windows APIs only."""
import tkinter as tk

PALETTES = {
    'light': ('#FFFFFF', '#34424F', '#677786', '#DFE8EF', '#EAF2F8', '#4C7591'),
    'orange': ('#FFFCF8', '#493E34', '#7B6B5D', '#EADFD2', '#F7EADC', '#A86D43'),
    'warm': ('#FFFDF7', '#464437', '#777565', '#E4E2D5', '#EBF1E6', '#5E7D61'),
    'dark': ('#1B342E', '#E5F0E9', '#B1C5BA', '#39544B', '#294A40', '#A1CEB6'),
}

class CompanionMenu(tk.Toplevel):
    def __init__(self, master, title, subtitle, rows, theme='light', font='yahei'):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes('-topmost', True)
        if theme == 'system':
            try:
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                    theme = 'light' if winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] else 'dark'
            except OSError:
                theme = 'light'
        bg, ink, muted, border, hover, accent = PALETTES.get(theme, PALETTES['light'])
        self.scale = max(1, master.winfo_fpixels('1i') / 96)
        px = lambda n: round(n*self.scale)
        family = 'KaiTi' if font == 'kaiti' else 'Microsoft YaHei'
        self.configure(bg=border)
        card = tk.Frame(self, bg=bg)
        card.pack(fill='both', expand=True, padx=1, pady=1)
        tk.Label(card, text=title, bg=bg, fg=ink, font=(family, 12, 'bold'), anchor='w').pack(fill='x', padx=px(16), pady=(px(13),px(2)))
        tk.Label(card, text=subtitle, bg=bg, fg=muted, font=(family, 9), anchor='w').pack(fill='x', padx=px(16), pady=(0,px(10)))
        self.buttons=[]
        for row in rows:
            if row is None:
                tk.Frame(card, bg=border, height=1).pack(fill='x', padx=px(14), pady=px(6))
                continue
            text, command = row
            button=tk.Button(card,text=text,command=lambda c=command:self.activate(c),anchor='w',
                             bg=bg,fg=ink,activebackground=hover,activeforeground=accent,
                             disabledforeground=muted,relief='flat',borderwidth=0,
                             highlightthickness=2,highlightbackground=bg,highlightcolor=accent,
                             font=(family,10),padx=px(12),pady=px(5),cursor='hand2' if command else 'arrow',
                             state='normal' if command else 'disabled',takefocus=bool(command))
            button.pack(fill='x',padx=px(6),pady=px(1))
            if command:
                self.buttons.append(button)
                button.bind('<Enter>',lambda e,b=button:b.configure(bg=hover))
                button.bind('<Leave>',lambda e,b=button:b.configure(bg=bg))
                button.bind('<Return>',lambda e,b=button:(b.invoke(),'break')[-1])
        tk.Frame(card,bg=bg,height=px(7)).pack()
        self.bind('<Escape>',lambda e:self.close())
        self.bind('<Up>',lambda e:self.navigate(-1))
        self.bind('<Down>',lambda e:self.navigate(1))
        self.bind('<FocusOut>',lambda e:master.after(100,self.close_if_unfocused))
        self.update_idletasks()
        self._width=max(px(248),self.winfo_reqwidth())

    def navigate(self, step):
        if self.buttons:
            focus=self.focus_get()
            index=self.buttons.index(focus) if focus in self.buttons else -1
            self.buttons[(index+step)%len(self.buttons)].focus_set()
        return 'break'

    def show(self,x,y):
        self.update_idletasks()
        height=self.winfo_reqheight()
        # Current monitor work area includes taskbar; supports negative monitor coordinates.
        left,top,right,bottom=0,0,self.winfo_screenwidth(),self.winfo_screenheight()
        try:
            import ctypes as c
            from ctypes import wintypes as w
            class MonitorInfo(c.Structure):
                _fields_=[('size',w.DWORD),('monitor',w.RECT),('work',w.RECT),('flags',w.DWORD)]
            u=c.windll.user32
            u.MonitorFromPoint.argtypes=[w.POINT,w.DWORD];u.MonitorFromPoint.restype=w.HANDLE
            u.GetMonitorInfoW.argtypes=[w.HANDLE,c.POINTER(MonitorInfo)]
            info=MonitorInfo();info.size=c.sizeof(info)
            if u.GetMonitorInfoW(u.MonitorFromPoint(w.POINT(int(x),int(y)),2),c.byref(info)):
                left,top,right,bottom=info.work.left,info.work.top,info.work.right,info.work.bottom
        except (OSError,AttributeError):pass
        x=max(left+8,min(int(x),right-self._width-8));y=max(top+8,min(int(y),bottom-height-8))
        self.geometry(f'{self._width}x{height}{x:+d}{y:+d}')
        self.deiconify();self.lift();self.focus_force()
        if self.buttons:self.buttons[0].focus_set()
        # Windows 11 soft corners when supported; Windows 10 retains the same card layout.
        try:
            import ctypes as c
            value=c.c_int(2)
            u=c.windll.user32
            u.GetAncestor.argtypes=[c.c_void_p,c.c_uint];u.GetAncestor.restype=c.c_void_p
            hwnd=u.GetAncestor(self.winfo_id(),2)
            u.SetWindowPos.argtypes=[c.c_void_p,c.c_void_p,c.c_int,c.c_int,c.c_int,c.c_int,c.c_uint]
            u.SetWindowPos(hwnd,None,x,y,0,0,0x0015)
            c.windll.dwmapi.DwmSetWindowAttribute(c.c_void_p(hwnd),33,c.byref(value),c.sizeof(value))
        except (OSError,AttributeError):pass

    def close_if_unfocused(self):
        if not self.winfo_exists():return
        focus=self.focus_get()
        if focus is None or focus.winfo_toplevel()!=self:self.close()

    def activate(self,command):
        self.close()
        if command:command()

    def close(self):
        if self.winfo_exists():self.destroy()
