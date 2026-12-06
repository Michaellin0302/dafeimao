"""macOS 版立绘渲染：纯标准库，产出和 Windows 版完全一致的预乘 BGRA。

为什么不复用 pet_native_art：
    那个模块整体建立在 GDI+ 上（GdipLoadImageFromFile / GdipDrawString …），
    这些 DLL 在 macOS 上不存在，import 就会炸。

这里用标准库重做三件事：
    1. 解 PNG（zlib + 手写 filter 还原）—— 立绘是 RGBA PNG
    2. 缩放（最近邻 / 双线性）—— 立绘要从 1312px 缩到 168px
    3. 画气泡（圆角矩形 + 文字）—— 文字用 Tk 画不了到离屏位图，
       所以退一步：气泡作为独立图形交给 Canvas 画在猫上方（见 pet_mac_backend），
       这里只负责猫的立绘。

输出契约和 pet_native_art.render() 一致：预乘 alpha 的 BGRA 字节串，
长度 = width*height*4，可以直接喂给 CanvasBackend.show()。

未在真机验证。
"""
from __future__ import annotations

import struct
import zlib
from functools import lru_cache
from pathlib import Path


# ---------------------------------------------------------------- PNG 解码
def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unfilter(raw: bytes, width: int, height: int, bpp: int) -> bytearray:
    """按 PNG 规范逐行还原 filter，得到原始像素。"""
    stride = width * bpp
    out = bytearray(stride * height)
    pos = 0
    prev = bytearray(stride)
    for y in range(height):
        if pos >= len(raw):
            break
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if len(line) < stride:
            line.extend(b"\x00" * (stride - len(line)))
        if ftype == 1:      # Sub
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 0xFF
        elif ftype == 2:    # Up
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:    # Average
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:    # Paeth
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                upleft = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 0xFF
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return out


def decode_png(path: Path):
    """返回 (width, height, RGBA bytes)。只支持 8 位 RGB/RGBA，够用。"""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a png: " + str(path))
    pos = 8
    width = height = 0
    bit_depth = color_type = 0
    idat = bytearray()
    palette = None
    trns = None
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        payload = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, bit_depth, color_type = struct.unpack(">IIBB", payload[:10])
        elif tag == b"PLTE":
            palette = payload
        elif tag == b"tRNS":
            trns = payload
        elif tag == b"IDAT":
            idat.extend(payload)
        elif tag == b"IEND":
            break

    if bit_depth != 8:
        raise ValueError(f"only 8-bit png supported, got {bit_depth}")
    raw = zlib.decompress(bytes(idat))

    if color_type == 6:        # RGBA
        pixels = _unfilter(raw, width, height, 4)
        return width, height, bytes(pixels)
    if color_type == 2:        # RGB
        src = _unfilter(raw, width, height, 3)
        rgba = bytearray(width * height * 4)
        for i in range(width * height):
            rgba[i * 4] = src[i * 3]
            rgba[i * 4 + 1] = src[i * 3 + 1]
            rgba[i * 4 + 2] = src[i * 3 + 2]
            rgba[i * 4 + 3] = 255
        return width, height, bytes(rgba)
    if color_type == 3 and palette:      # 调色板
        src = _unfilter(raw, width, height, 1)
        rgba = bytearray(width * height * 4)
        for i in range(width * height):
            idx = src[i]
            rgba[i * 4] = palette[idx * 3]
            rgba[i * 4 + 1] = palette[idx * 3 + 1]
            rgba[i * 4 + 2] = palette[idx * 3 + 2]
            if trns and idx < len(trns):
                rgba[i * 4 + 3] = trns[idx]
            else:
                rgba[i * 4 + 3] = 255
        return width, height, bytes(rgba)
    if color_type == 0:        # 灰度
        src = _unfilter(raw, width, height, 1)
        rgba = bytearray(width * height * 4)
        for i in range(width * height):
            v = src[i]
            rgba[i * 4] = rgba[i * 4 + 1] = rgba[i * 4 + 2] = v
            rgba[i * 4 + 3] = 255
        return width, height, bytes(rgba)
    raise ValueError(f"unsupported png color type {color_type}")


