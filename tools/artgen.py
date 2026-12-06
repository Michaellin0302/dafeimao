"""大肥猫 V2 美术生成器 · Soft Illustration（暖色圆润 2D 插画）。

这是「设计阶段工具」，不参与运行时：
    运行中的大肥猫只读取它产出的 PNG + JSON 清单，不认识这个脚本。

风格规则（与 10_UI_DIRECTION / 08_FUTURE_ART 一致）：
    - 暖棕描边、单层底色 + 一层阴影 + 克制的受光
    - 奶油 / 燕麦 / 蜜桃 / 鼠尾草绿 / 陶土 / 灰蓝
    - 统一左上光源
    - 桌面尺寸下轮廓清楚、少纹理
    - 动物 / 作物 / 鱼 / 蟹 / 水草 / 场景同一套语言

用法：
    python -X utf8 tools/artgen.py            # 生成全部
    python -X utf8 tools/artgen.py --only cat # 只生成某一类
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "assets"

# ----------------------------------------------------------------- 色板
PALETTE = {
    "outline": "#6B533D",        # 暖棕描边
    "cream": "#F7E7CE",
    "cream_light": "#FFF6E6",
    "oatmeal": "#E6D0AC",
    "oatmeal_dark": "#C9AC83",
    "peach": "#F6C9B4",
    "peach_dark": "#E9A98F",
    "sage": "#A9C1A0",
    "sage_dark": "#7F9C79",
    "terracotta": "#C97C5D",
    "terracotta_dark": "#A9603F",
    "muted_blue": "#8FB3C4",
    "muted_blue_dark": "#6C93A6",
    "shadow": "#5A4433",
    "eye": "#4A3626",
    "white": "#FFFFFF",
    "nose": "#C98B7A",
}

SS = 4  # 超采样倍数：先画 4 倍大再缩小，边缘才干净


class Canvas:
    """一张透明画布，坐标用「逻辑像素」，内部按 SS 倍放大绘制。"""

    def __init__(self, width: int, height: int):
        self.w, self.h = width, height
        self.image = Image.new("RGBA", (width * SS, height * SS), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)

    def _s(self, box):
        return tuple(int(round(value * SS)) for value in box)

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.draw.ellipse(self._s(box), fill=fill, outline=outline,
                          width=max(1, int(round(width * SS))))

    def rounded(self, box, radius, fill=None, outline=None, width=1):
        self.draw.rounded_rectangle(self._s(box), radius=int(radius * SS), fill=fill,
                                    outline=outline, width=max(1, int(round(width * SS))))

    def rect(self, box, fill=None, outline=None, width=1):
        self.draw.rectangle(self._s(box), fill=fill, outline=outline,
                            width=max(1, int(round(width * SS))))

    def polygon(self, points, fill=None, outline=None, width=1):
        pts = [(int(round(x * SS)), int(round(y * SS))) for x, y in points]
        self.draw.polygon(pts, fill=fill)
        if outline:
            self.draw.line(pts + [pts[0]], fill=outline,
                           width=max(1, int(round(width * SS))), joint="curve")

    def line(self, points, fill, width=1):
        pts = [(int(round(x * SS)), int(round(y * SS))) for x, y in points]
        self.draw.line(pts, fill=fill, width=max(1, int(round(width * SS))), joint="curve")

    def arc(self, box, start, end, fill, width=1):
        self.draw.arc(self._s(box), start, end, fill=fill,
                      width=max(1, int(round(width * SS))))

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # 缩小前先做 alpha 预乘，避免透明区域的黑边渗进半透明边缘
        premultiplied = self.image.convert("RGBa")
        out = premultiplied.resize((self.w, self.h), Image.LANCZOS).convert("RGBA")
        out.save(path, "PNG", optimize=True)
        return path


def soft_shadow(canvas: Canvas, box, alpha=40):
    """统一左上光源 → 阴影落右下，轻而柔和。"""
    layer = Image.new("RGBA", canvas.image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x1, y1, x2, y2 = canvas._s(box)
    draw.ellipse((x1 + 6 * SS, y1 + 8 * SS, x2 + 6 * SS, y2 + 8 * SS),
                 fill=(90, 68, 51, alpha))
    layer = layer.filter(ImageFilter.GaussianBlur(3 * SS))
    canvas.image.alpha_composite(layer)


# ================================================================= 猫
def draw_cat(look: str, state: str, frame: int, size=(160, 150)) -> Canvas:
    """奶油猫：圆头、桃色内耳、圆爪、卷尾，安静坐姿。

    state: idle / blink / happy / eat / play / sleep / wake
    所有帧的脚底锚点固定在 (80, 146)，画布尺寸一致。
    """
    canvas = Canvas(*size)
    body = PALETTE["cream"]
    line = PALETTE["outline"]
    ear = PALETTE["peach"]
    cx, floor = size[0] / 2, size[1] - 6

    bob = 0.0
    if state == "play":
        bob = -3 if frame % 2 else 0
    if state == "eat":
        bob = 1.5 if frame % 2 else 0
    if state == "idle":
        bob = -0.8 if frame == 0 else 0.0

    top = floor - 74 + bob
    soft_shadow(canvas, (cx - 40, floor - 12, cx + 40, floor + 2), alpha=34)

    # 卷尾（右侧）
    tail_wag = {0: 0, 1: -4, 2: 2}.get(frame % 3, 0) if state in ("play", "happy") else 0
    canvas.arc((cx + 14, floor - 44 + tail_wag, cx + 62, floor - 2 + tail_wag),
               start=200, end=20, fill=line, width=7)
    canvas.arc((cx + 14, floor - 44 + tail_wag, cx + 62, floor - 2 + tail_wag),
               start=200, end=20, fill=body, width=4)

    # 身体
    canvas.ellipse((cx - 34, top + 34, cx + 34, floor), fill=body, outline=line, width=2.4)
    # 肚皮受光（左上）
    canvas.ellipse((cx - 22, top + 46, cx + 6, floor - 8), fill=PALETTE["cream_light"])

    # 耳朵
    ear_drop = 0.0
    if state in ("happy", "play"):
        ear_drop = 1.5
    if state == "sleep":
        ear_drop = 3.0
    canvas.polygon([(cx - 30, top + 24), (cx - 20, top - 4 + ear_drop), (cx - 6, top + 18)],
                   fill=body, outline=line, width=2.2)
    canvas.polygon([(cx + 30, top + 24), (cx + 20, top - 4 + ear_drop), (cx + 6, top + 18)],
                   fill=body, outline=line, width=2.2)
    canvas.polygon([(cx - 26, top + 21), (cx - 20, top + 4 + ear_drop), (cx - 10, top + 18)],
                   fill=ear)
    canvas.polygon([(cx + 26, top + 21), (cx + 20, top + 4 + ear_drop), (cx + 10, top + 18)],
                   fill=ear)

    # 头
    canvas.ellipse((cx - 32, top - 2, cx + 32, top + 56), fill=body, outline=line, width=2.4)

    # 腮红
    cheek = PALETTE["peach"]
    canvas.ellipse((cx - 26, top + 32, cx - 12, top + 42), fill=cheek)
    canvas.ellipse((cx + 12, top + 32, cx + 26, top + 42), fill=cheek)

    # 眼睛
    eye_y = top + 26
    if state == "sleep" or state == "blink":
        for dx in (-13, 13):
            canvas.arc((cx + dx - 8, eye_y - 4, cx + dx + 8, eye_y + 6), 200, 340, line, 2.0)
    elif state in ("happy", "play"):
        for dx in (-13, 13):
            canvas.arc((cx + dx - 8, eye_y - 6, cx + dx + 8, eye_y + 6), 20, 160, line, 2.0)
    else:
        for dx in (-13, 13):
            canvas.ellipse((cx + dx - 4, eye_y - 4, cx + dx + 4, eye_y + 6), fill=PALETTE["eye"])
            canvas.ellipse((cx + dx - 2, eye_y - 2, cx + dx + 1, eye_y + 1), fill=PALETTE["white"])

    # 鼻子 + 嘴
    canvas.polygon([(cx - 3, eye_y + 11), (cx + 3, eye_y + 11), (cx, eye_y + 15)],
                   fill=PALETTE["nose"])
    if state in ("happy", "play", "eat"):
        canvas.arc((cx - 7, eye_y + 13, cx + 7, eye_y + 25), 0, 180, line, 1.8)
    else:
        canvas.arc((cx - 7, eye_y + 13, cx, eye_y + 20), 0, 160, line, 1.6)
        canvas.arc((cx, eye_y + 13, cx + 7, eye_y + 20), 20, 180, line, 1.6)

    # 胡须
    for side in (-1, 1):
        for dy in (0, 4):
            canvas.line([(cx + side * 20, eye_y + 14 + dy), (cx + side * 34, eye_y + 11 + dy)],
                        line, 1.0)

    # 前爪
    canvas.ellipse((cx - 30, floor - 12, cx - 6, floor + 2), fill=body, outline=line, width=1.8)
    canvas.ellipse((cx + 6, floor - 12, cx + 30, floor + 2), fill=body, outline=line, width=1.8)

    # 睡觉的 z
    if state == "sleep":
        canvas.line([(cx + 40, top + 2), (cx + 52, top + 2), (cx + 40, top + 14),
                     (cx + 52, top + 14)], line, 1.6)
    return canvas


# ================================================================= 狗
def draw_dog(look: str, state: str, frame: int, size=(160, 150)) -> Canvas:
    """燕麦狗：垂耳、圆口鼻、踏实坐姿，狗味明确；与猫同画布同锚点。"""
    canvas = Canvas(*size)
    body = PALETTE["oatmeal"] if look == "oatmeal" else PALETTE["peach"]
    ear = PALETTE["oatmeal_dark"] if look == "oatmeal" else PALETTE["terracotta"]
    line = PALETTE["outline"]
    cx, floor = size[0] / 2, size[1] - 6

    bob = 0.0
    if state == "play":
        bob = -3 if frame % 2 else 0
    if state == "eat":
        bob = 2 if frame % 2 else 0
    top = floor - 76 + bob

    soft_shadow(canvas, (cx - 40, floor - 12, cx + 40, floor + 2), alpha=34)

    # 尾巴（短而粗，轻轻摆）
    wag = {0: -3, 1: 3, 2: 0}.get(frame % 3, 0) if state in ("play", "happy", "wake") else 0
    canvas.line([(cx + 30, floor - 22), (cx + 46 + wag, floor - 44)], line, 9)
    canvas.line([(cx + 30, floor - 22), (cx + 46 + wag, floor - 44)], body, 5)

    # 身体
    canvas.ellipse((cx - 34, top + 36, cx + 34, floor), fill=body, outline=line, width=2.4)
    canvas.ellipse((cx - 20, top + 48, cx + 8, floor - 8), fill=PALETTE["cream_light"])

    # 头（比猫略宽，显得敦实）
    canvas.ellipse((cx - 34, top, cx + 34, top + 58), fill=body, outline=line, width=2.4)

    # 垂耳
    ear_lift = 2 if state in ("happy", "play", "wake") else 0
    canvas.ellipse((cx - 44, top + 6 - ear_lift, cx - 18, top + 48 - ear_lift),
                   fill=ear, outline=line, width=2.0)
    canvas.ellipse((cx + 18, top + 6 - ear_lift, cx + 44, top + 48 - ear_lift),
                   fill=ear, outline=line, width=2.0)

    # 口鼻
    canvas.ellipse((cx - 15, top + 28, cx + 15, top + 50), fill=PALETTE["cream_light"],
                   outline=line, width=1.8)
    canvas.ellipse((cx - 5, top + 30, cx + 5, top + 38), fill=PALETTE["nose"])

    # 眼睛
    eye_y = top + 22
    head_tilt = 1.5 if state in ("play", "happy") and frame % 2 else 0
    if state in ("sleep", "blink"):
        for dx in (-14, 14):
            canvas.arc((cx + dx - 8, eye_y - 4 + head_tilt, cx + dx + 8, eye_y + 6 + head_tilt),
                       200, 340, line, 2.0)
    elif state in ("happy", "play"):
        for dx in (-14, 14):
            canvas.arc((cx + dx - 8, eye_y - 6, cx + dx + 8, eye_y + 6), 20, 160, line, 2.0)
    else:
        for dx in (-14, 14):
            canvas.ellipse((cx + dx - 4, eye_y - 4, cx + dx + 4, eye_y + 6), fill=PALETTE["eye"])
            canvas.ellipse((cx + dx - 2, eye_y - 2, cx + dx + 1, eye_y + 1), fill=PALETTE["white"])

    # 嘴
    if state in ("happy", "play", "eat", "wake"):
        canvas.arc((cx - 8, top + 36, cx + 8, top + 50), 0, 180, line, 1.8)
    else:
        canvas.line([(cx, top + 38), (cx, top + 42)], line, 1.6)
        canvas.arc((cx - 8, top + 38, cx, top + 46), 0, 160, line, 1.6)
        canvas.arc((cx, top + 38, cx + 8, top + 46), 20, 180, line, 1.6)

    # 前爪
    canvas.ellipse((cx - 30, floor - 12, cx - 6, floor + 2), fill=body, outline=line, width=1.8)
    canvas.ellipse((cx + 6, floor - 12, cx + 30, floor + 2), fill=body, outline=line, width=1.8)

    if state == "sleep":
        canvas.line([(cx + 40, top + 6), (cx + 52, top + 6), (cx + 40, top + 18),
                     (cx + 52, top + 18)], line, 1.6)
    return canvas


# ================================================================= 作物
CROP_ART = {
    "carrot": {"leaf": PALETTE["sage_dark"], "fruit": PALETTE["terracotta"]},
    "wheat": {"leaf": PALETTE["sage"], "fruit": "#D9B96A"},
    "berry": {"leaf": PALETTE["sage_dark"], "fruit": "#D9737F"},
    "pumpkin": {"leaf": PALETTE["sage_dark"], "fruit": "#E09A4F"},
    "sunflower": {"leaf": PALETTE["sage"], "fruit": "#E7BE55"},
    "succulent": {"leaf": "#8FB593", "fruit": PALETTE["peach"]},
    "cactus": {"leaf": "#94B07A", "fruit": PALETTE["sage_dark"]},
    "pothos": {"leaf": PALETTE["sage_dark"], "fruit": "#5E8C5E"},
}


def draw_crop(crop_id: str, stage: int, size=(80, 80)) -> Canvas:
    """作物：stage 0/1/2 生长、3 成熟。

    小尺寸下靠「整体轮廓 + 主色块」辨认，不靠细节：
    每个阶段整体都更大更实，成熟态有明显的主果实形状。
    """
    canvas = Canvas(*size)
    colors = CROP_ART[crop_id]
    line = PALETTE["outline"]
    cx = size[0] / 2
    base = size[1] - 6

    heights = {0: 10, 1: 18, 2: 26, 3: 40}
    height = heights.get(stage, 10)
    stem_top = base - height
    leaf_r = 5 + stage * 2.5

    # 茎（成熟作物更粗，远看也立得住）
    if crop_id in ("carrot", "berry", "pumpkin", "sunflower", "pothos"):
        canvas.line([(cx, base), (cx, stem_top + 2)], PALETTE["sage_dark"], 2.0 + stage * 0.5)

    for side in (-1, 1):
        canvas.ellipse((cx + side * leaf_r - 8, stem_top - 3,
                        cx + side * leaf_r + 4, stem_top + 9),
                       fill=colors["leaf"], outline=line, width=1.4)

    if stage < 3:
        # 生长中：只长叶子，体量变大
        if stage >= 2:
            canvas.ellipse((cx - 6, stem_top - 6, cx + 6, stem_top + 6),
                           fill=colors["fruit"], outline=line, width=1.4)
        return canvas

    # ---- 成熟态：主果实要「一眼认得出」 ----
    if crop_id == "carrot":
        canvas.polygon([(cx - 9, stem_top + 4), (cx + 9, stem_top + 4), (cx, base)],
                       fill=colors["fruit"], outline=line, width=2.0)
        canvas.arc((cx - 20, stem_top - 10, cx - 4, stem_top + 6), 200, 340, colors["leaf"], 2.4)
        canvas.arc((cx + 4, stem_top - 10, cx + 20, stem_top + 6), 200, 340, colors["leaf"], 2.4)
    elif crop_id == "wheat":
        for dx in (-7, 0, 7):
            canvas.line([(cx + dx * 0.4, base), (cx + dx, stem_top)], colors["leaf"], 2.0)
            canvas.ellipse((cx + dx - 4, stem_top - 9, cx + dx + 4, stem_top + 5),
                           fill=colors["fruit"], outline=line, width=1.4)
    elif crop_id == "berry":
        for dx, dy in ((-7, 8), (7, 8), (-3, 16), (4, 16)):
            canvas.ellipse((cx + dx - 6, stem_top + dy - 6, cx + dx + 6, stem_top + dy + 6),
                           fill=colors["fruit"], outline=line, width=1.4)
    elif crop_id == "pumpkin":
        canvas.ellipse((cx - 16, base - 24, cx + 16, base), fill=colors["fruit"],
                       outline=line, width=2.0)
        canvas.line([(cx, base - 22), (cx, base - 2)], colors.get("leaf", "#B06A34"), 1.4)
    elif crop_id == "sunflower":
        for index in range(8):
            angle = math.radians(index * 45)
            px, py = cx + math.cos(angle) * 9, stem_top + math.sin(angle) * 9
            canvas.ellipse((px - 5, py - 5, px + 5, py + 5), fill=colors["fruit"],
                           outline=line, width=1.2)
        canvas.ellipse((cx - 5, stem_top - 5, cx + 5, stem_top + 5), fill="#7A5A2E")
    elif crop_id == "succulent":
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            px, py = cx + math.cos(rad) * 10, base - 16 + math.sin(rad) * 10
            canvas.ellipse((px - 7, py - 7, px + 7, py + 7), fill=colors["leaf"],
                           outline=line, width=1.2)
        canvas.ellipse((cx - 6, base - 22, cx + 6, base - 10), fill=colors["fruit"])
    elif crop_id == "cactus":
        canvas.rounded((cx - 8, base - 32, cx + 8, base - 2), 8, fill=colors["leaf"],
                       outline=line, width=2.0)
        canvas.rounded((cx - 20, base - 24, cx - 6, base - 16), 4, fill=colors["leaf"],
                       outline=line, width=1.4)
        canvas.rounded((cx + 6, base - 20, cx + 20, base - 12), 4, fill=colors["leaf"],
                       outline=line, width=1.4)
        canvas.ellipse((cx - 3, base - 38, cx + 3, base - 32), fill=colors["fruit"])
    elif crop_id == "pothos":
        for dx, dy in ((-10, 6), (10, 6), (-6, 18), (6, 18), (0, 28)):
            canvas.ellipse((cx + dx - 8, stem_top + dy - 7, cx + dx + 8, stem_top + dy + 7),
                           fill=colors["leaf"], outline=line, width=1.4)
    return canvas


def draw_plot(variant: str, size=(96, 80)) -> Canvas:
    """田地：empty / soil / watered。统一略俯视。"""
    canvas = Canvas(*size)
    line = PALETTE["outline"]
    top = 12
    bottom = size[1] - 10
    left, right = 6, size[0] - 6
    soil = {"empty": "#CDB08A", "soil": "#C29E73", "watered": "#9C7F5C"}[variant]
    canvas.rounded((left, top, right, bottom), 10, fill=soil, outline=line, width=2.0)
    # 三道犁沟
    for index in range(3):
        y = top + 16 + index * 14
        canvas.line([(left + 10, y), (right - 10, y)], "#B08F68" if variant != "watered" else "#8A7052", 2.0)
    if variant == "watered":
        for index in range(3):
            y = top + 22 + index * 14
            canvas.line([(left + 14, y), (right - 16, y)], "#7E6449", 1.4)
    return canvas


# ================================================================= 鱼
FISH_ART = {
    "crucian": {"body": PALETTE["muted_blue"], "fin": PALETTE["muted_blue_dark"], "w": 46, "h": 24},
    "carp": {"body": "#DCA968", "fin": PALETTE["terracotta"], "w": 50, "h": 26},
    "grass": {"body": "#8FAE7C", "fin": PALETTE["sage_dark"], "w": 52, "h": 24},
    "bass": {"body": "#9FB6C0", "fin": PALETTE["muted_blue_dark"], "w": 50, "h": 26},
    "koi": {"body": "#EFC9B6", "fin": PALETTE["terracotta"], "w": 48, "h": 24},
    "moon": {"body": "#B7A9D8", "fin": "#9A8BC2", "w": 44, "h": 26},
    "arowana": {"body": "#E4C36B", "fin": "#C7A03E", "w": 58, "h": 22},
    "angel": {"body": "#8FCBD6", "fin": "#6BAEBB", "w": 42, "h": 34},
}


def draw_fish(fish_id: str, frame: int, size=(72, 44)) -> Canvas:
    """鱼：靠体型 / 鳍 / 尾 / 淡淡的色斑区分；游泳 2 帧。"""
    canvas = Canvas(*size)
    art = FISH_ART[fish_id]
    line = PALETTE["outline"]
    cx = size[0] / 2 + 2
    cy = size[1] / 2
    w = art["w"] * 0.8
    h = art["h"] * 0.8

    swim = 2 if frame % 2 else -2
    tail_x = cx + w / 2 - 2

    # 尾
    canvas.polygon([(tail_x, cy), (tail_x + 12, cy - 9 + swim), (tail_x + 12, cy + 9 + swim)],
                   fill=art["fin"], outline=line, width=1.6)
    # 身体
    canvas.ellipse((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2),
                   fill=art["body"], outline=line, width=1.8)
    # 背鳍
    canvas.polygon([(cx - w / 4, cy - h / 2 + 2), (cx, cy - h / 2 - 7), (cx + w / 4, cy - h / 2 + 2)],
                   fill=art["fin"], outline=line, width=1.4)
    # 腹鳍
    canvas.polygon([(cx - 2, cy + h / 2 - 2), (cx + 4, cy + h / 2 + 6), (cx + 10, cy + h / 2 - 2)],
                   fill=art["fin"], outline=line, width=1.2)
    # 鳃线
    canvas.arc((cx - w / 2 + 8, cy - h / 3, cx - w / 2 + 20, cy + h / 3), 300, 60, line, 1.2)
    # 眼睛
    eye_x = cx - w / 2 + 12
    canvas.ellipse((eye_x - 3.5, cy - 5.5, eye_x + 3.5, cy + 1.5), fill=PALETTE["eye"])
    canvas.ellipse((eye_x - 1.5, cy - 4, eye_x + 0.5, cy - 2), fill=PALETTE["white"])

    # 斑点：只给几种鱼，克制
    if fish_id == "koi":
        canvas.ellipse((cx - 6, cy - 6, cx + 4, cy + 2), fill=PALETTE["terracotta"])
    elif fish_id == "carp":
        for dx in (-8, 2, 12):
            canvas.ellipse((cx + dx, cy - 3, cx + dx + 5, cy + 2), fill="#C08A4E")
    elif fish_id == "moon":
        canvas.ellipse((cx - 4, cy - 10, cx + 6, cy - 2), fill="#FFF0C9")
    return canvas


def draw_crab(frame: int, size=(56, 44)) -> Canvas:
    """螃蟹：陶土色壳、清楚的大钳、成对腿。idle + 横着走两帧。"""
    canvas = Canvas(*size)
    line = PALETTE["outline"]
    cx = size[0] / 2
    cy = size[1] / 2 + 2
    step = {0: 0, 1: 2, 2: -2}.get(frame % 3, 0)

    for side in (-1, 1):
        for index in range(3):
            y = cy + 2 + index * 5
            canvas.line([(cx + side * 10, y), (cx + side * (18 + index * 3), y + 4 + step * side * 0.4)],
                        line, 2.2)
        # 大钳
        claw_x = cx + side * 20
        canvas.ellipse((claw_x - 7, cy - 14 - (2 if frame % 2 else 0),
                        claw_x + 7, cy - 2), fill=PALETTE["terracotta"], outline=line, width=1.8)
        canvas.polygon([(claw_x + side * 3, cy - 12), (claw_x + side * 10, cy - 16),
                        (claw_x + side * 9, cy - 7)], fill=PALETTE["terracotta_dark"],
                       outline=line, width=1.2)

    canvas.ellipse((cx - 13, cy - 9, cx + 13, cy + 7),
                   fill=PALETTE["terracotta"], outline=line, width=2.0)
    canvas.ellipse((cx - 7, cy - 6, cx + 1, cy - 1), fill=PALETTE["terracotta_dark"])
    for dx in (-6, 6):
        canvas.ellipse((cx + dx - 2, cy - 8, cx + dx + 2, cy - 4), fill=PALETTE["eye"])
    return canvas


def draw_seaweed(kind: str, frame: int, size=(40, 96)) -> Canvas:
    """水草：宽叶 / 长带两种，轻轻摇摆。贴着池塘边缘放。"""
    canvas = Canvas(*size)
    line = PALETTE["outline"]
    cx = size[0] / 2
    base = size[1] - 4
    sway = {0: -2, 1: 0, 2: 2}.get(frame % 3, 0)

    if kind == "broad":
        for side in (-1, 1):
            canvas.polygon([(cx, base), (cx + side * 14 + sway, base - 40),
                            (cx + side * 6 + sway, base - 60), (cx, base)],
                           fill=PALETTE["sage"], outline=line, width=1.4)
        canvas.line([(cx, base), (cx + sway, base - 66)], line, 1.8)
    else:
        points = [(cx + math.sin(index / 5.0) * 6 + sway * index / 8.0, base - index * 10)
                  for index in range(8)]
        canvas.line(points, line, 5.0)
        canvas.line(points, PALETTE["sage_dark"], 2.6)
    return canvas


def draw_ripple(frame: int, size=(90, 40)) -> Canvas:
    """水面波纹：两帧。"""
    canvas = Canvas(*size)
    for index in range(3):
        inset = 6 + index * 8 + frame * 3
        canvas.arc((inset, 8 + index * 6, size[0] - inset, size[1] - 8),
                   20, 160, "#FFFFFF", 1.6)
    return canvas


# ================================================================= 场景
def draw_farm_scene(size=(520, 320)) -> Canvas:
    """农场小场景：六块地 + 作物 + 栏栅 + 洒水壶，示范各素材怎么拼。"""
    canvas = Canvas(*size)
    line = PALETTE["outline"]
    canvas.rounded((4, 4, size[0] - 4, size[1] - 4), 18,
                   fill="#F2EDE0", outline="#E3DACB", width=2.0)
    # 远山 / 篱笆（克制）
    canvas.line([(24, 54), (size[0] - 24, 54)], "#DCCFBC", 3.0)
    for x in range(30, size[0] - 20, 46):
        canvas.line([(x, 38), (x, 56)], "#DCCFBC", 3.0)

    seed = {"carrot": "carrot", "wheat": "wheat", "berry": "berry"}
    crops = ["carrot", "wheat", None, "berry", None, None]
    stages = [3, 2, 0, 1, 0, 0]
    for index in range(6):
        col, row = index % 3, index // 3
        x = 34 + col * 160
        y = 74 + row * 116
        plot = draw_plot("soil" if crops[index] else "empty", (120, 92))
        canvas.image.alpha_composite(plot.image, (int(x * SS), int(y * SS)))
        if crops[index]:
            crop = draw_crop(crops[index], stages[index])
            canvas.image.alpha_composite(
                crop.image, (int((x + 22) * SS), int((y - 12) * SS)))

    # 洒水壶（角落、低调）
    canvas.rounded((size[0] - 96, size[1] - 76, size[0] - 42, size[1] - 34), 10,
                   fill=PALETTE["muted_blue"], outline=line, width=2.0)
    canvas.line([(size[0] - 96, size[1] - 62), (size[0] - 112, size[1] - 76)], line, 3.0)
    canvas.arc((size[0] - 76, size[1] - 92, size[0] - 56, size[1] - 72), 200, 340, line, 2.4)
    return canvas


def draw_pond_scene(size=(520, 320)) -> Canvas:
    """鱼塘小场景：水面 + 边缘水草 + 两条鱼 + 螃蟹，示范拼装关系。"""
    canvas = Canvas(*size)
    line = PALETTE["outline"]
    canvas.rounded((4, 4, size[0] - 4, size[1] - 4), 18,
                   fill="#E7F2F6", outline="#CFE2EA", width=2.0)
    canvas.rounded((18, 34, size[0] - 18, size[1] - 12), 16, fill="#CFE6EF",
                   outline=line, width=2.0)

    # 水草贴边，中间留给鱼
    for index, x in enumerate((26, 62, size[0] - 74, size[0] - 40)):
        plant = draw_seaweed("broad" if index % 2 == 0 else "ribbon", 0)
        canvas.image.alpha_composite(plant.image, (int(x * SS), int((size[1] - 150) * SS)))

    ripple = draw_ripple(0, (120, 60))
    canvas.image.alpha_composite(ripple.image, (int((size[0] / 2 - 120) * SS), int((size[1] / 2 - 60) * SS)))
    for fish_id, (fx, fy) in (("koi", (size[0] / 2 - 70, size[1] / 2 - 24)),
                              ("carp", (size[0] / 2 + 10, size[1] / 2 + 6))):
        fish = draw_fish(fish_id, 0, (86, 52))
        canvas.image.alpha_composite(fish.image, (int(fx * SS), int(fy * SS)))
    crab = draw_crab(0, (64, 50))
    canvas.image.alpha_composite(crab.image, (int((size[0] - 160) * SS), int((size[1] - 92) * SS)))
    return canvas


# ================================================================= 导出
def export_companions():
    """猫 / 狗：每个物种 + 外观 × 七个状态。"""
    states = {
        "idle": 2,
        "blink": 1,
        "happy": 2,
        "eat": 2,
        "play": 2,
        "sleep": 1,
        "wake": 2,
    }
    manifests = {}
    for species, looks in (("cat", ("cream", "peach")), ("dog", ("oatmeal", "caramel"))):
        for look in looks:
            frames = {}
            drawer = draw_cat if species == "cat" else draw_dog
            for state, count in states.items():
                files = []
                for frame in range(count):
                    name = f"{state}_{frame:02d}.png"
                    path = ART / "companions" / species / look / name
                    drawer(look, state, frame).save(path)
                    files.append(name)
                frames[state] = {
                    "frames": files,
                    "fps": 6 if state in ("idle", "play", "eat") else 4,
                    "loop": state in ("idle", "play", "eat"),
                }
            manifests[f"{species}/{look}"] = {
                "species": species,
                "look": look,
                "canvas": [160, 150],
                "anchor": [80, 146],
                "bubble": [8, 4, 152, 44],
                "interaction": [26, 14, 134, 146],
                "frames": frames,
                "fallback": "idle",
                "status": "provisional",
            }
    (ART / "companions" / "manifests.json").write_text(
        json.dumps(manifests, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifests


def export_farm():
    for crop_id in CROP_ART:
        for stage in range(4):
            draw_crop(crop_id, stage).save(
                ART / "farm" / "crops" / crop_id / f"stage_{stage}.png")
    for variant in ("empty", "soil", "watered"):
        draw_plot(variant).save(ART / "farm" / "plots" / f"{variant}.png")
    draw_farm_scene().save(ART / "farm" / "scene" / "farm_scene.png")
    manifest = {
        "crops": {crop_id: {"stages": [f"stage_{i}.png" for i in range(4)], "mature": "stage_3.png"}
                  for crop_id in CROP_ART},
        "plots": ["empty.png", "soil.png", "watered.png"],
        "status": "provisional",
    }
    (ART / "farm" / "farm.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def export_pond():
    for fish_id in FISH_ART:
        for frame in range(3):
            draw_fish(fish_id, frame).save(ART / "pond" / "fish" / fish_id / f"swim_{frame:02d}.png")
    for frame in range(3):
        draw_crab(frame).save(ART / "pond" / "crab" / f"walk_{frame:02d}.png")
    for kind in ("broad", "ribbon"):
        for frame in range(3):
            draw_seaweed(kind, frame).save(ART / "pond" / "plants" / f"{kind}_{frame:02d}.png")
    for frame in range(2):
        draw_ripple(frame).save(ART / "pond" / "ripples" / f"ripple_{frame:02d}.png")
    draw_pond_scene().save(ART / "pond" / "scene" / "pond_scene.png")
    manifest = {
        "fish": {fish_id: {"frames": [f"swim_{i:02d}.png" for i in range(3)], "fps": 3, "loop": True}
                 for fish_id in FISH_ART},
        "crab": {"frames": [f"walk_{i:02d}.png" for i in range(3)], "fps": 3},
        "plants": {"broad": [f"broad_{i:02d}.png" for i in range(3)],
                   "ribbon": [f"ribbon_{i:02d}.png" for i in range(3)]},
        "ripples": [f"ripple_{i:02d}.png" for i in range(2)],
        "status": "provisional",
    }
    (ART / "pond" / "pond.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="", choices=("", "companions", "farm", "pond"))
    args = parser.parse_args()

    wanted = {args.only} if args.only else {"companions", "farm", "pond"}
    if "companions" in wanted:
        print("companions:", len(export_companions()), "manifests")
    if "farm" in wanted:
        print("farm:", len(export_farm()["crops"]), "crops")
    if "pond" in wanted:
        manifest = export_pond()
        print("pond:", len(manifest["fish"]), "fish")
    print("done →", ART)
    return 0


if __name__ == "__main__":
    sys.exit(main())
