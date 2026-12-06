"""抠图核心：白底源图 → 干净的透明 PNG。

这一版解决上一版的三个问题（用户反馈「图里图外都有白线」）：
    1. 外缘白边：旧版边缘一圈保留 alpha=255 的近白像素，形成白描边。
       新版对边缘带做「白底反解」求 alpha，并把颜色反预乘回去。
    2. 缩放白线：旧版透明像素的 RGB 仍是纯白，任何缩放/抗锯齿都会渗出白线。
       新版做**颜色外扩（color bleed）**，把边缘颜色填进透明区。
    3. 封闭白块：叶片之间被包住的背景白块（泛洪到不了）。
       用「填充孔洞后是否含彩色」来区分背景白块与白花（雏菊中心是黄的，背景没有），
       只删前者。

用法（由 tools/artslice.py 调用）：
    from matte import cutout
    img = cutout(rgb_array, bg_mask)
"""
from __future__ import annotations

from collections import deque

import numpy as np
from PIL import Image

BG_LEVEL = 255.0
MIN_DENOM = 12.0          # 反解 alpha 时，通道差太小的不要参与
EDGE_BAND = 3             # 边缘参考带（像素）


def fill_holes(mask: np.ndarray) -> np.ndarray:
    """把 mask 的内部孔洞填满（从边界泛洪“非 mask”，剩下的就是实心）。"""
    h, w = mask.shape
    outside = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not mask[y, x] and not outside[y, x]:
                outside[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if not mask[y, x] and not outside[y, x]:
                outside[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and not mask[ny, nx] and not outside[ny, nx]:
                outside[ny, nx] = True
                q.append((ny, nx))
    return ~outside


def color_bleed(rgb: np.ndarray, known: np.ndarray, rounds: int = 4) -> np.ndarray:
    """把已知区域的颜色向未知区域（透明区）扩散，避免缩放时渗出白边。"""
    out = rgb.astype(np.float32).copy()
    have = known.copy()
    h, w, _ = out.shape
    for _ in range(rounds):
        shifted = []
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            src_y = slice(max(0, dy), h + min(0, dy))
            dst_y = slice(max(0, -dy), h + min(0, -dy))
            src_x = slice(max(0, dx), w + min(0, dx))
            dst_x = slice(max(0, -dx), w + min(0, -dx))
            acc = np.zeros_like(out)
            m = np.zeros((h, w), bool)
            acc[dst_y, dst_x] = out[src_y, src_x]
            m[dst_y, dst_x] = have[src_y, src_x]
            shifted.append((acc, m))
        total = np.zeros_like(out)
        count = np.zeros((h, w), np.float32)
        for acc, m in shifted:
            total += acc * m[..., None]
            count += m.astype(np.float32)
        mask = (~have) & (count > 0)
        if not mask.any():
            break
        out[mask] = total[mask] / count[mask][:, None]
        have = have | mask
    return out


def local_reference(rgb: np.ndarray, core: np.ndarray, band: np.ndarray,
                    rounds: int = EDGE_BAND) -> np.ndarray:
    """给边缘带的每个像素找“内部参考色”（离它最近的 core 颜色）。"""
    ref = rgb.astype(np.float32).copy()
    have = core.copy()
    h, w, _ = ref.shape
    for _ in range(rounds):
        total = np.zeros_like(ref)
        count = np.zeros((h, w), np.float32)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            src_y = slice(max(0, dy), h + min(0, dy))
            dst_y = slice(max(0, -dy), h + min(0, -dy))
            src_x = slice(max(0, dx), w + min(0, dx))
            dst_x = slice(max(0, -dx), w + min(0, -dx))
            acc = np.zeros_like(ref)
            m = np.zeros((h, w), bool)
            acc[dst_y, dst_x] = ref[src_y, src_x]
            m[dst_y, dst_x] = have[src_y, src_x]
            total += acc * m[..., None]
            count += m.astype(np.float32)
        grow = (~have) & (count > 0)
        if not grow.any():
            break
        ref[grow] = total[grow] / count[grow][:, None]
        have = have | grow
    return ref


def cutout(rgb: np.ndarray, bg: np.ndarray, clean_enclosed: bool = True):
    """rgb: HxWx3 uint8；bg: HxW bool（True=背景）。返回 RGBA Image。"""
    h, w, _ = rgb.shape
    fg = ~bg
    if not fg.any():
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # ---- 1) 封闭白块清理（只删“不含彩色孔洞”的大白块，保留雏菊这类白花）----
    if clean_enclosed:
        mn = rgb.min(axis=2)
        mx = rgb.max(axis=2)
        whiteish = fg & (mn >= 238) & ((mx - mn) <= 12)
        # 连通域
        seen = np.zeros((h, w), bool)
        sat = (mx - mn)
        for y in range(h):
            for x in range(w):
                if whiteish[y, x] and not seen[y, x]:
                    q = deque([(y, x)])
                    seen[y, x] = True
                    pts = []
                    while q:
                        cy, cx = q.popleft()
                        pts.append((cy, cx))
                        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            ny, nx = cy + dy, cx + dx
                            if 0 <= ny < h and 0 <= nx < w and whiteish[ny, nx] and not seen[ny, nx]:
                                seen[ny, nx] = True
                                q.append((ny, nx))
                    if len(pts) < 120:
                        continue
                    comp = np.zeros((h, w), bool)
                    ys = [p[0] for p in pts]
                    xs = [p[1] for p in pts]
                    comp[ys, xs] = True
                    inner = fill_holes(comp) & ~comp
                    # 孔洞里有明显彩色 → 是白花/白果，保留
                    if inner.any() and sat[inner].max() > 40:
                        continue
                    fg[ys, xs] = False

    # ---- 2) 边缘带与内部参考色 ----
    border = fg & ~_erode(fg, 1)
    band = _dilate(border, EDGE_BAND) & fg
    core = fg & ~band
    if not core.any():          # 太细的素材（鱼须）：整块都算边缘
        core = fg.copy()
    ref = local_reference(rgb.astype(np.float32), core, band)

    # ---- 3) 白底反解 alpha + 反预乘 ----
    obs = rgb.astype(np.float32)
    alpha = np.ones((h, w), np.float32)
    denom = BG_LEVEL - ref
    valid = denom > MIN_DENOM
    est = (BG_LEVEL - obs) / np.where(valid, denom, 1.0)
    est = np.clip(est, 0.0, 1.0)
    est[~valid] = 1.0
    # 取通道中位数，避免单通道噪声
    band_alpha = np.median(est, axis=2)
    alpha[band] = band_alpha[band]
    alpha[~fg] = 0.0
    alpha = np.clip(alpha, 0.0, 1.0)

    # 反预乘：obs = a*F + (1-a)*BG  →  F = (obs - (1-a)*BG)/a
    safe = alpha[..., None].copy()
    safe[safe < 0.02] = 0.02
    un = (obs - (1.0 - alpha[..., None]) * BG_LEVEL) / safe
    un = np.clip(un, 0.0, 255.0)
    use = (alpha > 0.02) & (alpha < 0.995) & band
    out_rgb = ref.copy()
    out_rgb[use] = un[use]

    # ---- 4) 颜色外扩到整个透明区（防缩放白线）----
    # 封闭间隙的中心离边缘可能有十几像素，扩散圈数要够；否则缩略图会渗出白线。
    out_rgb = color_bleed(out_rgb, alpha > 0.02, rounds=24)

    out = np.dstack([np.clip(out_rgb, 0, 255).astype(np.uint8),
                     np.clip(alpha * 255.0, 0, 255).astype(np.uint8)])
    img = Image.fromarray(out, "RGBA")
    bbox = img.getbbox()
    return img.crop(bbox) if bbox else img


def _shift_neighbors(mask):
    h, w = mask.shape
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        out = np.zeros((h, w), bool)
        src_y = slice(max(0, dy), h + min(0, dy))
        dst_y = slice(max(0, -dy), h + min(0, -dy))
        src_x = slice(max(0, dx), w + min(0, dx))
        dst_x = slice(max(0, -dx), w + min(0, -dx))
        out[dst_y, dst_x] = mask[src_y, src_x]
        yield out


def _dilate(mask, rounds=1):
    out = mask.copy()
    for _ in range(rounds):
        grown = out.copy()
        for shifted in _shift_neighbors(out):
            grown |= shifted
        out = grown
    return out


def _erode(mask, rounds=1):
    out = mask.copy()
    for _ in range(rounds):
        shrunk = out.copy()
        for shifted in _shift_neighbors(out):
            shrunk &= shifted
        out = shrunk
    return out
