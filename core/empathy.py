"""轻量情绪文案：只做本地随机，不联网。"""
from __future__ import annotations

import random
from datetime import date
from typing import Optional

MORNING_LINES = [
    "早上好，今天也一起慢慢来。",
    "今天来得这么早，先喝口水，快乐开启新的一天。",
    "新的一天开始啦，Leo 在这儿陪着你。",
    "早安，今天也会是有一点小好事的一天。",
]
MICRO_REST_LINES = [
    "一分钟微休息：伸个懒腰，肩膀放松，喝口水。",
    "停一下，活动一下脖子，身体舒舒服服再继续。",
    "给自己一分钟，深呼吸，肩膀放下来。",
]
SEASON_LINES = {
    3: "春天了，窗边好像亮了一点。",
    4: "春天了，窗边好像亮了一点。",
    5: "春天了，窗边好像亮了一点。",
    6: "夏天到了，记得多喝水。",
    7: "夏天到了，记得多喝水。",
    8: "夏天到了，记得多喝水。",
    9: "秋天了，慢慢来就好。",
    10: "秋天了，慢慢来就好。",
    11: "秋天了，慢慢来就好。",
    12: "冬天了，手边放杯热的吧。",
    1: "冬天了，手边放杯热的吧。",
    2: "冬天了，手边放杯热的吧。",
}


def morning_line() -> str:
    return random.choice(MORNING_LINES)


def micro_rest_line() -> str:
    return random.choice(MICRO_REST_LINES)


def season_line(today: Optional[date] = None) -> str:
    return SEASON_LINES.get((today or date.today()).month, "")
