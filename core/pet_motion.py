"""桌宠形变动画：只在局部弯曲图形，不切割图形。

画布固定 240x250，猫身 168 宽、底边落在 y≈246（睡姿 180 宽）。
所有动作都是「目标像素反查源像素」的双线性采样，位移权重在根部收敛到 0：
尾巴从身体长出来的地方不动、耳朵从头顶长出来的地方不动，
所以不会再出现矩形切口那种白洞和错位。

纯标准库；输入输出都是预乘 alpha 的 BGRA 字节串，和 UpdateLayeredWindow 直接对接。
每个角度组合只算一次并缓存，运行期每帧只是查表 + 贴图。
"""
from __future__ import annotations

import math
from functools import lru_cache

TAU = math.tau

# ---------------------------------------------------------------- 参数
# 尾巴：绕根部小幅摆动（只往外摆，避免压到身体轮廓）
TAIL_PIVOT = (182.0, 210.0)
TAIL_BOX = (166, 150, 208, 210)      # left, top, right, bottom（含位移余量）
TAIL_PERIOD = 5.2                    # 一个来回的秒数
TAIL_BIAS = 3.0                      # 中心偏外，往里只摆一点点（里面是身体）
TAIL_SWING = 6.0                     # 摆幅（度）：-3.0° ~ +9.0°

# 耳朵：偶尔抖一下，左右轮流
EAR_LEFT = {"base": (78.0, 121.0), "box": (60, 104, 96, 124)}
EAR_RIGHT = {"base": (134.0, 121.0), "box": (116, 104, 152, 124)}
EAR_AMP = 11.0                       # 抖动最大角度（度）
EAR_CYCLE = 4.6                      # 每隔多久抖一次（秒）

# 睡姿：呼吸抬背
SLEEP_BREATH_BOX = (100, 146, 212, 210)


