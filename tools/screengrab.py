"""桌面截图：抓当前屏幕（只用于开发自检，不参与运行时）。

不想引入 Pillow（运行时零第三方依赖），所以这里用 PowerShell 调 .NET 的
System.Drawing 抓一块屏幕区域。Windows 自带，离线可用。
"""
from __future__ import annotations

import subprocess
from pathlib import Path

PS_CAPTURE = r"""
param([string]$Path, [int]$X, [int]$Y, [int]$W, [int]$H)
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
if ($W -le 0) { $W = $bounds.Width }
if ($H -le 0) { $H = $bounds.Height }
$bmp = New-Object System.Drawing.Bitmap($W, $H)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($X, $Y, 0, 0, (New-Object System.Drawing.Size($W, $H)))
$bmp.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose()
$bmp.Dispose()
Write-Output "saved $Path ${W}x${H}"
"""


def grab(x: int = 0, y: int = 0, w: int = 0, h: int = 0) -> Path:
    """抓整屏（默认）或指定区域，返回临时文件路径。"""
    target = Path(__file__).resolve().parent.parent / "docs" / "v2_screenshots" / "screen.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    script = PS_CAPTURE
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         f"{script}\n" if False else PS_CAPTURE.replace(
             "param([string]$Path, [int]$X, [int]$Y, [int]$W, [int]$H)", "")],
        capture_output=True, text=True, timeout=30,
        input="",
    )
    raise NotImplementedError


def capture(path: Path, x: int = 0, y: int = 0, w: int = 0, h: int = 0) -> bool:
    script = (
        "Add-Type -AssemblyName System.Drawing; Add-Type -AssemblyName System.Windows.Forms; "
        "$b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; "
        f"$w={w}; $h={h}; if($w -le 0){{$w=$b.Width}}; if($h -le 0){{$h=$b.Height}}; "
        f"$bmp=New-Object System.Drawing.Bitmap($w,$h); "
        f"$g=[System.Drawing.Graphics]::FromImage($bmp); "
        f"$g.CopyFromScreen({x},{y},0,0,(New-Object System.Drawing.Size($w,$h))); "
        f"$bmp.Save('{path}', [System.Drawing.Imaging.ImageFormat]::Png); "
        "$g.Dispose(); $bmp.Dispose(); Write-Output 'ok'"
    )
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, text=True, timeout=30)
        return path.exists() and path.stat().st_size > 1000
    except Exception:
        return False
