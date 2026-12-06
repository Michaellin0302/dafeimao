"""桌宠：状态、互动、等级、物种与外观。

V2 规则（09_REVIEW_DECISIONS.md / 10_UI_DIRECTION.md）：
- 自给自足：不喊饿、不催、几天没打开也不掉好感、不死亡
- 摸摸 / 陪玩是「增加反应」，不是「维持它活着」
- 2.1 起「小世界」下线，喂食与零食一并移除：桌宠没有饱食度，
  不会再出现「越久不打开越蔫」的状态
- 猫和狗共用同一套行为与进度，只是素材清单不同（species-specific manifest）
- 外观按物种分别记住（preferences per species），换物种不丢进度与库存
"""
from __future__ import annotations

import random
import time
from bisect import bisect_right
from typing import Dict, List, Optional, Tuple

# ----------------------------------------------------------------- 物种 / 外观
COMPANION_SPECIES = ("cat", "dog")

SPECIES_META = {
    "cat": {"name": "猫咪", "default_look": "cream"},
    "dog": {"name": "狗狗", "default_look": "oatmeal"},
}

# 每个物种各自的外观（都对应 asset manifest 里的 appearance id）
LOOKS: Dict[str, Dict[str, Dict[str, str]]] = {
    "cat": {
        "cream": {"name": "奶油猫", "body": "#F7E7CE", "ear": "#F3B3A8", "line": "#6B5A48"},
        "peach": {"name": "蜜桃猫", "body": "#FBDCCF", "ear": "#EFBFAE", "line": "#7A5347"},
    },
    "dog": {
        "oatmeal": {"name": "燕麦狗", "body": "#E8D3B0", "ear": "#C8A87E", "line": "#6B5740"},
        "caramel": {"name": "焦糖狗", "body": "#E2B98D", "ear": "#BE9161", "line": "#6E5033"},
    },
}

DEFAULT_COMPANION = {
    "visible": False,          # 首次启动默认不显示，等用户自己选
    "species": "cat",
    "looks": {},               # 每个物种各自记住外观 {"cat": "cream", "dog": "oatmeal"}
    "size": "standard",        # small / standard
    "edge": "bottom_right",    # 平时贴着哪个屏幕边缘
}

PET_LEVELS = [0, 30, 90, 180, 320, 520, 800, 1200, 1700]

# V1 稳定版的皮肤表（V2 主界面不用，保留避免破坏旧界面与旧测试）
SKINS: Dict[str, Dict[str, str]] = {
    "cream": {"name": "奶油团", "body": "#F7E7CE", "belly": "#FFF8EE", "ear": "#E9CDAA", "cheek": "#F3B3A8"},
    "mint": {"name": "薄荷团", "body": "#D8EFE1", "belly": "#F3FCF7", "ear": "#B8DFC8", "cheek": "#F1AFA6"},
    "lilac": {"name": "葡萄团", "body": "#E7DEF8", "belly": "#F8F4FF", "ear": "#CDBCE8", "cheek": "#F0B0C0"},
    "peach": {"name": "蜜桃团", "body": "#FBDCCF", "belly": "#FFF2EC", "ear": "#EFBFAE", "cheek": "#EF9C97"},
    "leo": {"name": "Leo", "body": "#0E6E86", "belly": "#FFF6D8", "ear": "#0A5568", "cheek": "#F3A6A0"},
}

SKIN_UNLOCK = {"cream": 1, "mint": 2, "lilac": 4, "peach": 6, "leo": 1}

TREATS: Dict[str, Dict] = {}
TREAT_ORDER: List[str] = []

