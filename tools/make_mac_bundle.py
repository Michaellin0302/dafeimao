"""打一个「Mac 上解压就能出包」的压缩包。

只放必需的东西，不带文档截图和 Windows 产物：
    - 源码（app_v2.py / core / backend / features 的 .py + 必要资源）
    - v2_ui 前端
    - assets 立绘和 manifest
    - tests（让 Mac 上能先跑一遍回归）
    - 打包脚本 + spec + 验证清单

产物：dist/大肥猫-mac打包包.zip
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "大肥猫-mac打包包.zip"

# 整个目录都要带的
INCLUDE_DIRS = [
    "core",
    "backend",
    "v2_ui",
    "assets",
]

# 只带 .py 的目录（features 里有 16MB 字体/立绘，但字体 mac 用不上）
INCLUDE_PY_ONLY = [
    "tests",
]

# 单个文件
INCLUDE_FILES = [
    "app_v2.py",
    "pet_app.py",
    "bootstrap.py",
    "build_dafeimao_mac.spec",
    "requirements-v2.txt",
    "docs/mac-验证清单.md",
]

# 从上层目录取的脚本（打包入口）
EXTERNAL_FILES = [
    (ROOT.parent / "打包macOS版.command", "打包macOS版.command"),
]

SKIP_DIRS = {"__pycache__", ".git", "node_modules", "data"}
SKIP_SUFFIX = {".pyc", ".pyo"}


def collect() -> list[tuple[Path, str]]:
    items: list[tuple[Path, str]] = []
    for name in INCLUDE_DIRS:
        base = ROOT / name
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            if p.suffix in SKIP_SUFFIX:
                continue
            items.append((p, str(p.relative_to(ROOT)).replace("\\", "/")))
    for name in INCLUDE_PY_ONLY:
        base = ROOT / name
        if not base.is_dir():
            continue
        for p in base.rglob("*.py"):
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            items.append((p, str(p.relative_to(ROOT)).replace("\\", "/")))
    for name in INCLUDE_FILES:
        p = ROOT / name
        if p.is_file():
            items.append((p, name.replace("\\", "/")))
    return items


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.unlink(missing_ok=True)
    items = collect()
    print(f"打包 {len(items)} 个文件 → {OUT.name}")
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path, arcname in items:
            zf.write(path, arcname)
        # 打包脚本要转成 LF 并加上可执行位，否则 mac 上会报 bad interpreter
        for src, arcname in EXTERNAL_FILES:
            if src.is_file():
                data = src.read_bytes().replace(b"\r\n", b"\n")
                info = zipfile.ZipInfo(arcname)
                info.external_attr = (0o755 << 16)   # rwxr-xr-x
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, data)
        # 附一份「怎么用」放在压缩包根目录
        readme = """大肥猫 · macOS 打包包
========================

这个压缩包是给 macOS 用的。里面的代码已经做了平台适配，
但 .app 必须在 macOS 上编译（苹果不允许交叉编译）。

怎么用
------

1. 解压到一个文件夹

2. 打开终端，cd 到解压后的目录

3. 先验证代码能跑：
       python3 app_v2.py --smoke

   应该看到三行：state status / version / clock。
   如果这一步就崩，先解决问题，别急着打包。

4. 打包：
       chmod +x 打包macOS版.command
       ./打包macOS版.command

   脚本会自动建 venv、装 pywebview + pyobjc + PyInstaller，
   然后再打 .app。

   第一次会慢（要下载依赖），之后快。

5. 产物在 dist/大肥猫.app

注意事项
--------

- 需要 Python 3.11–3.14（3.15 不行）
- 建议 Homebrew 装的 python：brew install python@3.12
- 打包脚本会建 .venv-mac 虚拟环境，不污染系统 Python
- vendor/ 目录是 Windows 专用快照，mac 上不会用到（已排除在打包范围外）

验收
----

按 docs/mac-验证清单.md 逐条勾。重点看第 5 组（桌宠透明），
那是 Windows 和 macOS 差异最大的地方，也是最可能需要调的地方。

已知差异：mac 的桌宠透明靠 Tk 的窗口级透明色，边缘可能不如
Windows 的逐像素透明锐利。如果边缘有明显彩边，告诉我，可以换
PyObjC 直接建 NSWindow。
"""
        zf.writestr("怎么用-先读我.txt", readme.encode("utf-8"))

    size = OUT.stat().st_size
    print(f"完成：{size / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
