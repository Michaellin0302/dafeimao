"""大肥猫 V2 美术生成器 v2 · Soft Illustration（按 GPT brief §4-§10 重写）。

与 v1 的区别（v1 的问题，brief 已指出）：
    v1：所有东西统一粗棕描边 → 像贴纸；猫狗永远笑；全图偏黄；8 条鱼只换颜色。
    v2：细彩色轮廓 + 只在眼睛/剪影转折处加重；默认平静睁眼；水明显偏冷；
        每种作物靠叶片剪影区分；每种鱼靠体型/鳍/尾区分。

明确声明：
    这些是**程序绘制的临时素材**，不是 AI 生成、也不是画师成品。
    服务器上没有图像生成能力，真正的美术生产仍然是 blocked（见 docs/art/AUDIT.md）。

用法：python -X utf8 tools/artgen2.py [--only crops]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "assets" / "art"

# ----------------------------------------------------------------- 调色板 v4
# 直接取自概念图 art_source/concept_board.png 的 k-means 主色（占比已标注）。
# 关键发现：概念图饱和度并不高（0.1–0.5），「发灰」不是亮度问题，
# 而是色相方向错了——绿要偏黄绿、土要偏红棕、水要偏青绿、底要是暖米白。
C = {
    # 暖底（概念图背景 #F7E6CF，占 20.9%）
    "paper": "#F7E6CF",

    # 动物
    "cream": "#F7E6CF",
    "cream_hi": "#FFF6E8",
    "oatmeal": "#E6B485",      # 7.7%
    "oatmeal_sh": "#D18F62",   # 4.6%
    "apricot": "#E6B485",
    "ink": "#785A3F",          # 3.6% 暖棕，比纯黑软

    # 植物：偏黄绿，不是冷绿
    "sage": "#BDBB74",         # 4.2% 亮叶
    "leaf": "#858551",         # 3.1% 暗叶
    "leaf_hi": "#D6D487",
    "leaf_mid": "#A1A363",     # 5.3% 主叶色

    # 土 / 木 / 陶器：偏红棕
    "soil": "#AB7253",         # 8.3% 主土色
    "soil_dk": "#8E5C42",
    "wood": "#C08A62",
    "terracotta": "#D18F62",   # 4.6%
    "terracotta_dk": "#AB7253",

    # 水：青绿，不是灰蓝
    "pond": "#8BB5B2",         # 6.6%
    "deep_water": "#7BA8AA",   # 兼容旧引用
    "pond_deep": "#7BA8AA",    # 4.9%
    "pond_shallow": "#A8C0B8", # 2.8%
    "stone": "#CDC1AA",        # 4.2% 岸石
    "stone_dk": "#AFA792",     # 2.8%

    "white": "#FFFFFF",

    # 鱼：在青绿水里要能浮出来，用暖金 + 银白 + 淡蓝
    "f_gold": "#F1D1AE",       # 10.6% 奶油金
    "f_silver": "#DFD6C7",     # 7.2% 银白
    "f_slate": "#749491",      # 3.2% 深蓝灰
    "f_teal": "#A8C0B8",
    "f_peach": "#E6B485",
    "f_olive": "#A1A363",
    "f_gray": "#CDC1AA",
    "f_cream": "#F1D1AE",

    # 果实 / 花（概念图里的胡萝卜/番茄/草莓的红橙）
    "carrot": "#E08A4E",
    "tomato": "#CF5B3C",
    "berry": "#D2543F",
    "wheat": "#D9B96A",
    "sunflower": "#E8BE4A",
    "succulent": "#9DBE86",
    "cactus": "#8FB07A",
    "pothos": "#6E8C5E",
    "flower_white": "#FFFDF6",
}

SS = 4  # 超采样


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.image = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)

    def _s(self, v):
        if isinstance(v, (tuple, list)):
            return tuple(int(round(x * SS)) for x in v)
        return int(round(v * SS))

    def ellipse(self, box, fill=None, outline=None, width=1.0):
        self.draw.ellipse(self._s(box), fill=fill, outline=outline,
                          width=max(1, self._s(width)))

    def rounded(self, box, r, fill=None, outline=None, width=1.0):
        self.draw.rounded_rectangle(self._s(box), radius=self._s(r), fill=fill,
                                    outline=outline, width=max(1, self._s(width)))

    def poly(self, pts, fill=None, outline=None, width=1.0):
        p = [self._s(xy) for xy in pts]
        self.draw.polygon(p, fill=fill)
        if outline:
            self.draw.line(p + [p[0]], fill=outline, width=max(1, self._s(width)), joint="curve")

    def line(self, pts, fill, width=1.0):
        self.draw.line([self._s(xy) for xy in pts], fill=fill, width=max(1, self._s(width)),
                       joint="curve")

    def arc(self, box, a, b, fill, width=1.0):
        self.draw.arc(self._s(box), a, b, fill=fill, width=max(1, self._s(width)))

    def soft_shadow(self, box, alpha=30, spread=3):
        """克制的接触阴影：只在接地处，浅、软。"""
        layer = Image.new("RGBA", self.image.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.ellipse(self._s(box), fill=(90, 76, 60, alpha))
        layer = layer.filter(ImageFilter.GaussianBlur(self._s(spread) // 2))
        self.image.alpha_composite(layer)

    def inner_shade(self, box, amount=18):
        """在形体右下加一层极淡的形体阴影（brief：2-3 个层次）。"""
        layer = Image.new("RGBA", self.image.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        x1, y1, x2, y2 = self._s(box)
        off = int((x2 - x1) * 0.10)
        d.ellipse((x1 + off, y1 + off // 2, x2, y2 + off // 2), fill=(120, 95, 70, amount))
        mask = Image.new("L", self.image.size, 0)
        ImageDraw.Draw(mask).ellipse((x1, y1, x2, y2), fill=255)
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
        self.image.alpha_composite(layer)

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        pre = self.image.convert("RGBa")
        out = pre.resize((self.w, self.h), Image.LANCZOS).convert("RGBA")
        # 收紧透明边距：让内容真正占满画布，缩到界面尺寸才够大
        bbox = out.getbbox()
        if bbox and (bbox[2] - bbox[0]) > 4 and (bbox[3] - bbox[1]) > 4:
            out = out.crop(bbox)
            # 补齐成正方形并居中，保持锚点语义（底部中心对齐）
            side = max(out.width, out.height)
            canvas_out = Image.new("RGBA", (side, side), (0, 0, 0, 0))
            canvas_out.alpha_composite(out, ((side - out.width) // 2, side - out.height))
            out = canvas_out
        out.save(path, "PNG", optimize=True)
        return path


# ================================================================= 猫
def cat(look: str, state: str, frame: int, size=(160, 150)) -> Canvas:
    """奶油猫：自然静坐、平静睁眼、细轮廓、桃色内耳。"""
    c = Canvas(*size)
    body = C["cream"]
    line = C["ink"]
    cx, floor = size[0] / 2, size[1] - 7

    bob = 0.0
    if state == "idle" and frame == 1:
        bob = -0.7
    if state == "play":
        bob = -2.5 if frame % 2 == 0 else 0.0
    if state == "eat":
        bob = 1.2 if frame % 2 else 0.0
    if state == "sleep":
        bob = 3.0

    top = floor - 76 + bob
    c.soft_shadow((cx - 34, floor - 9, cx + 34, floor + 3), alpha=34)

    # 尾巴：从身后绕到右脚边，自然垂下（先画身体，尾巴压在身体后面）
    tail_lift = -3 if state in ("happy", "play", "wake") and frame % 2 else 0
    c.line([(cx + 30, floor - 4), (cx + 44, floor - 14 + tail_lift),
            (cx + 46, floor - 30 + tail_lift)], body, 6.5)
    c.arc((cx + 37, floor - 40 + tail_lift, cx + 51, floor - 24 + tail_lift),
          280, 120, body, 5.5)

    # 身体（略不对称）
    c.ellipse((cx - 33, top + 36, cx + 31, floor), fill=body)
    c.inner_shade((cx - 33, top + 36, cx + 31, floor), 12)
    # 胸口受光
    c.ellipse((cx - 18, top + 48, cx + 4, floor - 10), fill=C["cream_hi"])

    # 耳朵：窄三角
    ear_dip = 1.0 if state in ("happy", "play") else 0.0
    for side in (-1, 1):
        bx = cx + side * 17
        c.poly([(bx - 7, top + 16), (bx + side * 1, top - 5 + ear_dip), (bx + 7, top + 16)],
               fill=body)
        c.poly([(bx - 3.5, top + 14), (bx + side * 1, top + 1 + ear_dip), (bx + 3.5, top + 14)],
               fill=C["apricot"])

    # 头
    c.ellipse((cx - 30, top - 2, cx + 30, top + 54), fill=body)
    c.inner_shade((cx - 30, top - 2, cx + 30, top + 54), 10)

    # 额头一抹淡斑（柔和不规则，不要画成环形）
    c.ellipse((cx + 4, top - 2, cx + 20, top + 14), fill=C["cream_hi"])
    c.ellipse((cx + 12, top + 6, cx + 24, top + 16), fill=C["apricot"])

    # 眼睛：默认平静睁眼
    eye_y = top + 27
    if state in ("sleep", "blink"):
        for dx in (-12, 12):
            c.arc((cx + dx - 7, eye_y - 3, cx + dx + 7, eye_y + 5), 200, 340, line, 1.6)
    elif state in ("happy", "play"):
        # 短暂反应：弯眼，只在互动时出现
        for dx in (-12, 12):
            c.arc((cx + dx - 7, eye_y - 5, cx + dx + 7, eye_y + 5), 20, 160, line, 1.6)
    else:
        for dx in (-12, 12):
            c.ellipse((cx + dx - 3.6, eye_y - 4, cx + dx + 3.6, eye_y + 5), fill=line)
            c.ellipse((cx + dx - 1.4, eye_y - 2.6, cx + dx + 1.0, eye_y - 0.4), fill=C["white"])

    # 鼻子 + 嘴（小）
    c.poly([(cx - 2.6, eye_y + 10), (cx + 2.6, eye_y + 10), (cx, eye_y + 13.4)], fill=C["apricot"])
    if state in ("happy", "play", "eat", "wake"):
        c.arc((cx - 5.5, eye_y + 12, cx + 5.5, eye_y + 21), 0, 180, line, 1.3)
    else:
        c.arc((cx - 5.5, eye_y + 12, cx, eye_y + 18), 0, 160, line, 1.2)
        c.arc((cx, eye_y + 12, cx + 5.5, eye_y + 18), 20, 180, line, 1.2)

    # 胡须：细、淡
    for side in (-1, 1):
        for dy in (0, 4):
            c.line([(cx + side * 17, eye_y + 13 + dy), (cx + side * 29, eye_y + 10 + dy)],
                   C["oatmeal_sh"], 0.9)

    # 前爪
    for side in (-1, 1):
        c.ellipse((cx + side * 17 - 12, floor - 11, cx + side * 17 + 12, floor + 2), fill=body)

    if state == "sleep":
        c.line([(cx + 34, top + 2), (cx + 44, top + 2), (cx + 34, top + 12), (cx + 44, top + 12)],
               C["oatmeal_sh"], 1.4)
    return c


# ================================================================= 狗
def dog(look: str, state: str, frame: int, size=(160, 150)) -> Canvas:
    """燕麦狗：垂耳（左右略不对称）、圆口鼻、敦实坐姿。"""
    c = Canvas(*size)
    body = C["oatmeal"]
    line = C["ink"]
    cx, floor = size[0] / 2, size[1] - 7

    bob = 0.0
    if state == "idle" and frame == 1:
        bob = -0.7
    if state == "play":
        bob = -2.5 if frame % 2 == 0 else 0.0
    if state == "eat":
        bob = 1.6 if frame % 2 else 0.0
    top = floor - 78 + bob

    c.soft_shadow((cx - 34, floor - 9, cx + 34, floor + 3), alpha=34)

    # 尾巴：短、粗、上翘（贴着身体后侧）
    wag = {0: -2, 1: 2}.get(frame % 2, 0) if state in ("happy", "play", "wake") else 0
    c.line([(cx + 26, floor - 12), (cx + 38 + wag, floor - 26)], body, 8.0)

    c.ellipse((cx - 33, top + 38, cx + 31, floor), fill=body)
    c.inner_shade((cx - 33, top + 38, cx + 31, floor), 14)
    c.ellipse((cx - 16, top + 50, cx + 6, floor - 10), fill=C["cream_hi"])

    # 头：比猫宽
    c.ellipse((cx - 32, top, cx + 32, top + 56), fill=body)
    c.inner_shade((cx - 32, top, cx + 32, top + 56), 12)

    # 垂耳：左边长一点，右边短一点（不对称）
    lift = 1.5 if state in ("happy", "play", "wake") else 0.0
    c.ellipse((cx - 43, top + 8 - lift, cx - 19, top + 52 - lift), fill=C["oatmeal_sh"])
    c.ellipse((cx + 19, top + 6 - lift, cx + 41, top + 44 - lift), fill=C["oatmeal_sh"])

    # 口鼻
    c.ellipse((cx - 13, top + 28, cx + 13, top + 48), fill=C["cream_hi"])
    c.ellipse((cx - 4.5, top + 30, cx + 4.5, top + 37), fill=C["ink"])

    eye_y = top + 22
    if state in ("sleep", "blink"):
        for dx in (-13, 13):
            c.arc((cx + dx - 7, eye_y - 3, cx + dx + 7, eye_y + 5), 200, 340, line, 1.6)
    elif state in ("happy", "play"):
        for dx in (-13, 13):
            c.arc((cx + dx - 7, eye_y - 5, cx + dx + 7, eye_y + 5), 20, 160, line, 1.6)
    else:
        for dx in (-13, 13):
            c.ellipse((cx + dx - 3.6, eye_y - 4, cx + dx + 3.6, eye_y + 5), fill=line)
            c.ellipse((cx + dx - 1.4, eye_y - 2.6, cx + dx + 1.0, eye_y - 0.4), fill=C["white"])

    if state in ("happy", "play", "eat", "wake"):
        c.arc((cx - 6.5, top + 36, cx + 6.5, top + 47), 0, 180, line, 1.3)
    else:
        c.line([(cx, top + 37), (cx, top + 40)], line, 1.2)
        c.arc((cx - 6.5, top + 36, cx, top + 43), 0, 160, line, 1.2)
        c.arc((cx, top + 36, cx + 6.5, top + 43), 20, 180, line, 1.2)

    for side in (-1, 1):
        c.ellipse((cx + side * 17 - 12, floor - 11, cx + side * 17 + 12, floor + 2), fill=body)

    if state == "sleep":
        c.line([(cx + 34, top + 4), (cx + 44, top + 4), (cx + 34, top + 14), (cx + 44, top + 14)],
               C["oatmeal_sh"], 1.4)
    return c


# ================================================================= 作物
# 每种作物用不同「生长形态 + 叶片剪影 + 果实色」区分（brief §9）
CROP_DESIGN = {
    # 胡萝卜：细羽状叶，成熟露出橙色根肩
    "carrot": {"form": "feathery", "leaf": C["sage"], "leaf2": C["leaf"], "fruit": C["carrot"]},
    # 小麦：直立细秆，金色麦穗
    "wheat": {"form": "upright", "leaf": C["leaf_hi"], "leaf2": C["sage"], "fruit": C["wheat"]},
    # 草莓：低矮丛生，鲜红果坠地
    "berry": {"form": "clump", "leaf": C["leaf"], "leaf2": C["sage"], "fruit": C["berry"]},
    # 南瓜：宽大匍匐叶，橙色果
    "pumpkin": {"form": "broad", "leaf": C["sage"], "leaf2": C["leaf"], "fruit": C["terracotta"]},
    # 向日葵：高秆，大黄花盘
    "sunflower": {"form": "tall", "leaf": C["sage"], "leaf2": C["leaf"], "fruit": C["sunflower"]},
    # 多肉：低矮莲座，薄荷绿
    "succulent": {"form": "rosette", "leaf": C["succulent"], "leaf2": C["leaf"], "fruit": C["apricot"]},
    # 仙人掌：柱状肉质，鲜绿
    "cactus": {"form": "column", "leaf": C["cactus"], "leaf2": C["leaf"], "fruit": C["berry"]},
    # 绿萝：垂坠心形叶
    "pothos": {"form": "trailing", "leaf": C["pothos"], "leaf2": C["sage"], "fruit": C["pothos"]},
}


def crop(crop_id: str, stage: int, size=(88, 88)) -> Canvas:
    """作物：4 个逻辑阶段，根部锚定底部中心。

    约束：植株要填满画布的竖向空间（brief §5「readable at actual display sizes」），
    否则缩到界面尺寸后只剩几根线，看起来像杂草。
    """
    c = Canvas(*size)
    d = CROP_DESIGN[crop_id]
    cx, floor = size[0] / 2, size[1] - 4
    scale = [0.55, 0.72, 0.88, 1.0][max(0, min(3, stage))]
    H = 78 * scale          # 株高：成熟态几乎占满画布
    W = 34 * scale          # 株宽
    line = C["leaf"]

    if d["form"] == "feathery":  # 胡萝卜
        for side in (-1, 1):
            for k in range(3):
                t = (k + 1) / 3
                c.line([(cx, floor - 2), (cx + side * W * t, floor - H * t)], d["leaf"], 1.6)
                if stage >= 2:
                    c.line([(cx + side * W * t * 0.7, floor - H * t * 0.7),
                            (cx + side * (W * t * 0.7 + 6), floor - H * t * 0.7 - 5)],
                           d["leaf2"], 1.2)
        if stage >= 3:  # 成熟露根肩
            c.poly([(cx - 7, floor - H), (cx + 7, floor - H), (cx + 5, floor - H + 9),
                    (cx - 5, floor - H + 9)], fill=d["fruit"])

    elif d["form"] == "upright":  # 小麦
        for dx in (-8, 0, 8):
            x = cx + dx * scale
            c.line([(x, floor), (x + dx * 0.2, floor - H)], d["leaf"], 1.4)
            if stage >= 3:
                for k in range(3):
                    y = floor - H + k * 4
                    c.ellipse((x - 2.4, y - 2.4, x + 2.4, y + 2.4), fill=d["fruit"])

    elif d["form"] == "clump":  # 草莓
        leaves = 3 + stage
        for k in range(leaves):
            a = math.pi * (k / (leaves - 1))
            x = cx + math.cos(a) * W * 0.9
            y = floor - 4 - math.sin(a) * H * 0.55
            c.ellipse((x - 7 * scale, y - 6 * scale, x + 7 * scale, y + 6 * scale), fill=d["leaf"])
        if stage >= 3:
            for dx in (-6, 5):
                c.ellipse((cx + dx - 4, floor - 5, cx + dx + 4, floor + 3), fill=d["fruit"])

    elif d["form"] == "broad":  # 南瓜
        for side in (-1, 1):
            c.ellipse((cx + side * W * 0.45 - 11 * scale, floor - H * 0.7 - 8 * scale,
                       cx + side * W * 0.45 + 11 * scale, floor - H * 0.7 + 8 * scale),
                      fill=d["leaf"])
        if stage >= 3:
            c.ellipse((cx - 13, floor - 16, cx + 13, floor), fill=d["fruit"])

    elif d["form"] == "tall":  # 向日葵
        c.line([(cx, floor), (cx, floor - H)], d["leaf"], 2.0)
        for side in (-1, 1):
            c.ellipse((cx + side * 8 - 7 * scale, floor - H * 0.6 - 5 * scale,
                       cx + side * 8 + 7 * scale, floor - H * 0.6 + 5 * scale), fill=d["leaf"])
        if stage >= 3:
            for k in range(8):
                a = 2 * math.pi * k / 8
                c.ellipse((cx + math.cos(a) * 8 - 4, floor - H + math.sin(a) * 8 - 4,
                           cx + math.cos(a) * 8 + 4, floor - H + math.sin(a) * 8 + 4),
                          fill=d["fruit"])
            c.ellipse((cx - 4, floor - H - 4, cx + 4, floor - H + 4), fill="#7A5A2E")

    elif d["form"] == "rosette":  # 多肉
        for k in range(6):
            a = 2 * math.pi * k / 6
            x = cx + math.cos(a) * 9 * scale
            y = floor - 8 - math.sin(a) * 9 * scale
            c.ellipse((x - 6.5 * scale, y - 6.5 * scale, x + 6.5 * scale, y + 6.5 * scale),
                      fill=d["leaf"])
        if stage >= 3:
            c.ellipse((cx - 4, floor - 14, cx + 4, floor - 6), fill=d["fruit"])

    elif d["form"] == "column":  # 仙人掌
        w = max(3.0, 6 * scale)
        c.rounded((cx - w, floor - H, cx + w, floor), w, fill=d["leaf"])
        if stage >= 2:
            c.rounded((cx - w - 8 * scale, floor - H * 0.7, cx - w, floor - H * 0.7 + 6 * scale),
                      3, fill=d["leaf"])
        if stage >= 3:
            c.ellipse((cx - 3, floor - H - 5, cx + 3, floor - H + 1), fill=d["fruit"])

    else:  # trailing 绿萝
        for k in range(4 + stage):
            t = k / (4 + stage)
            x = cx + math.sin(t * 3) * W * 0.7
            y = floor - H * (0.25 + t * 0.75)
            c.ellipse((x - 6 * scale, y - 5 * scale, x + 6 * scale, y + 5 * scale),
                      fill=d["leaf"] if k % 2 else d["leaf2"])
    return c


# ================================================================= 鱼
# brief §8：靠**体型比例 + 鳍位 + 尾形**区分；颜色只是辅助，不能只换色
# head 是相对身体的头部占比（0.5 正常，<0.4 尖头，>0.6 大圆头）
FISH_DESIGN = {
    # 鲫鱼：细长小鱼、叉尾、尖头、体高小
    "crucian": dict(body=(46, 18), head=0.42, tail="fork", dorsal="low",
                    color=C["f_silver"], fin=C["deep_water"], eye=(2.0, -1.5)),
    # 鲤鱼：圆胖高背、短脸、扇形尾
    "carp": dict(body=(38, 30), head=0.62, tail="fan", dorsal="round",
                 color=C["f_gold"], fin=C["terracotta"], eye=(2.8, -3.0)),
    # 草鱼：长条、方正尾、长背鳍、淡斑
    "grass": dict(body=(54, 20), head=0.40, tail="square", dorsal="long",
                  color=C["f_teal"], fin=C["leaf"], eye=(2.0, -1.5), spots=True),
    # 鲈鱼：蓝灰、细长、刺状背鳍、尖头
    "bass": dict(body=(50, 17), head=0.38, tail="fork", dorsal="spiny",
                 color=C["f_slate"], fin=C["f_silver"], eye=(2.0, -1.5)),
    # 锦鲤：流线、长飘尾、淡底配暖斑
    "koi": dict(body=(40, 22), head=0.48, tail="flowing", dorsal="low",
                color=C["f_cream"], fin=C["terracotta"], eye=(2.2, -2.0), patches=True),
    # 月光鱼：高背鳍、圆尾、小圆身
    "moon": dict(body=(32, 26), head=0.60, tail="round", dorsal="tall",
                 color=C["f_peach"], fin=C["apricot"], eye=(2.6, -2.5)),
    # 金龙鱼：极长、低矮、长尾、几乎无背鳍
    "arowana": dict(body=(60, 15), head=0.32, tail="long", dorsal="none",
                    color=C["f_olive"], fin=C["leaf"], eye=(1.8, -1.2)),
    # 神仙鱼：高身体、纱尾、上下长鳍
    "angel": dict(body=(36, 34), head=0.52, tail="veil", dorsal="tall",
                  color=C["f_gray"], fin=C["deep_water"], eye=(2.2, -2.2), veils=True),
}


def fish(fish_id: str, frame: int, size=(84, 52)) -> Canvas:
    """鱼：侧视朝左；游泳靠尾鳍轻摆，身体体积稳定。"""
    c = Canvas(*size)
    d = FISH_DESIGN[fish_id]
    bw, bh = d["body"]
    cx, cy = size[0] * 0.56, size[1] / 2
    line = C["deep_water"]
    head = d["head"]
    tail_x = cx + bw / 2 - 3
    nose_x = cx - bw / 2

    swing = 2.2 if frame % 2 == 0 else -2.2
    rise = 1.2 if frame == 1 else 0.0  # 中帧轻微上浮

    # ---- 尾鳍：形制是主要区分点之一 ----
    t = d["tail"]
    if t == "fork":
        c.poly([(tail_x, cy), (tail_x + 11, cy - 10 + swing), (tail_x + 6, cy),
                (tail_x + 11, cy + 10 + swing)], fill=d["fin"])
    elif t == "fan":
        c.poly([(tail_x, cy), (tail_x + 13, cy - 12 + swing), (tail_x + 13, cy + 12 + swing)],
               fill=d["fin"])
    elif t == "square":
        c.poly([(tail_x, cy - 7), (tail_x + 11, cy - 8 + swing),
                (tail_x + 11, cy + 8 + swing), (tail_x, cy + 7)], fill=d["fin"])
    elif t == "flowing":
        c.line([(tail_x, cy - 3), (tail_x + 16, cy - 13 + swing)], d["fin"], 2.4)
        c.line([(tail_x, cy + 1), (tail_x + 18, cy - 3 + swing)], d["fin"], 2.0)
        c.line([(tail_x, cy + 4), (tail_x + 15, cy + 9 + swing)], d["fin"], 1.8)
    elif t == "long":
        c.poly([(tail_x, cy - 2), (tail_x + 15, cy - 5 + swing),
                (tail_x + 15, cy + 4 + swing), (tail_x, cy + 2)], fill=d["fin"])
    else:  # veil
        c.poly([(tail_x, cy - 7), (tail_x + 16, cy - 15 + swing), (tail_x + 10, cy + 1 + swing),
                (tail_x + 16, cy + 14 + swing), (tail_x, cy + 7)], fill=d["fin"])

    # ---- 身体 ----
    c.ellipse((nose_x, cy - bh / 2 + rise, cx + bw / 2, cy + bh / 2 + rise), fill=d["color"])
    c.inner_shade((nose_x, cy - bh / 2 + rise, cx + bw / 2, cy + bh / 2 + rise), 14)

    # ---- 背鳍 / 腹鳍：位置和高度也是区分点 ----
    df = d["dorsal"]
    top_y = cy - bh / 2 + rise
    if df == "tall":
        c.poly([(cx - 5, top_y + 2), (cx + 3, top_y - 13), (cx + 11, top_y + 2)], fill=d["fin"])
    elif df == "long":
        c.line([(nose_x + bw * 0.35, top_y + 1), (cx + bw * 0.30, top_y)], d["fin"], 2.6)
    elif df == "spiny":
        for k in range(4):
            x = cx - 6 + k * 4
            c.line([(x, top_y + 1), (x + 0.8, top_y - 7)], d["fin"], 1.5)
    elif df == "round":
        c.arc((cx - 11, top_y - 9, cx + 11, top_y + 6), 200, 340, d["fin"], 2.2)
    elif df == "none":
        c.line([(cx - 10, top_y + 1), (cx + 8, top_y)], d["fin"], 1.6)
    else:
        c.line([(cx - 8, top_y + 1), (cx + 6, top_y)], d["fin"], 2.0)

    # 腹鳍（神仙鱼上下对称长鳍）
    if d.get("veils"):
        c.poly([(cx - 2, cy + bh / 2), (cx + 4, cy + bh / 2 + 14), (cx + 9, cy + bh / 2)],
               fill=d["fin"])

    # ---- 胸鳍 ----
    c.poly([(cx - 3, cy + 2 + rise), (cx + 5, cy + bh / 2 + 3), (cx + 8, cy + 1 + rise)],
           fill=d["fin"])

    # ---- 鳃线 ----
    c.arc((nose_x + bw * head - 1, cy - bh / 3 + rise, nose_x + bw * head + 8,
           cy + bh / 3 + rise), 300, 60, line, 1.0)

    # ---- 眼：按体型缩放 ----
    er = d["eye"][0]
    ex = nose_x + bw * head * 0.55
    ey = cy + d["eye"][1] + rise
    c.ellipse((ex - er, ey - er, ex + er, ey + er * 0.9), fill=C["ink"])
    c.ellipse((ex - er * 0.4, ey - er * 0.55, ex + er * 0.2, ey - er * 0.05), fill=C["white"])

    # ---- 斑纹：只给指定鱼种，克制 ----
    if d.get("patches"):
        c.ellipse((cx - 5, cy - bh / 3 + rise, cx + 7, cy + 1 + rise), fill=C["terracotta"])
    if d.get("spots"):
        for dx in (-6, 3, 12):
            c.ellipse((cx + dx, cy - 2 + rise, cx + dx + 3.5, cy + 1 + rise), fill=C["leaf_hi"])
    return c


# ================================================================= 螃蟹
def crab(frame: int, size=(56, 42)) -> Canvas:
    """陶土色小蟹：清楚的大钳、成对腿、友好。全部收在画布内。"""
    c = Canvas(*size)
    cx, cy = size[0] / 2, size[1] / 2 + 3
    line = C["terracotta_dk"]
    step = {0: 0, 1: 1.4, 2: -1.4}.get(frame % 3, 0)
    c.soft_shadow((cx - 15, cy + 10, cx + 15, cy + 17), alpha=24)

    # 腿（先画，被身体压住根部）
    for side in (-1, 1):
        for k in range(3):
            y = cy + 2 + k * 3.6
            c.line([(cx + side * 8, y), (cx + side * (13 + k * 1.4), y + 3 + step * side * 0.5)],
                   line, 1.6)

    # 大钳：位置收在画布内
    for side in (-1, 1):
        claw_x = cx + side * 16
        lift = -1.5 if frame % 2 else 0
        c.ellipse((claw_x - 5, cy - 10 + lift, claw_x + 5, cy - 1 + lift), fill=C["terracotta"])
        c.poly([(claw_x + side * 1.5, cy - 8.5 + lift), (claw_x + side * 7, cy - 12 + lift),
                (claw_x + side * 6.5, cy - 5 + lift)], fill=C["terracotta_dk"])

    # 壳
    c.ellipse((cx - 11, cy - 7, cx + 11, cy + 6), fill=C["terracotta"])
    c.inner_shade((cx - 11, cy - 7, cx + 11, cy + 6), 16)
    c.ellipse((cx - 5, cy - 4, cx + 1, cy - 1), fill=C["terracotta_dk"])
    for dx in (-5, 5):
        c.ellipse((cx + dx - 1.5, cy - 6, cx + dx + 1.5, cy - 3.4), fill=C["ink"])
    return c


# ================================================================= 水草
def plant(kind: str, frame: int, size=(44, 100)) -> Canvas:
    """水草：根部固定，轻摆。宽叶 / 短板丛 / 高带状。"""
    c = Canvas(*size)
    cx, base = size[0] / 2, size[1] - 4
    sway = {0: -1.8, 1: 0, 2: 1.8}.get(frame % 3, 0)

    if kind == "ribbon":
        pts = [(cx + math.sin(i / 4.0) * 5 + sway * i / 9.0, base - i * 11) for i in range(8)]
        c.line(pts, C["leaf"], 4.6)
        c.line(pts, C["leaf_hi"], 1.8)
    elif kind == "cluster":
        for k in range(5):
            a = math.radians(200 + k * 35)
            x = cx + math.cos(a) * 10
            y = base - 8 + math.sin(a) * 6
            c.ellipse((x - 7, y - 6, x + 7, y + 6), fill=C["sage"] if k % 2 else C["leaf"])
    else:  # tall
        for side in (-1, 1):
            c.poly([(cx, base), (cx + side * 13 + sway, base - 44),
                    (cx + side * 5 + sway, base - 66), (cx, base)],
                   fill=C["sage"])
        c.line([(cx, base), (cx + sway, base - 74)], C["leaf"], 1.8)
    return c


# ================================================================= 导出
def export():
    manifests = {"schema": 1, "pack": "preview3-soft-v2", "status": "provisional"}

    # --- 陪伴 ---
    states = {"idle": 2, "blink": 1, "happy": 2, "eat": 2, "play": 2, "sleep": 1, "wake": 2}
    companions = {}
    for species, looks in (("cat", ("cream", "peach")), ("dog", ("oatmeal", "caramel"))):
        for look in looks:
            frames = {}
            drawer = cat if species == "cat" else dog
            for state, count in states.items():
                files = []
                for k in range(count):
                    name = f"{state}_{k:02d}.png"
                    drawer(look, state, k).save(ART / "pets" / species / name)
                    files.append(name)
                frames[state] = {"frames": [f"pets/{species}/{n}" for n in files],
                                 "fps": 3 if state in ("idle", "sleep") else 6,
                                 "loop": state in ("idle", "play", "eat")}
            companions[f"{species}/{look}"] = {
                "canvas": [160, 150], "anchor": [80, 143],
                "bubble": [8, 4, 152, 44], "interaction": [26, 14, 134, 146],
                "frames": frames, "fallback": "idle",
            }
    manifests["companions"] = companions

    # --- 作物 ---
    crops = {}
    for crop_id in CROP_DESIGN:
        stages = []
        for stage in range(4):
            rel = f"farm/crops/{crop_id}/stage_{stage}.png"
            crop(crop_id, stage).save(ART / rel)
            stages.append(rel)
        icon_rel = f"farm/crops/{crop_id}/icon.png"
        crop(crop_id, 3).save(ART / icon_rel)
        crops[crop_id] = {"stages": stages, "icon": icon_rel, "anchor": "bottom-center",
                          "logical": [72, 72]}
    manifests["crops"] = crops

    # --- 鱼 ---
    fish_out = {}
    for fish_id in FISH_DESIGN:
        frames = []
        for k in range(3):
            rel = f"pond/fish/{fish_id}/swim_{k:02d}.png"
            fish(fish_id, k).save(ART / rel)
            frames.append(rel)
        thumb = f"pond/fish/{fish_id}/thumb.png"
        fish(fish_id, 0).save(ART / thumb)
        fish_out[fish_id] = {"frames": frames, "thumb": thumb, "fps": 3, "loop": True,
                             "logical": [72, 44], "mirror": True}
    manifests["fish"] = fish_out

    # --- 螃蟹 ---
    crab_frames = []
    for k in range(3):
        rel = f"pond/crab/walk_{k:02d}.png"
        crab(k).save(ART / rel)
        crab_frames.append(rel)
    manifests["crab"] = {"frames": crab_frames, "fps": 3, "logical": [52, 40]}

    # --- 水草 ---
    plants = {}
    for kind in ("ribbon", "cluster", "tall"):
        rels = []
        for k in range(3):
            rel = f"pond/plants/{kind}_{k:02d}.png"
            plant(kind, k).save(ART / rel)
            rels.append(rel)
        plants[kind] = rels
    manifests["plants"] = plants

    out = ART / "manifests" / "art.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifests, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifests


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="")
    args = parser.parse_args()
    data = export()
    counts = {
        "companions": len(data["companions"]),
        "crops": len(data["crops"]),
        "fish": len(data["fish"]),
        "crab frames": len(data["crab"]["frames"]),
        "plant kinds": len(data["plants"]),
    }
    print("generated:", counts)
    print("manifest:", ART / "manifests" / "art.json")
    print("NOTE: provisional procedural art, NOT AI-generated illustrations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