# ----------------------------------------------------------------- 物种 / 外观
def normalize_companion(raw: Optional[Dict]) -> Dict:
    """把存档里的陪伴物设置补全成当前结构（老存档没有这些字段也能用）。"""
    data = dict(DEFAULT_COMPANION)
    if isinstance(raw, dict):
        data.update({k: v for k, v in raw.items() if k in DEFAULT_COMPANION})
    if data.get("species") not in COMPANION_SPECIES:
        data["species"] = "cat"
    if data.get("size") not in ("small", "standard"):
        data["size"] = "standard"
    if data.get("edge") not in ("bottom_right", "bottom_left", "top_right", "top_left", "keep"):
        data["edge"] = "bottom_right"
    looks = data.get("looks")
    if not isinstance(looks, dict):
        looks = {}
    fixed: Dict[str, str] = {}
    for species in COMPANION_SPECIES:
        allowed = list(LOOKS[species])
        value = looks.get(species)
        fixed[species] = value if value in allowed else SPECIES_META[species]["default_look"]
    data["looks"] = fixed
    data["visible"] = bool(data.get("visible"))
    return data


def companion_look(companion: Dict, species: Optional[str] = None) -> str:
    """当前（或指定物种的）外观 id。"""
    companion = normalize_companion(companion)
    species = species if species in COMPANION_SPECIES else companion["species"]
    return companion["looks"][species]


def companion_colors(companion: Dict) -> Dict[str, str]:
    companion = normalize_companion(companion)
    species = companion["species"]
    look = companion["looks"][species]
    palette = dict(LOOKS[species][look])
    palette["species"] = species
    palette["look"] = look
    return palette


def set_companion_species(companion: Dict, species: str) -> Tuple[Dict, bool]:
    """换物种：只改物种与可见性，进度 / 库存 / 每个物种的外观都保留。"""
    data = normalize_companion(companion)
    if species not in COMPANION_SPECIES:
        raise ValueError("没有这个物种")
    changed = data["species"] != species
    data["species"] = species
    return data, changed


def set_companion_look(companion: Dict, look: str, species: Optional[str] = None) -> Dict:
    data = normalize_companion(companion)
    species = species if species in COMPANION_SPECIES else data["species"]
    if look not in LOOKS[species]:
        raise ValueError("这个物种没有这个外观")
    data["looks"][species] = look
    return data


def companion_manifest_path(species: str, look: Optional[str] = None) -> str:
    """素材清单的稳定路径（业务逻辑只认 id，不认具体文件名）。"""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    species = species if species in COMPANION_SPECIES else "cat"
    base = root / "assets" / "companions" / species
    if look:
        return str(base / f"{look}.json")
    return str(base / "manifest.json")



