"""喝水休息提醒：只在上班时段的上午/下午里，按固定间隔提醒一次。

设计要点（都是踩过坑才会在意的）：

- 不写入待办列表。待办是用户自己写的东西，程序不该往里面塞。
- 不按「上次提醒时间」累加，而是按「距本段开始的分钟数」取整点。
  这样整点对齐（09:00 上班 → 10:00 / 11:00 提醒），电脑休眠再唤醒也不会
  一次性补出好几条；重启程序也不会因为 last_remind 丢失而重复提醒。
- 午休不提醒：午休本来就是休息。
- 安静模式下不提醒（由调用方判断，这里只算「该不该提醒」）。
- 用当天的日期 + 阶段 + 第几次 做幂等键，重复计算不会重复弹。
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from . import countdown

# 温和小句子。分上午/下午两套，让提醒更像「此刻」而不是模板。
MORNING_LINES = [
    "该喝口水啦，杯子就在旁边。",
    "起来走两步，肩膀松一松。",
    "眼睛也累了吧，看看窗外。",
    "上午过半了，补充点水。",
    "坐久了腰会抗议的，动一动。",
    "别急，先喝一口再继续。",
    "把杯子拿起来，喝两口。",
    "伸个懒腰吧，就现在。",
    "窗外的光还不错，抬头看一眼。",
]

AFTERNOON_LINES = [
    "下午还长，先喝口水。",
    "起来站一会儿，让腿活一活。",
    "盯屏幕久了，眨眨眼。",
    "喝口水，回来继续也不迟。",
    "脖子是不是僵了？转一转。",
    "把手里的活放一放，两分钟就好。",
    "杯子空了就去接一杯吧。",
    "慢慢来，不差这两分钟。",
    "坐正一点，深呼吸一次。",
]

TIPS = [
    "顺便活动一下手指和手腕。",
    "起来接水的时候可以走远一点的饮水机。",
    "喝水不用一次很多，几口就够。",
    "眼睛离开屏幕 20 秒，看看远处。",
    "肩膀往下沉一沉，别耸肩。",
]


def remind_interval_minutes(settings: Dict) -> int:
    """提醒间隔（分钟）。目前固定 60，留好设置项的入口。"""
    try:
        value = int(settings.get("rest_remind_minutes") or 60)
    except (TypeError, ValueError):
        value = 60
    # 太短会烦人，太长就没意义了
    if value < 15:
        value = 15
    if value > 240:
        value = 240
    return value


def _slot_index(minutes_since_start: int, interval: int, first_after: int) -> int:
    """距离本段开始多少分钟时是第几次提醒。

    first_after 是最早允许提醒的分钟数（刚上班那一会儿不打断）。
    """
    if minutes_since_start < first_after:
        return 0
    return (minutes_since_start - first_after) // interval + 1


def due_rest_reminder(settings: Dict, now: Optional[datetime] = None) -> Optional[Dict]:
    """现在该不该提醒喝水；该提醒就返回一张卡片的数据，否则 None。

    返回的 dict 和待办提醒卡的字段尽量对齐（id/text/sub/remind_at），
    前端可以复用同一套渲染，只是 id 前缀是 rest-。
    """
    now = now or datetime.now()
    if not bool(settings.get("rest_remind_enabled", True)):
        return None

    state = countdown.compute(now, settings)
    phase = state.phase
    # 只在上午 / 下午的工作时段提醒；午休、下班后、休息日都不提醒
    if phase not in ("morning", "afternoon"):
        return None

    blocks = countdown.day_times(now, settings)
    start = blocks["morning_start"] if phase == "morning" else blocks["afternoon_start"]
    end = blocks["morning_end"] if phase == "morning" else blocks["afternoon_end"]
    if now < start or now >= end:
        return None

    interval = remind_interval_minutes(settings)
    # 刚开工 / 刚午休回来，先给人 20 分钟进入状态，别一坐下就要喝水
    first_after = 20
    elapsed = int((now - start).total_seconds() // 60)
    slot = _slot_index(elapsed, interval, first_after)
    if slot <= 0:
        return None

    # 这一档应该在几点提醒：start + first_after + (slot-1)*interval
    due_minute = first_after + (slot - 1) * interval
    due_at = start + timedelta(minutes=due_minute)
    if now < due_at:
        return None
    # 超过一个完整间隔还没弹（程序关着 / 休眠），只补最近这一档，不堆历史
    if (now - due_at).total_seconds() > interval * 60:
        return None

    last_slot = settings.get("rest_remind_last_slot") or ""
    key = "%s#%s#%d" % (now.date().isoformat(), phase, slot)
    if key == last_slot:
        return None
    # 稍后提醒：记的是 "<date>#snoozed#<到期 epoch 分钟>"，
    # 在那之前一律不提醒；过期后允许下一档正常触发。
    if last_slot.startswith(now.date().isoformat() + "#snoozed#"):
        try:
            until_minute = int(last_slot.rsplit("#", 1)[1])
        except (TypeError, ValueError):
            until_minute = 0
        now_minute = int(now.timestamp() // 60)
        if now_minute < until_minute:
            return None

    lines = MORNING_LINES if phase == "morning" else AFTERNOON_LINES
    # 用 key 做随机种子：同一次提醒无论算多少次都拿到同一句
    rng = random.Random(key)
    line = rng.choice(lines)
    tip = rng.choice(TIPS)

    return {
        "id": "rest-" + key,
        "kind": "rest",
        "text": line,
        "sub": tip,
        "remind_at": due_at.strftime("%Y-%m-%d %H:%M"),
        "remind_text": "%02d:%02d" % (due_at.hour, due_at.minute),
        "late": False,
        "slot_key": key,
        "interval": interval,
    }


def rest_card(settings: Dict, now: Optional[datetime] = None) -> List[Dict]:
    """给前端用的列表；没有到期提醒时返回空列表。"""
    card = due_rest_reminder(settings, now)
    return [card] if card else []


def snooze_key(minutes: int = 10, now: Optional[datetime] = None) -> str:
    """「稍后提醒」要存的值：到那个时刻之前都不再提醒。

    用 epoch 分钟而不是可读时间，是因为判断的时候只需要一个整数比较，
    不用再解析字符串。
    """
    now = now or datetime.now()
    until = int(now.timestamp() // 60) + int(minutes)
    return "%s#snoozed#%d" % (now.date().isoformat(), until)


def done_key(settings: Dict, now: Optional[datetime] = None) -> str:
    """「喝过了」要存的值：就是当前这一档的 key，让它不再弹。"""
    now = now or datetime.now()
    card = due_rest_reminder(settings, now)
    return card["slot_key"] if card else ""
