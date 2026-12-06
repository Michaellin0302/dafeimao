"""美术审批板：把生成的素材按「放大检查尺寸 + 实际桌面尺寸」排成一张图。

对应 §1 / §10 的要求：
- 一张连贯的审批板（猫、狗、胡萝卜生长、一条鱼、螃蟹、两种水草、农场与鱼塘小场景）
- 每个素材同时给出放大检查尺寸与实际引用尺寸
- 猫和狗额外放在深色背景上检查透明边缘

用法：python -X utf8 tools/art_board.py
输出：docs/art/approval_board.png 和 docs/art/approval_board_dark.png
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "assets"
OUT = ROOT / "docs" / "art"

INK = (72, 54, 40)
MUTED = (140, 120, 100)
BG_LIGHT = (251, 248, 243)
BG_DARK = (32, 30, 28)
CARD = (255, 255, 255)


def font(size: int, bold: bool = False):
    candidates = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\segoeui.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def load(relative: str) -> Image.Image:
    return Image.open(ART / relative).convert("RGBA")


def checker(size, cell=8):
    image = Image.new("RGBA", size, (255, 255, 255, 255))
    draw = ImageDraw.Draw(image)
    for y in range(0, size[1], cell):
        for x in range(0, size[0], cell):
            if (x // cell + y // cell) % 2:
                draw.rectangle((x, y, x + cell - 1, y + cell - 1), fill=(238, 238, 238, 255))
    return image


def paste_scaled(board: Image.Image, art: Image.Image, box, scale: float, label: str = "",
                 label_size=11):
    """把素材按 scale 缩放贴进 box（左上角），带透明棋盘底。"""
    x, y = box
    width = max(1, int(art.width * scale))
    height = max(1, int(art.height * scale))
    scaled = art.resize((width, height), Image.LANCZOS)
    backdrop = checker((width, height))
    backdrop.alpha_composite(scaled)
    board.alpha_composite(backdrop, (x, y))
    if label:
        draw = ImageDraw.Draw(board)
        draw.text((x, y + height + 2), label, font=font(label_size), fill=MUTED)
    return width, height


def section(draw, board, title, y, note=""):
    draw.text((40, y), title, font=font(20, bold=True), fill=INK)
    if note:
        draw.text((40, y + 26), note, font=font(12), fill=MUTED)
    draw.line((40, y + 46, board.width - 40, y + 46), fill=(226, 216, 203), width=1)
    return y + 60


def build(dark: bool) -> Path:
    width = 1320
    board = Image.new("RGBA", (width, 3600), BG_DARK + (255,) if dark else BG_LIGHT + (255,))
    draw = ImageDraw.Draw(board)

    title_ink = (240, 232, 222) if dark else INK
    sub_ink = (190, 178, 165) if dark else MUTED
    rule = (70, 64, 58) if dark else (226, 216, 203)

    def text(xy, value, size=12, bold=False, ink=None):
        draw.text(xy, value, font=font(size, bold), fill=ink or (title_ink if size >= 18 else sub_ink))

    text((40, 34), "大肥猫 V2 · Soft Illustration 审批板（草稿）", size=26, bold=True)
    text((40, 72), "生成方式：本地 Python 绘制（非 AI 图像生成）· 素材状态：provisional · 待批准后扩充完整动画集",
         size=13)

    y = 110
    text((40, y), "1  陪伴的猫与狗（放大检查尺寸 ×2 · 实际尺寸 ×1）", size=18, bold=True, ink=title_ink)
    y += 34
    draw.line((40, y, width - 40, y), fill=rule, width=1)
    y += 22

    for species, look, label in (("cat", "cream", "猫咪 · 奶油"), ("dog", "oatmeal", "狗狗 · 燕麦")):
        idle = load(f"companions/{species}/{look}/idle_00.png")
        paste_scaled(board, idle, (40, y), 2.0, f"{label} · 放大 ×2")
        paste_scaled(board, idle, (400, y + 150), 1.0, f"{label} · 实际（桌面标准尺寸）")
        # 状态一览（小图）
        states = ["idle_00", "blink_00", "happy_00", "eat_00", "play_00", "sleep_00", "wake_00"]
        for index, state in enumerate(states):
            art = load(f"companions/{species}/{look}/{state}.png")
            paste_scaled(board, art, (560 + index * 106, y + 40), 0.62, state.replace("_00", ""), 10)
        text((560, y + 4), f"{label}：idle / blink / happy / eat / play / sleep / wake", size=11)
        y += 330

    # 深色背景检查
    text((40, y), "深色背景与透明边缘检查", size=15, bold=True, ink=title_ink)
    y += 26
    for index, (species, look, label) in enumerate((("cat", "cream", "猫"), ("dog", "oatmeal", "狗"))):
        art = load(f"companions/{species}/{look}/idle_00.png")
        box_x = 40 + index * 300
        draw.rectangle((box_x, y, box_x + 270, y + 290),
                       fill=(38, 36, 34) if not dark else (58, 56, 52))
        paste_scaled(board, art, (box_x + 35, y + 40), 1.3, "", 10)
        text((box_x + 90, y + 255), f"{label} · 深色背景", size=11)
    y += 320

    # 作物生长
    text((40, y), "2  胡萝卜的生长阶段（实际尺寸 + 放大）", size=18, bold=True, ink=title_ink)
    y += 34
    draw.line((40, y, width - 40, y), fill=rule, width=1)
    y += 22
    for stage in range(4):
        art = load(f"farm/crops/carrot/stage_{stage}.png")
        paste_scaled(board, art, (40 + stage * 150, y), 1.0,
                     "成熟 ready" if stage == 3 else f"stage_{stage}", 11)
        paste_scaled(board, art, (40 + stage * 150, y + 74), 2.0)
    # 其余七种作物成熟态
    others = ["wheat", "berry", "pumpkin", "sunflower", "succulent", "cactus", "pothos"]
    for index, crop in enumerate(others):
        art = load(f"farm/crops/{crop}/stage_3.png")
        paste_scaled(board, art, (640 + (index % 4) * 160, y + (index // 4) * 150), 1.4, crop, 10)
    text((640, y - 20), "其余 7 种作物 · 成熟态（×1.4）", size=12)
    y += 330

    # 鱼 & 螃蟹 & 水草
    text((40, y), "3  池塘：一条代表性鱼 · 螃蟹 · 两种水草", size=18, bold=True, ink=title_ink)
    y += 34
    draw.line((40, y, width - 40, y), fill=rule, width=1)
    y += 22
    fish = load("pond/fish/koi/swim_00.png")
    paste_scaled(board, fish, (40, y), 2.2, "锦鲤 koi · 放大", 11)
    paste_scaled(board, fish, (40, y + 120), 1.0, "锦鲤 · 实际（鱼缸/池塘）", 11)
    crab = load("pond/crab/walk_00.png")
    paste_scaled(board, crab, (320, y), 2.2, "螃蟹 · 放大", 11)
    paste_scaled(board, crab, (320, y + 130), 1.0, "螃蟹 · 实际", 11)
    for index, kind in enumerate(("broad", "ribbon")):
        plant = load(f"pond/plants/{kind}_00.png")
        paste_scaled(board, plant, (600 + index * 150, y), 1.6, f"{kind} 水草", 11)
    # 八种鱼一览
    for index, fish_id in enumerate(("crucian", "carp", "grass", "bass",
                                     "koi", "moon", "arowana", "angel")):
        art = load(f"pond/fish/{fish_id}/swim_00.png")
        paste_scaled(board, art, (920 + (index % 2) * 170, y + (index // 2) * 60), 1.0, fish_id, 10)
    text((920, y - 18), "八种鱼（实际尺寸）", size=11)
    y += 250

    # 场景
    text((40, y), "4  场景拼装：农场与鱼塘（素材之间的关系）", size=18, bold=True, ink=title_ink)
    y += 34
    draw.line((40, y, width - 40, y), fill=rule, width=1)
    y += 22
    farm = load("farm/scene/farm_scene.png")
    paste_scaled(board, farm, (40, y), 1.0, "农场场景：六块地 + 作物 + 栅栏 + 洒水壶", 11)
    pond = load("pond/scene/pond_scene.png")
    paste_scaled(board, pond, (600, y), 1.0, "鱼塘场景：水面 + 边缘水草 + 鱼 + 螃蟹", 11)
    y += max(farm.height, pond.height) + 70

    # 说明
    text((40, y), "说明与状态", size=18, bold=True, ink=title_ink)
    y += 30
    notes = [
        "· 这些素材由本地 Python 绘制生成，不是 AI 图像生成，属于「草稿级」通过 AI 可用工具制作的占位实现。",
        "· 形态与配色按 Soft Illustration 规则：暖棕描边、单层底色 + 一层阴影、统一左上光、少纹理。",
        "· 猫与狗共用 160×150 画布、脚底锚点 (80,146)，动画帧尺寸与比例保持一致。",
        "· 尚未验证：125%/150%/200% DPI 下的清晰度、真实 Tkinter 窗口中的深色桌面观感、动画节奏手感。",
        "· 待批准后才会扩充：完整动画帧集、更多外观、家具、图标统一。",
    ]
    for line in notes:
        text((40, y), line, size=12)
        y += 22

    board = board.crop((0, 0, width, y + 30))
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / ("approval_board_dark.png" if dark else "approval_board.png")
    board.convert("RGB").save(target, "PNG", optimize=True)
    return target


def main() -> int:
    if not (ART / "companions" / "manifests.json").exists():
        print("还没有素材，先跑 tools/artgen.py")
        return 1
    light = build(dark=False)
    dark = build(dark=True)
    print("审批板：")
    print(" ", light)
    print(" ", dark)
    return 0


if __name__ == "__main__":
    sys.exit(main())