# ----------------------------------------------------------------- 等级
# ----------------------------------------------------------------- 数值兜底
def _num(value, default: float = 0.0) -> float:
    """桌宠数值字段不可信：字符串 / None / NaN / inf 都要退回默认值。

    存档被手工改坏时，`pet.mood < 45` 这种比较会直接抛 TypeError，
    整个 state 组装就挂了；这里统一收口。
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    if number != number or number in (float("inf"), float("-inf")):
        return float(default)
    return number


def level_from_exp(exp: float) -> int:
    return max(1, min(len(PET_LEVELS), bisect_right(PET_LEVELS, max(0.0, _num(exp)))))


def level_progress(exp: float) -> Tuple[int, float, float]:
    """返回 (等级, 当前等级内经验, 升到下一级需要的经验)。"""
    exp = _num(exp)
    level = level_from_exp(exp)
    if level >= len(PET_LEVELS):
        return level, 1.0, 1.0
    low = PET_LEVELS[level - 1]
    high = PET_LEVELS[level]
    return level, float(exp) - low, float(high - low)


def skins_available(exp: float) -> List[str]:
    level = level_from_exp(exp)
    return [sid for sid, need in SKIN_UNLOCK.items() if level >= need]


def skin_colors(skin_id: str) -> Dict[str, str]:
    return SKINS.get(skin_id, SKINS["cream"])


# ----------------------------------------------------------------- 状态
def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, _num(value, low)))


def mood_key(pet: Dict) -> str:
    """心情只由「此刻」决定：睡着了 / 心情低 / 心情好。没有饥饿。"""
    if pet.get("sleeping"):
        return "sleeping"
    mood = _num(pet.get("mood"), 100.0)
    if mood < 45:
        return "sad"
    if mood >= 78:
        return "happy"
    return "ok"


MOOD_TEXT = {
    "happy": "心情很好",
    "ok": "还不错",
    "sad": "有点安静",
    "sleeping": "睡着啦",
}


def mood_text(pet: Dict) -> str:
    return MOOD_TEXT.get(mood_key(pet), "还不错")


# 心情 / 精力的恢复：没有喂食之后，桌宠必须能自己缓过来，
# 否则旧存档里 mood=14 / energy=11 的团子会永远停在「有点安静」。
RECOVER_FLOOR = 62.0          # 低于这个值就自己缓回来
RECOVER_RAMP_SECONDS = 1800.0  # 半小时内线性补到下限，不是一次跳变，也不拖一整天


def catch_up(pet: Dict, now: Optional[float] = None) -> Dict:
    """把「上一版靠喂食才能回」的状态补回来。

    旧存档里 mood/energy 可能已经被喂食前的衰减压到个位数。
    现在没有喂食，如果还按小时慢慢爬，用户看到的会是一只长期蔫着的猫。
    这里按「距离下限的差额 × 时间比例」补：在线半小时内平滑补满，
    离线久了的第一次 tick 也能立刻恢复到下限附近。
    """
    now = now if now is not None else time.time()
    last = float(pet.get("last_tick") or now)
    elapsed = max(0.0, now - last)
    if elapsed <= 0:
        return {"mood": 0.0, "energy": 0.0}
    # 已经超过 ramp 时间（比如关了一晚上），直接补满；否则按比例补
    ratio = min(1.0, elapsed / RECOVER_RAMP_SECONDS)
    changed = {}
    for key in ("mood", "energy"):
        current = float(pet.get(key, RECOVER_FLOOR))
        if current >= RECOVER_FLOOR:
            continue
        target = current + (RECOVER_FLOOR - current) * ratio
        pet[key] = round(target, 2)
        changed[key] = pet[key] - current
    if changed:
        pet.setdefault("recovered_at", now)
    return changed


def decay(pet: Dict, now: Optional[float] = None) -> Dict:
    """按真实时间衰减状态；离线最多补 10 小时。

    不再有饱食度：桌宠不会因为几天没打开而「饿着」。心情和精力也不会
    被压到很难看——心情有下限，精力只在清醒时缓慢下降，睡一觉就回满。
    """
    now = now if now is not None else time.time()
    catch_up(pet, now)              # 旧存档里被喂食撑着的低数值，先自己缓回来
    last = float(pet.get("last_tick") or now)
    elapsed = max(0.0, now - last)
    pet["last_tick"] = now
    capped = min(elapsed, 10 * 3600)
    if capped < 3:
        return {"mood": 0.0, "energy": 0.0, "elapsed": elapsed}

    mood = float(pet.get("mood", RECOVER_FLOOR))
    energy = float(pet.get("energy", RECOVER_FLOOR))

    if pet.get("sleeping"):
        energy += capped / 70.0       # 1.2 分钟回 1 点
        mood += capped / 3600.0
    else:
        # 没有喂食了，日常只做很轻的衰减：一天最多掉个位数
        mood -= capped / 5400.0       # 约 90 分钟掉 1 点
        energy -= capped / 7200.0     # 约 2 小时掉 1 点

    new_mood = _clamp(mood, 45.0, 100.0)
    new_energy = _clamp(energy, 30.0, 100.0)
    delta = {
        "mood": new_mood - float(pet.get("mood", RECOVER_FLOOR)),
        "energy": new_energy - float(pet.get("energy", RECOVER_FLOOR)),
        "elapsed": elapsed,
    }
    pet["mood"], pet["energy"] = new_mood, new_energy
    if pet.get("sleeping") and new_energy >= 100:
        pet["sleeping"] = False
        delta["woke"] = True
    return delta


# ----------------------------------------------------------------- 互动
def _apply(pet: Dict, mood=0, energy=0, exp=0, affection=0) -> Optional[int]:
    old_exp = float(pet.get("exp", 0))
    pet["mood"] = _clamp(float(pet.get("mood", 80)) + mood, 45.0, 100.0)
    pet["energy"] = _clamp(float(pet.get("energy", 70)) + energy)
    pet["exp"] = max(0.0, old_exp + exp)
    pet["affection"] = int(pet.get("affection", 0)) + affection
    new_level = level_from_exp(pet["exp"])
    if exp and new_level > level_from_exp(old_exp):
        return new_level
    return None


def remember(pet: Dict, key: str, text: str) -> bool:
    """记录一次成长记忆；同一个 key 只记一次。"""
    keys = pet.setdefault("memory_keys", [])
    if key in keys:
        return False
    keys.append(key)
    pet.setdefault("memories", []).append({
        "day": time.strftime("%Y-%m-%d"),
        "text": text,
    })
    return True


def pat(pet: Dict) -> Tuple[bool, str]:
    if pet.get("sleeping"):
        return False, "嘘，它在睡觉"
    level = _apply(pet, mood=3, exp=1.5, affection=1)
    lines = [
        "蹭了蹭你的手心。",
        "眯起眼睛，很受用的样子。",
        "发出小小的呼噜声。",
        "歪头看你，好像在说「继续」。",
    ]
    msg = f"{pet.get('name', '团子')}{random.choice(lines)}"
    if level:
        msg += f" 升到 {level} 级啦！"
    return True, msg


def play(pet: Dict) -> Tuple[bool, str]:
    if pet.get("sleeping"):
        return False, "它睡着了，先别吵它"
    if float(pet.get("energy", 0)) < 12:
        return False, "它太困了，先让它睡一会儿吧"
    level = _apply(pet, mood=8, energy=-10, exp=4, affection=2)
    msg = "你陪它玩了一会儿小球，尾巴摇得很欢。"
    if level:
        msg += f" 升到 {level} 级啦！"
    return True, msg


def toggle_sleep(pet: Dict) -> str:
    if pet.get("sleeping"):
        pet["sleeping"] = False
        return "它醒了，伸了个懒腰。"
    pet["sleeping"] = True
    return "它蜷成一团，睡着了。"


def set_name(pet: Dict, name: str) -> str:
    name = (name or "").strip()[:8]
    if not name:
        return pet.get("name", "团子")
    pet["name"] = name
    return name


# ----------------------------------------------------------------- 说话
# V2 规则：桌宠自给自足——不喊饿、不埋怨被忘记、不催、不制造内疚。
# 心情和精力只是表情与状态，摸摸和陪玩会让它高兴，但都不是「维持它活着」。
IDLE_LINES = [
    "这里很暖和。",
    "窗边有点亮。",
    "我在角落里，不吵你。",
    "要不要喝口水。",
    "坐累了就起来走两步。",
    "看看远处吧，眼睛歇一会儿。",
    "这个下午的节奏，还行吗。",
]

HAPPY_LINES = ["今天天气不错。", "我在晒太阳。", "尾巴自己摇起来了。"]
SLEEPY_LINES = ["眯一会儿。", "打个盹，不叫你。"]
SLEEP_LINES = ["Zzz……", "（翻了个身）"]

# 旧的「饿了 / 好无聊」那类话不再主动说；保留一组只在被摸时用的柔和回复
QUIET_LINES = ["（安静地待着）", "嗯，我在。", "不用管我也没关系。"]


def speech(pet: Dict, kind: str = "idle") -> str:
    key = mood_key(pet)
    if key == "sleeping":
        return random.choice(SLEEP_LINES)
    if kind == "idle":
        if key == "sad":
            return random.choice(QUIET_LINES)
        if key == "happy":
            return random.choice(HAPPY_LINES)
        return random.choice(IDLE_LINES)
    if kind == "pat":
        return random.choice(["呼噜呼噜……", "再摸一下。", "嘿嘿。"])
    if kind == "play":
        return random.choice(["跑起来啦！", "接住！", "再来一次！"])
    if kind == "sleep":
        return random.choice(SLEEP_LINES)
    return random.choice(IDLE_LINES)