def _smooth(x: float) -> float:
    """0→1 的平滑过渡（smoothstep），两侧导数为 0，接缝不会出现折线。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x * x * (3.0 - 2.0 * x)


def _remap(frame, out, width, height, x, y, sx, sy):
    """把 (sx, sy) 处双线性采样写回 (x, y)。预乘 alpha，可直接插值。"""
    if sx < 0.0 or sy < 0.0 or sx >= width - 1.0 or sy >= height - 1.0:
        k = (y * width + x) << 2
        out[k] = out[k + 1] = out[k + 2] = out[k + 3] = 0
        return
    x0 = int(sx)
    y0 = int(sy)
    tx = sx - x0
    ty = sy - y0
    o00 = (y0 * width + x0) << 2
    o10 = o00 + 4
    o01 = o00 + (width << 2)
    o11 = o01 + 4
    k = (y * width + x) << 2
    if not (frame[o00 + 3] or frame[o10 + 3] or frame[o01 + 3] or frame[o11 + 3]):
        out[k] = out[k + 1] = out[k + 2] = out[k + 3] = 0
        return
    f = frame
    top = f[o00] + (f[o10] - f[o00]) * tx
    bottom = f[o01] + (f[o11] - f[o01]) * tx
    out[k] = int(top + (bottom - top) * ty + 0.5)
    top = f[o00 + 1] + (f[o10 + 1] - f[o00 + 1]) * tx
    bottom = f[o01 + 1] + (f[o11 + 1] - f[o01 + 1]) * tx
    out[k + 1] = int(top + (bottom - top) * ty + 0.5)
    top = f[o00 + 2] + (f[o10 + 2] - f[o00 + 2]) * tx
    bottom = f[o01 + 2] + (f[o11 + 2] - f[o01 + 2]) * tx
    out[k + 2] = int(top + (bottom - top) * ty + 0.5)
    top = f[o00 + 3] + (f[o10 + 3] - f[o00 + 3]) * tx
    bottom = f[o01 + 3] + (f[o11 + 3] - f[o01 + 3]) * tx
    out[k + 3] = int(top + (bottom - top) * ty + 0.5)
    if out[k + 3] < 9 and not f[k + 3]:
        # 别把几乎全透明的边缘像素涂到空地上（会留下一条 2% 的淡影）
        out[k] = out[k + 1] = out[k + 2] = out[k + 3] = 0


# ---------------------------------------------------------------- 尾巴
@lru_cache(maxsize=8)
def _tail_limits(frame, width, height):
    """逐行找身体和尾巴之间那道透明缝的中点，作为尾巴区域的左界。

    只按「离尾巴根部多远」给权重的话，尾巴上方的空白里会混进身体右边缘的
    像素（被一起拖着走），在图上就是一条竖着的淡影。按行把界切在缝里，
    缝隙两边都是透明的，所以边界看不出来。
    """
    rows = []
    limit = min(width, TAIL_BOX[2] + 12)
    for y in range(TAIL_BOX[1], min(TAIL_BOX[3], height)):
        runs = []
        x = 150
        while x < limit:
            if frame[((y * width + x) << 2) + 3] > 24:
                start = x
                while x < limit and frame[((y * width + x) << 2) + 3] > 24:
                    x += 1
                runs.append((start, x))
            else:
                x += 1
        if len(runs) >= 2:
            rows.append((y, (runs[0][1] + runs[1][0]) // 2))
    return tuple(rows)


def _warp_tail(frame, width, height, angle: float) -> bytearray:
    """绕根部把尾巴往外摆 angle 度；根部权重为 0，所以连着身体不会裂开。"""
    out = bytearray(frame)
    if not angle:
        return out
    left, top, right, bottom = TAIL_BOX
    px, py = TAIL_PIVOT
    rad = math.radians(angle)
    limits = dict(_tail_limits(frame, width, height))
    for y in range(top, min(bottom, height)):
        lo = limits.get(y)
        wy = _smooth((198.0 - y) / 24.0)
        if lo is None or not wy:
            continue
        a = rad * wy
        sa = a
        ca = 1.0 - a * a * 0.5               # 小角度近似，误差 < 0.02%
        dy = y - py
        for x in range(max(left, lo), min(right, width)):
            dx = x - px
            sx = px + dx * ca + dy * sa
            sy = py - dx * sa + dy * ca
            if sx < limits.get(int(sy + 0.5) or y, lo) - 0.75:
                # 这一格原来是尾巴，但新位置映到了缝外面（身体或空地），清掉
                k = (y * width + x) << 2
                out[k] = out[k + 1] = out[k + 2] = out[k + 3] = 0
                continue
            _remap(frame, out, width, height, x, y, sx, sy)
    return out


# ---------------------------------------------------------------- 耳朵
def _warp_ear(frame, width, height, angle: float, ear: dict) -> bytearray:
    out = bytearray(frame)
    if not angle:
        return out
    left, top, right, bottom = ear["box"]
    cx, cy = ear["base"]
    rad = math.radians(angle)
    columns = [(x, 1.0 - _smooth((abs(x - cx) - 11.0) / 7.0))
               for x in range(left, min(right, width))]
    for y in range(top, min(bottom, height)):
        wy = _smooth((123.0 - y) / 9.0)       # 耳根不动，耳尖动
        if not wy:
            continue
        dy = y - cy
        for x, wx in columns:
            w = wy * wx
            if not w:
                continue
            a = rad * w
            sa = a
            ca = 1.0 - a * a * 0.5
            dx = x - cx
            _remap(frame, out, width, height, x, y,
                   cx + dx * ca + dy * sa, cy - dx * sa + dy * ca)
    return out


def _flick(t: float, start: float, dur: float) -> float:
    """一次抖耳：快速抬起，慢慢收回。"""
    u = (t - start) / dur
    if u <= 0.0 or u >= 1.0:
        return 0.0
    if u < 0.22:
        return _smooth(u / 0.22)
    return 1.0 - _smooth((u - 0.22) / 0.78)


def ear_angles(now: float):
    """按时间给出（左耳角度, 右耳角度），左右轮流；多数时间静止。"""
    index = int(now // EAR_CYCLE)
    t = now - index * EAR_CYCLE
    amount = _flick(t, 0.55, 0.62) + 0.55 * _flick(t, 1.22, 0.46)
    if index % 2 == 0:
        return -EAR_AMP * amount, 0.0
    return 0.0, EAR_AMP * amount


# ---------------------------------------------------------------- 清醒
def animate(frame, width, height, now):
    """清醒时：尾巴慢慢摆 + 偶尔抖耳。

    尾巴按 0.3° 量化（尾尖约 0.25px 一步），整轮四十来个画面，算过就缓存住；
    抖耳持续时间短，直接叠上去，不占缓存。
    """
    tail = round((TAIL_BIAS + TAIL_SWING * math.sin(TAU * now / TAIL_PERIOD)) / 0.3) * 0.3
    out = _tail_frame(frame, width, height, tail)
    left, right = ear_angles(now)
    if left or right:
        out = _ear_frame(out, width, height, float(round(left)), float(round(right)))
    return out


@lru_cache(maxsize=64)
def _tail_frame(frame, width, height, tail):
    # -3° ~ +9° 按 0.3° 量化是 41 个画面，缓存要装得下一整轮，
    # 否则 LRU 每帧都在淘汰，等于每帧重算。
    if not tail:
        return frame
    return bytes(_warp_tail(frame, width, height, tail))


def _ear_frame(frame, width, height, ear_l, ear_r):
    out = _warp_ear(frame, width, height, ear_l, EAR_LEFT) if ear_l else frame
    if ear_r:
        out = _warp_ear(out, width, height, ear_r, EAR_RIGHT)
    return out if isinstance(out, bytes) else bytes(out)


# ---------------------------------------------------------------- 睡觉
def animate_sleep(frame, width, height, now):
    """睡着时：背随呼吸轻轻起伏（幅度约 1.5px）。"""
    breath = 1.5 * (0.5 - 0.5 * math.cos(TAU * now / 5.4))
    return _sleep_frame(frame, width, height, round(breath * 2) / 2.0)


@lru_cache(maxsize=8)
def _sleep_frame(frame, width, height, breath):
    return bytes(_warp_breath(frame, width, height, breath))


def _warp_breath(frame, width, height, breath: float) -> bytearray:
    out = bytearray(frame)
    if not breath:
        return out
    left, top, right, bottom = SLEEP_BREATH_BOX
    cx, cy, sx2, sy2 = 158.0, 184.0, 46.0, 26.0
    weights = [(x, math.exp(-(((x - cx) / sx2) ** 2)))
               for x in range(left, min(right, width))]
    for y in range(top, min(bottom, height)):
        gy = math.exp(-(((y - cy) / sy2) ** 2))
        if gy < 0.02:
            continue
        for x, gx in weights:
            g = gx * gy
            if g < 0.02:
                continue
            _remap(frame, out, width, height, x, y, x, y + breath * g)
    return out
