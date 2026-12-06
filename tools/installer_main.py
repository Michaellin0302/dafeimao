"""大肥猫 Windows 安装器（不依赖 Inno Setup）。

为什么自己写：
    这台机器拿不到 Inno Setup（GitHub 的下载被拦、镜像也没同步这个仓库）。
    而安装器要做的事其实不多：解压、建快捷方式、写卸载登记、可选开机自启。
    这些用 PyInstaller + 标准库都能做，产物仍然是一个双击即用的 .exe。

用法（构建）：
    python tools/make_installer.py

产物：
    dist/大肥猫-Setup-2.1.0.exe

安装器行为：
    - 默认装到 %LOCALAPPDATA%\\Programs\\大肥猫（不需要管理员权限）
    - 建开始菜单 + 桌面快捷方式（桌面可选）
    - 在「应用和功能」里登记，可卸载
    - 卸载时问一句要不要连数据一起删（默认否）
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

APP_NAME = "大肥猫"
APP_VERSION = "2.1.0"
APP_ID = "DaFeiMao"


def _default_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Programs" / APP_NAME


def _data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(base) / APP_ID


def _make_shortcut(lnk: Path, target: Path, workdir: Path) -> bool:
    """用 PowerShell 建 .lnk —— 标准库没有直接写快捷方式的能力。"""
    ps = (
        "$W = New-Object -ComObject WScript.Shell; "
        f"$S = $W.CreateShortcut('{lnk}'); "
        f"$S.TargetPath = '{target}'; "
        f"$S.WorkingDirectory = '{workdir}'; "
        f"$S.IconLocation = '{target}'; "
        "$S.Save()"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, timeout=30,
                       creationflags=0x08000000)  # CREATE_NO_WINDOW
        return lnk.exists()
    except Exception:
        return False


def _register_uninstall(uninstall_exe: Path, install_dir: Path) -> bool:
    """写 HKCU 的卸载登记，让「应用和功能」里能看到。"""
    import winreg

    key_path = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}"
    size_kb = 0
    try:
        for p in install_dir.rglob("*"):
            if p.is_file():
                size_kb += p.stat().st_size // 1024
    except Exception:
        pass
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(uninstall_exe))
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ,
                              f'"{uninstall_exe}" --uninstall')
            winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        return True
    except Exception:
        return False


def _unregister() -> None:
    import winreg

    key_path = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}"
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
    except Exception:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_ALL_ACCESS) as key:
            winreg.DeleteValue(key, APP_ID)
    except Exception:
        pass


def do_uninstall() -> int:
    """卸载：删程序目录、快捷方式、注册表项；数据目录问一句再删。"""
    from tkinter import messagebox

    install_dir = Path(sys.executable).resolve().parent
    # 卸载器如果被拷到别处，以注册表记录为准
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}") as key:
            recorded = winreg.QueryValueEx(key, "InstallLocation")[0]
            if recorded:
                install_dir = Path(recorded)
    except Exception:
        pass

    if not messagebox.askyesno(f"卸载{APP_NAME}",
                              f"要从这台电脑上移除{APP_NAME}吗？\n\n程序目录：{install_dir}"):
        return 0

    data_dir = _data_dir()
    keep_data = True
    if data_dir.exists():
        keep_data = messagebox.askyesno(
            "要一起删除你的便笺和待办吗？",
            f"数据位置：\n{data_dir}\n\n"
            "选「否」会保留，以后重装还能接着用。")

    # 快捷方式
    for lnk in (
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs" / f"{APP_NAME}.lnk",
        Path.home() / "Desktop" / f"{APP_NAME}.lnk",
        Path(os.environ.get("USERPROFILE", "")) / "Desktop" / f"{APP_NAME}.lnk",
    ):
        try:
            lnk.unlink(missing_ok=True)
        except Exception:
            pass

    _unregister()

    # 程序目录：卸载器自己正在里面跑，所以先拷到临时目录再删
    try:
        if data_dir.exists() and not keep_data:
            shutil.rmtree(data_dir, ignore_errors=True)
        # 把自身复制出去再删父目录，避免「文件正在使用」
        tmp = Path(tempfile.gettempdir()) / "dafeimao-uninstall.exe"
        try:
            shutil.copy2(sys.executable, tmp)
            subprocess.Popen(
                ["cmd", "/c", "timeout", "/t", "2", "/nobreak", ">nul",
                 "&", "rmdir", "/s", "/q", str(install_dir),
                 "&", "del", str(tmp)],
                creationflags=0x08000000)
        except Exception:
            pass
    except Exception:
        pass
    messagebox.showinfo("卸载完成", f"{APP_NAME} 已经移除。" + ("" if keep_data else "\n数据也一起删掉了。"))
    return 0


def _payload_path() -> Path:
    """打包后 payload.zip 跟着 exe 走（PyInstaller 的 datas）。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        candidate = base / "payload.zip"
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent / "payload.zip"