# ---------------------------------------------------------------- 缩放
def _resize_rgba(src: bytes, sw: int, sh: int, dw: int, dh: int) -> bytes:
    """双线性缩放。立绘缩小 8 倍，双线性比最近邻干净很多。"""
    if sw == dw and sh == dh:
        return src
    out = bytearray(dw * dh * 4)
    xr = sw / dw
    yr = sh / dh
    for y in range(dh):
        sy = (y + 0.5) * yr - 0.5
        y0 = max(0, min(sh - 1, int(sy)))
        y1 = min(sh - 1, y0 + 1)
        fy = sy - y0
        if fy < 0:
            fy = 0.0
        for x in range(dw):
            sx = (x + 0.5) * xr - 0.5
            x0 = max(0, min(sw - 1, int(sx)))
            x1 = min(sw - 1, x0 + 1)
            fx = sx - x0
            if fx < 0:
                fx = 0.0
            i00 = (y0 * sw + x0) * 4
            i01 = (y0 * sw + x1) * 4
            i10 = (y1 * sw + x0) * 4
            i11 = (y1 * sw + x1) * 4
            o = (y * dw + x) * 4
            for c in range(4):
                top = src[i00 + c] * (1 - fx) + src[i01 + c] * fx
                bot = src[i10 + c] * (1 - fx) + src[i11 + c] * fx
                out[o + c] = int(top * (1 - fy) + bot * fy)
    return bytes(out)


# ---------------------------------------------------------------- 合成
def _blend_premultiplied(dst: bytearray, src: bytes, cw: int, ch: int,
                         iw: int, ih: int, ox: int, oy: int) -> None:
    """把 RGBA 图（iw×ih）按 source-over 合到预乘 BGRA 画布（cw×ch）上。

    ox/oy 是图左上角在画布里的位置，允许为负（图会超出画布左边/上边）。
    """
    for y in range(ih):
        ty = oy + y
        if ty < 0 or ty >= ch:
            continue
        for x in range(iw):
            tx = ox + x
            if tx < 0 or tx >= cw:
                continue
            si = (y * iw + x) * 4
            a = src[si + 3]
            if a == 0:
                continue
            r, g, b = src[si], src[si + 1], src[si + 2]
            di = (ty * cw + tx) * 4
            if a == 255:
                dst[di] = b
                dst[di + 1] = g
                dst[di + 2] = r
                dst[di + 3] = 255
                continue
            # 预乘后的目标做 source-over
            sr = r * a // 255
            sg = g * a // 255
            sb = b * a // 255
            inv = 255 - a
            dst[di] = min(255, sb + dst[di] * inv // 255)
            dst[di + 1] = min(255, sg + dst[di + 1] * inv // 255)
            dst[di + 2] = min(255, sr + dst[di + 2] * inv // 255)
            dst[di + 3] = min(255, a + dst[di + 3] * inv // 255)


@lru_cache(maxsize=8)
def _load_scaled(path_str: str, target_w: int, target_h: int) -> bytes:
    sw, sh, rgba = decode_png(Path(path_str))
    return _resize_rgba(rgba, sw, sh, target_w, target_h)


def render(path: Path, width=240, height=250, message='', happy=False,
           source_rect=None, display_width=168):
    """和 pet_native_art.render() 同签名、同输出格式（预乘 BGRA）。

    气泡不在这里画：mac 版把文字气泡交给 Tk Canvas 单独绘制，
    这样能复用系统字体、也不用在纯 Python 里做字形栅格化。
    """
    sw, sh, rgba = decode_png(Path(path))
    if source_rect:
        sx, sy, cw, ch = source_rect
        cropped = bytearray(cw * ch * 4)
        for y in range(ch):
            src_row = (sy + y) * sw * 4 + sx * 4
            cropped[y * cw * 4:(y + 1) * cw * 4] = rgba[src_row:src_row + cw * 4]
        rgba = bytes(cropped)
        sw, sh = cw, ch

    scale = min(display_width / sw, 170 / sh)
    dw = max(1, round(sw * scale))
    dh = max(1, round(sh * scale))
    resized = _load_scaled(str(path), dw, dh) if not source_rect \
        else _resize_rgba(rgba, sw, sh, dw, dh)

    canvas = bytearray(width * height * 4)
    ox = (width - dw) // 2
    oy = height - dh - 4 - (4 if happy else 0)
    _blend_premultiplied(canvas, resized, width, height, dw, dh, ox, oy)
    return bytes(canvas)
