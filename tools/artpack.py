"""把素材按**项目真实 ID** 打包进运行目录，并生成 manifest。

两个来源，优先用成品：
    1. `art_ready/` —— 第三方交付的 RGBA 成品图。**原样复制，不碰 alpha**，
       不做白底删除、不做绿幕、不二次抠图（这是包作者明确要求的）。
    2. `art_source/sliced/` —— 早期从白底拼版切出来的图（需要 tools/matte.py 抠）。

映射原则：
- 先读真实 ID 再映射，不预填虚构 ID。
- 外形不符就不硬凑。
- 不因为美术多出来就改游戏目录。

用法：python -X utf8 tools/artpack.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
READY = ROOT / "art_ready"
SLICED = ROOT / "art_source" / "sliced"
ART = ROOT / "assets" / "art"

PACK_VERSION = "preview3-batch2"

# ---------------------------------------------------------------- 作物（8 种）
# 主素材图只给了 3 种成熟作物；其余 5 种有 4 个阶段。
CROP_FROM_MAIN = {
    "carrot": "crop_carrot_plant",
    "wheat": "crop_wheat_plant",
    "berry": "crop_berry_plant",
}
ALL_CROPS = ["carrot", "wheat", "berry", "pumpkin", "sunflower",
             "succulent", "cactus", "pothos"]

# ---------------------------------------------------------------- 鱼（8 种）
FISH_MATCH = {
    "crucian": ("fish_silver_slender", "ok", "细长小身、叉尾、银灰 —— 鲫鱼的体型"),
    "carp": ("fish_gold_highbody", "ok", "圆胖高背、金鳞 —— 鲤鱼的体型"),
    "grass": ("fish_olive_striped", "ok", "长条、橄榄绿、方正尾 —— 草鱼的体型"),
    "bass": ("fish_bluegray_slim", "ok", "细长、蓝灰、棘状背鳍 —— 鲈鱼的体型"),
    "koi": ("fish_cream_koi", "ok", "奶油底 + 杏色斑、宽尾 —— 锦鲤"),
    "moon": ("fish_peach_fantail", "ok", "淡桃色、扇形长鳍 —— 月光鱼"),
    "arowana": ("arowana_gold", "ok", "细长短身 + 金色调 —— 金龙鱼（第二批已调色）"),
    "angel": ("fish_angelfish", "ok", "高身体、上下长鳍、腹部丝状鳍 —— 神仙鱼"),
}

PET_POSES = {"awake": ["idle", "blink", "happy", "eat", "play", "wake"], "sleep": ["sleep"]}
PLANTS = {"ribbon": "plant_ribbon", "broad": "plant_broad", "tall": "plant_tall"}
SPROUTS = {"small": "crop_sprout_small", "mid": "crop_sprout_mid"}
ITEMS = {"carrot": "item_carrot", "berry": "item_berry"}
PROPS = {"wateringcan": "prop_wateringcan", "fence": "prop_fence"}


def ready_png(name: str):
    p = READY / f"{name}.png"
    return p if p.exists() else None


def place(src: Path, relative: str, direct: bool) -> dict:
    """direct=True 表示成品 RGBA，原样复制，**不做任何像素处理**。"""
    dst = ART / relative
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    with Image.open(dst) as im:
        w, h = im.size
        mode = im.mode
    return {"path": relative.replace("\\", "/"), "pixel": [w, h],
            "mode": mode, "source": "ready" if direct else "sliced",
            "source_file": src.name}


def from_ready(name: str, relative: str) -> dict | None:
    p = ready_png(name)
    return place(p, relative, True) if p else None


def from_sliced(art_id: str, relative: str) -> dict:
    src = SLICED / f"{art_id}.png"
    if not src.exists():
        raise FileNotFoundError(src)
    return place(src, relative, False)


def resolve_crop_stage(crop_id: str, n: int):
    """n = 1..4（源图的四个阶段）。返回 (dict, 实际阶段号)。"""
    ready = ready_png(f"{crop_id}_stage_{n:02d}")
    if ready:
        return from_ready(f"{crop_id}_stage_{n:02d}",
                          f"farm/crops/{crop_id}/stage_{n:02d}.png"), n
    sliced = SLICED / f"crop_{crop_id}_s{n:02d}.png"
    if sliced.exists():
        return from_sliced(f"crop_{crop_id}_s{n:02d}",
                           f"farm/crops/{crop_id}/stage_{n:02d}.png"), n
    if n >= 4 and crop_id in CROP_FROM_MAIN:
        art_id = CROP_FROM_MAIN[crop_id]
        return from_sliced(art_id, f"farm/crops/{crop_id}/stage_04.png"), n
    # 回退到已存在的最近阶段（基座作物只有 01/02 + 成熟）
    for back in (n - 1, n - 2, n + 1):
        if 1 <= back <= 4:
            try:
                return resolve_crop_stage(crop_id, back)
            except FileNotFoundError:
                continue
    raise FileNotFoundError(f"{crop_id} 阶段 {n} 无可用素材")


def main() -> int:
    manifest = {
        "schema_version": 2,
        "art_pack_version": PACK_VERSION,
        "sources": {
            "ready": "art_ready/（RGBA 成品，原样使用，不改 alpha）",
            "sliced": "art_source/sliced/（白底拼版切图，经 tools/matte.py 抠图）",
        },
        "note": "静态图，无逐帧动画。成品图直接导入，不做二次抠图。",
        "anchor_system": "归一化坐标，左上原点；(0.5,1.0)=底部中心，(0.5,0.5)=中心",
        "crop": {}, "fish": {}, "pet": {}, "plot": {}, "plant": {},
        "item": {}, "prop": {}, "missing": {}, "unused": {},
    }

    # ---- 地块：干净的土（无坑），浇水另有深色版 ----
    for key, name in (("empty", "dirt_plain"), ("watered", "dirt_watered")):
        entry = from_ready(name, f"farm/plots/{key}.png")
        if entry is None:
            raise FileNotFoundError(name)
        entry.update({"entity_id": key, "anchor": [0.5, 0.5], "review": "ok"})
        manifest["plot"][key] = entry
    for key, art_id in SPROUTS.items():
        entry = from_sliced(art_id, f"farm/sprouts/{key}.png")
        entry.update({"entity_id": key, "anchor": [0.5, 1.0], "review": "ok"})
        manifest["plot"][f"sprout_{key}"] = entry

    # ---- 作物：8 种，逻辑阶段 0..3 对应源图 1..4 ----
    for crop_id in ALL_CROPS:
        stages, assets, notes = {}, {}, []
        for logical in range(4):
            n = logical + 1
            try:
                entry, real_n = resolve_crop_stage(crop_id, n)
            except FileNotFoundError:
                continue
            stages[str(logical)] = entry["path"]
            assets[str(logical)] = entry
            if real_n != n:
                notes.append(f"逻辑阶段 {logical} 复用源图阶段 {real_n}")
        manifest["crop"][crop_id] = {
            "entity_id": crop_id,
            "stages": stages,
            "anchor": [0.5, 1.0],          # 根部锚点：源图 y≈286/320
            "anchor_px": [160, 286],
            "canvas": [320, 320],
            "review": "ok",
            "review_note": "；".join(notes) or "四个阶段均为该作物专属素材",
            "assets": assets,
        }

    # ---- 鱼 ----
    for fish_id, (art_id, review, why) in FISH_MATCH.items():
        if ready_png(art_id):
            entry = from_ready(art_id, f"pond/fish/{fish_id}.png")
        else:
            entry = from_sliced(art_id, f"pond/fish/{fish_id}.png")
        entry.update({"entity_id": fish_id, "anchor": [0.5, 0.5],
                      "review": review, "review_note": why, "mirror": True})
        manifest["fish"][fish_id] = entry

    # ---- 桌宠 ----
    for species in ("cat", "dog"):
        poses = {}
        for pose, states in PET_POSES.items():
            entry = from_sliced(f"pet_{species}_{pose}", f"pets/{species}/{pose}.png")
            entry.update({"entity_id": species, "pose": pose, "states": states,
                          "anchor": [0.5, 1.0], "review": "ok"})
            poses[pose] = entry
        poses["fallback"] = "awake"
        manifest["pet"][species] = poses

    # ---- 水草 / 螃蟹 / 物品 / 道具 ----
    for key, art_id in PLANTS.items():
        entry = from_sliced(art_id, f"pond/plants/{key}.png")
        entry.update({"entity_id": key, "anchor": [0.5, 1.0], "review": "ok"})
        manifest["plant"][key] = entry
    entry = from_sliced("crab", "pond/crab.png")
    entry.update({"entity_id": "crab", "anchor": [0.5, 1.0], "review": "ok"})
    manifest["prop"]["crab"] = entry
    for key, art_id in ITEMS.items():
        entry = from_sliced(art_id, f"items/{key}.png")
        entry.update({"entity_id": key, "anchor": [0.5, 0.5], "review": "ok"})
        manifest["item"][key] = entry
    for key, art_id in PROPS.items():
        entry = from_sliced(art_id, f"props/{key}.png")
        entry.update({"entity_id": key, "anchor": [0.5, 1.0], "review": "ok"})
        manifest["prop"][key] = entry

    # ---- 缺项 / 未用 ----
    manifest["missing"] = {
        "pet:animation": "源图只有清醒/睡眠两张静态图，其余状态回退到清醒静止图，"
                         "没有用交替或拉伸伪造动画。",
    }
    partial = [cid for cid, c in manifest["crop"].items()
               if any("复用" in n for n in [c["review_note"]])]
    if partial:
        manifest["missing"]["crop:stages"] = (
            "以下作物的阶段数少于 4，部分逻辑阶段复用上一张："
            + "、".join(partial))
    manifest["unused"] = {
        "fish_gray_catfish": "鲶鱼形（有触须），项目 8 种鱼里没有对应物种",
        "crop_tomato_plant": "项目 8 种作物里没有番茄",
        "art_ready/cactus_stage_*/": "与拼版切图同源，仅在大尺寸版本更优时使用",
    }

    out = ART / "manifests" / "art.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    ready_count = sum(1 for c in manifest["crop"].values()
                      for a in c["assets"].values() if a["source"] == "ready")
    ready_count += sum(1 for p in manifest["plot"].values() if p["source"] == "ready")
    ready_count += sum(1 for f in manifest["fish"].values() if f["source"] == "ready")
    print("manifest →", out)
    print(f"  作物 {len(manifest['crop'])}/8")
    for cid, c in manifest["crop"].items():
        print(f"    {cid:10} 阶段 {len(c['stages'])}  {c['review_note']}")
    print(f"  鱼   {len(manifest['fish'])}/8")
    print(f"  地块 {list(manifest['plot'])}")
    print(f"  ready 成品素材 {ready_count} 张（原样导入，未改 alpha）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