def do_install() -> int:
    """解压 + 快捷方式 + 注册 + 可选开机自启。"""
    import tkinter as tk
    from tkinter import messagebox, ttk

    payload = _payload_path()
    if not payload.exists():
        messagebox.showerror(APP_NAME, f"安装包不完整，缺少 payload.zip。\n\n{payload}")
        return 1

    install_dir = _default_dir()

    root = tk.Tk()
    root.title(f"{APP_NAME} {APP_VERSION} 安装")
    root.geometry("460x300")
    root.resizable(False, False)
    root.eval("tk::PlaceWindow . center")

    tk.Label(root, text=f"安装{APP_NAME}", font=("Microsoft YaHei", 14, "bold")).pack(pady=(18, 4))
    tk.Label(root, text=f"版本 {APP_VERSION} · 数据只存在本机，不联网",
             fg="#666").pack()

    tk.Label(root, text="安装位置：", anchor="w").pack(fill="x", padx=24, pady=(14, 2))
    path_var = tk.StringVar(value=str(install_dir))
    row = tk.Frame(root)
    row.pack(fill="x", padx=24)
    tk.Entry(row, textvariable=path_var).pack(side="left", fill="x", expand=True)

    autostart = tk.BooleanVar(value=False)
    desktop = tk.BooleanVar(value=True)
    tk.Checkbutton(root, text="开机时自动启动", variable=autostart).pack(anchor="w", padx=24, pady=(10, 0))
    tk.Checkbutton(root, text="创建桌面快捷方式", variable=desktop).pack(anchor="w", padx=24)

    progress = ttk.Progressbar(root, mode="determinate", maximum=100)
    progress.pack(fill="x", padx=24, pady=(12, 4))
    status = tk.Label(root, text="", fg="#666")
    status.pack()

    def run_install():
        target = Path(path_var.get().strip() or str(_default_dir()))
        try:
            status.config(text="正在解压…")
            root.update()
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)
            target.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(payload) as zf:
                members = zf.infolist()
                total = max(1, len(members))
                for i, member in enumerate(members, 1):
                    zf.extract(member, target)
                    if i % 40 == 0 or i == total:
                        progress["value"] = i * 100 // total
                        status.config(text=f"正在解压… {i}/{total}")
                        root.update()

            status.config(text="正在创建快捷方式…")
            root.update()
            exe = target / f"{APP_NAME}.exe"
            start_menu = (Path(os.environ.get("APPDATA", "")) /
                          "Microsoft/Windows/Start Menu/Programs")
            start_menu.mkdir(parents=True, exist_ok=True)
            _make_shortcut(start_menu / f"{APP_NAME}.lnk", exe, target)
            if desktop.get():
                dtop = Path.home() / "Desktop"
                if dtop.exists():
                    _make_shortcut(dtop / f"{APP_NAME}.lnk", exe, target)

            status.config(text="正在登记…")
            root.update()
            uninstall_exe = Path(sys.executable)
            # 卸载器要留在安装目录里，否则用户卸载时找不到
            try:
                shutil.copy2(sys.executable, target / "卸载大肥猫.exe")
                uninstall_exe = target / "卸载大肥猫.exe"
            except Exception:
                pass
            _register_uninstall(uninstall_exe, target)

            if autostart.get():
                import winreg
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                        r"Software\Microsoft\Windows\CurrentVersion\Run",
                                        0, winreg.KEY_SET_VALUE) as key:
                        winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, f'"{exe}"')
                except Exception:
                    pass

            progress["value"] = 100
            status.config(text="安装完成")
            root.update()
            if messagebox.askyesno(APP_NAME, f"{APP_NAME} 装好了，现在打开吗？"):
                try:
                    subprocess.Popen([str(exe)], cwd=str(target))
                except Exception:
                    pass
            root.destroy()
        except Exception as exc:
            status.config(text="安装失败")
            messagebox.showerror(APP_NAME, f"安装失败：\n{exc}")
            root.destroy()

    btns = tk.Frame(root)
    btns.pack(fill="x", padx=24, pady=(8, 0))
    tk.Button(btns, text="取消", command=root.destroy).pack(side="right")
    tk.Button(btns, text="开始安装", command=run_install).pack(side="right", padx=(0, 8))

    root.mainloop()
    return 0


def main() -> int:
    if "--uninstall" in sys.argv:
        return do_uninstall()
    if "--install-silent" in sys.argv:
        # 给自动化用：不走 UI，直接装到默认位置
        payload = _payload_path()
        target = _default_dir()
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(payload) as zf:
            zf.extractall(target)
        exe = target / f"{APP_NAME}.exe"
        start_menu = (Path(os.environ.get("APPDATA", "")) /
                      "Microsoft/Windows/Start Menu/Programs")
        _make_shortcut(start_menu / f"{APP_NAME}.lnk", exe, target)
        try:
            shutil.copy2(sys.executable, target / "卸载大肥猫.exe")
            _register_uninstall(target / "卸载大肥猫.exe", target)
        except Exception:
            pass
        print("installed to", target)
        return 0
    return do_install()


if __name__ == "__main__":
    sys.exit(main())
