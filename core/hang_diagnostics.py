"""Local-only hang evidence, without reading screen pixels or user content."""
import ctypes as c
from ctypes import wintypes as w
import os,time,threading,faulthandler

def start(runtime):
    if os.name != 'nt':return
    def watch():
        u=c.WinDLL('user32')
        callback=c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
        u.EnumWindows.argtypes=[callback,w.LPARAM]
        u.GetWindowThreadProcessId.argtypes=[w.HWND,c.POINTER(w.DWORD)]
        u.IsHungAppWindow.argtypes=[w.HWND];u.IsHungAppWindow.restype=w.BOOL
        last=0
        while not runtime.quit_requested:
            time.sleep(5)
            if runtime.window is None or runtime.hidden:continue
            hung=[]
            @callback
            def visit(hwnd,param):
                pid=w.DWORD();u.GetWindowThreadProcessId(hwnd,c.byref(pid))
                if pid.value==os.getpid() and u.IsHungAppWindow(hwnd):hung.append(True)
                return True
            u.EnumWindows(visit,0)
            if hung and time.monotonic()-last>60:
                last=time.monotonic()
                try:
                    from core import config
                    with open(config.log_file(),'a',encoding='utf-8') as f:
                        f.write('\nNative window not responding '+time.strftime('%Y-%m-%d %H:%M:%S')+'\n');f.flush()
                        faulthandler.dump_traceback(file=f,all_threads=True)
                except OSError:pass
    threading.Thread(target=watch,daemon=True,name='local-hang-diagnostics').start()
