"""把已安装的 proxy_tools 打成标准 wheel（它上游只发 sdist，目标机不该现场构建）。

用法：python -X utf8 tools/make_proxy_wheel.py
产物：wheels/proxy_tools-0.1.0-py3-none-any.whl
"""
from __future__ import annotations

import base64
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WHEELS = ROOT / "wheels"
NAME = "proxy_tools"
VERSION = "0.1.0"

METADATA = """Metadata-Version: 2.1
Name: proxy-tools
Version: 0.1.0
Summary: Proxy object for Python
Home-page: https://github.com/jtushman/proxy_tools
Author: Jonathan Tushman
License: MIT
Classifier: Programming Language :: Python :: 3
"""

WHEEL = """Wheel-Version: 1.0
Generator: dafeimao-vendor
Root-Is-Purelib: true
Tag: py3-none-any
"""


def digest(data: bytes) -> str:
    h = hashlib.sha256(data).digest()
    return "sha256=" + base64.urlsafe_b64encode(h).rstrip(b"=").decode()


def main() -> int:
    try:
        import proxy_tools  # noqa: F401
    except Exception:
        print("本机没有 proxy_tools，无法生成 wheel")
        return 1

    src = Path(proxy_tools.__file__).parent
    WHEELS.mkdir(parents=True, exist_ok=True)
    target = WHEELS / f"{NAME}-{VERSION}-py3-none-any.whl"
    if target.exists():
        target.unlink()

    entries = []
    for path in sorted(src.rglob("*")):
        if path.is_dir() or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(src.parent).as_posix()
        entries.append((rel, path.read_bytes()))

    dist_info = f"{NAME}-{VERSION}.dist-info"
    entries.append((f"{dist_info}/METADATA", METADATA.encode("utf-8")))
    entries.append((f"{dist_info}/WHEEL", WHEEL.encode("utf-8")))

    record_lines = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
            record_lines.append(f"{name},{digest(data)},{len(data)}")
        record_lines.append(f"{dist_info}/RECORD,,")
        zf.writestr(f"{dist_info}/RECORD", "\n".join(record_lines) + "\n")

    print("wheel →", target, f"({target.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
