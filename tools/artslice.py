"""把全部素材源图切成独立透明 PNG（开发机工具，不参与运行时）。

支持三张源图：
    1. art_source/static_source_white.png      948×1659   4×7 综合素材（第一行已修正脚部）
    2. art_source/plants_5x4_stages.png        1280×1600  5×4 新增作物四阶段
    3. art_source/angelfish.png                1199×1312  神仙鱼

做法（对应 INTEGRATION_CN.md §2）：
- 源图是 RGB 白底，**没有 alpha**。
- 不能「全局删白」：猫的奶油色身体、鱼肚、花心都是浅色，会被一起删掉。
  所以从图像边缘做**泛洪**判定背景，内部浅色保持不透明。
- 用**连通域**而不是机械等分网格：上一版按 237px 硬切把猫的脚切断了。
- 去白晕 + 1px 羽化，保留胡须、鱼须、细叶、神仙鱼的腹部丝鳍。

用法：
    python -X utf8 tools/artslice.py            # 切分全部
    python -X utf8 tools/artslice.py --sheet    # 另出对照表
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from matte import cutout as _cutout  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "art_source"
OUT = SRC_DIR / "sliced"

MAIN_SHEET = SRC_DIR / "static_source_white.png"
PLANT_SHEET = SRC_DIR / "plants_5x4_stages.png"
ANGEL_SHEET = SRC_DIR / "angelfish.png"

ROWS, COLS = 7, 4
PLANT_ROWS, PLANT_COLS = 5, 4

SLOTS = {
    (1, 1): ("pet_cat_awake", "猫清醒"),
    (1, 2): ("pet_cat_sleep", "猫睡眠"),
    (1, 3): ("pet_dog_awake", "狗清醒"),
    (1, 4): ("pet_dog_sleep", "狗睡眠"),
    (2, 1): ("fish_silver_slender", "银色细鱼"),
    (2, 2): ("fish_gold_highbody", "金色高身鱼"),
    (2, 3): ("fish_cream_koi", "奶油杏色锦鲤"),
    (2, 4): ("fish_bluegray_slim", "蓝灰流线鱼"),
    (3, 1): ("fish_peach_fantail", "桃色扇尾"),
    (3, 2): ("fish_olive_striped", "橄榄条纹鱼"),
    (3, 3): ("fish_gray_catfish", "灰色鲶鱼"),
    (3, 4): ("fish_pale_teal_long", "浅青长鱼"),
    (4, 1): ("crab", "螃蟹"),
    (4, 2): ("plant_ribbon", "带状水草"),
    (4, 3): ("plant_broad", "阔叶水草"),
    (4, 4): ("plant_tall", "高水草"),
    (5, 1): ("plot_empty", "空地"),
    (5, 2): ("plot_seeded", "播种地"),
    (5, 3): ("crop_sprout_small", "小幼苗"),
    (5, 4): ("crop_sprout_mid", "中幼苗"),
    (6, 1): ("crop_carrot_plant", "胡萝卜植株"),
    (6, 2): ("crop_berry_plant", "草莓植株"),
    (6, 3): ("crop_tomato_plant", "番茄植株（项目无此作物）"),
    (6, 4): ("crop_wheat_plant", "麦穗"),
    (7, 1): ("item_carrot", "胡萝卜物品"),
    (7, 2): ("item_berry", "草莓物品"),
    (7, 3): ("prop_wateringcan", "浇水壶"),
    (7, 4): ("prop_fence", "围栏"),
}

# plants_5x4_stages.png：每行一种，列 = 阶段 1..4
PLANT_ROWS_MAP = ["pumpkin", "sunflower", "succulent", "cactus", "pothos"]

BG_MIN = 234
BG_SAT = 26
MIN_AREA = 40


def background_mask(rgb: np.ndarray) -> np.ndarray:
    h, w, _ = rgb.shape
    mn = rgb.min(axis=2)
    mx = rgb.max(axis=2)
    cand = (mn >= BG_MIN) & ((mx - mn) <= BG_SAT)
    bg = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if cand[y, x] and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if cand[y, x] and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and cand[ny, nx] and not bg[ny, nx]:
                bg[ny, nx] = True
                q.append((ny, nx))
    return bg


def label_components(fg: np.ndarray):
    h, w = fg.shape
    labels = np.zeros((h, w), np.int32)
    parent = [0]

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    nxt = 1
    for y in range(h):
        row = fg[y]
        for x in range(w):
            if not row[x]:
                continue
            up = labels[y - 1, x] if y > 0 else 0
            left = labels[y, x - 1] if x > 0 else 0
            if up and left:
                labels[y, x] = min(up, left)
                union(up, left)
            elif up:
                labels[y, x] = up
            elif left:
                labels[y, x] = left
            else:
                labels[y, x] = nxt
                parent.append(nxt)
                nxt += 1

    mapping = {}
    flat = 1
    out = np.zeros_like(labels)
    for y in range(h):
        for x in range(w):
            lab = labels[y, x]
            if not lab:
                continue
            root = find(lab)
            if root not in mapping:
                mapping[root] = flat
                flat += 1
            out[y, x] = mapping[root]
    return out, flat - 1


def assign(labels, count, rows, cols):
    ch, cw = labels.shape[0] / rows, labels.shape[1] / cols
    per = {}
    for lab in range(1, count + 1):
        mask = labels == lab
        area = int(mask.sum())
        if area < MIN_AREA:
            continue
        ys, xs = np.nonzero(mask)
        row = min(rows, int(ys.mean() // ch) + 1)
        col = min(cols, int(xs.mean() // cw) + 1)
        per.setdefault((row, col), []).append(lab)
    return per


def compose(rgb, labels, labs, pad=2):
    """把一个槽位的所有连通域合成一张透明 PNG（用 matte 模块做高质量抠图）。"""
    h, w, _ = rgb.shape
    keep = np.isin(labels, labs)
    ys, xs = np.nonzero(keep)
    if not len(ys):
        return None
    y0, y1 = max(0, ys.min() - pad), min(h, ys.max() + 1 + pad)
    x0, x1 = max(0, xs.min() - pad), min(w, xs.max() + 1 + pad)
    sub_rgb = rgb[y0:y1, x0:x1]
    sub_bg = ~keep[y0:y1, x0:x1]
    return _cutout(sub_rgb, sub_bg)


def slice_sheet(path: Path, rows: int, cols: int, out_dir: Path, name_map, report, prefix=""):
    src = Image.open(path).convert("RGB")
    rgb = np.asarray(src)
    print(f"  {path.name} {src.width}x{src.height}")
    bg = background_mask(rgb)
    labels, count = label_components(~bg)
    per = assign(labels, count, rows, cols)
    print(f"    连通域 {count}")

    for (r, c), meta in name_map.items():
        art_id, cn = meta[0], meta[1]
        labs = per.get((r, c), [])
        if not labs:
            print(f"    !! 空槽 {r},{c} {art_id}")
            continue
        img = compose(rgb, labels, labs)
        if img is None:
            continue
        fname = f"{prefix}{art_id}.png"
        img.save(out_dir / fname, "PNG", optimize=True)
        a = np.asarray(img)[:, :, 3]
        report.append({
            "art_id": art_id, "cn": cn, "slot": [r, c], "file": fname,
            "size": [img.width, img.height],
            "opaque_px": int((a > 250).sum()),
            "soft_edge_px": int(((a > 10) & (a <= 250)).sum()),
        })


def slice_single(path: Path, art_id: str, cn: str, out_dir: Path, report):
    src = Image.open(path).convert("RGB")
    rgb = np.asarray(src)
    bg = background_mask(rgb)
    labels, count = label_components(~bg)
    # 取面积最大的若干块（神仙鱼可能有分离的丝鳍）
    areas = [(int((labels == i).sum()), i) for i in range(1, count + 1)]
    areas.sort(reverse=True)
    keep = [i for a, i in areas if a >= 30]
    img = compose(rgb, labels, keep)
    if img is None:
        return
    fname = f"{art_id}.png"
    img.save(out_dir / fname, "PNG", optimize=True)
    a = np.asarray(img)[:, :, 3]
    report.append({"art_id": art_id, "cn": cn, "slot": ["single", art_id], "file": fname,
                   "size": [img.width, img.height],
                   "opaque_px": int((a > 250).sum()),
                   "soft_edge_px": int(((a > 10) & (a <= 250)).sum())})


def build_sheet(out_dir: Path, report: list, cols: int = 6, cell: int = 170):
    pad, label_h = 14, 16
    rows = (len(report) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (cell + pad) + pad,
                             rows * (cell + label_h + pad) + pad), (250, 248, 244))
    draw = ImageDraw.Draw(sheet)
    for index, item in enumerate(report):
        r, c = divmod(index, cols)
        x, y = pad + c * (cell + pad), pad + r * (cell + label_h + pad)
        for cy in range(0, cell, 14):
            for cx in range(0, cell, 14):
                if (cx // 14 + cy // 14) % 2:
                    draw.rectangle((x + cx, y + cy, x + cx + 13, y + cy + 13), fill=(228, 226, 222))
        img = Image.open(out_dir / item["file"]).convert("RGBA")
        img.thumbnail((cell, cell), Image.LANCZOS)
        sheet.paste(img, (x + (cell - img.width) // 2, y + (cell - img.height) // 2), img)
        draw.text((x + 2, y + cell + 2), item["file"][:26], fill=(60, 50, 40))
    target = out_dir / "_contact_sheet.png"
    sheet.save(target, "PNG")
    print("对照表 →", target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sheet", action="store_true")
    args = parser.parse_args()

    for p in (MAIN_SHEET, PLANT_SHEET, ANGEL_SHEET):
        if not p.exists():
            print("缺少源图：", p)
            return 1

    OUT.mkdir(parents=True, exist_ok=True)
    report = []

    print("切分综合素材（24 对象 + 4 宠物）…")
    slice_sheet(MAIN_SHEET, ROWS, COLS, OUT, SLOTS, report)

    print("切分新增作物四阶段…")
    plant_map = {}
    for row_index, crop_id in enumerate(PLANT_ROWS_MAP, start=1):
        for stage in range(1, PLANT_COLS + 1):
            plant_map[(row_index, stage)] = (
                f"crop_{crop_id}_s{stage:02d}", f"{crop_id} 阶段{stage}")
    slice_sheet(PLANT_SHEET, PLANT_ROWS, PLANT_COLS, OUT, plant_map, report)

    print("切分神仙鱼…")
    slice_single(ANGEL_SHEET, "fish_angelfish", "神仙鱼", OUT, report)

    (OUT / "slice_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.sheet:
        build_sheet(OUT, report)
    print(f"\n共 {len(report)} 张 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
