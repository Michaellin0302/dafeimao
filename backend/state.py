"""把 Store 组装成前端要用的 state。

重点：状态必须能区分 loading / ready / empty / failed。
- failed：读不了数据 —— 前端显示重试，而不是「0 条待办」。
- empty：数据读到了，但里面确实没东西 —— 用空态文案，不用失败文案。
"""
from __future__ import annotations

import time
from datetime import date, datetime
from typing import Dict, List, Optional

from core import config, countdown, pet as pet_core, quotes, reminders
from core.store import NOTE_COLORS, NOTE_COLOR_ORDER

from .art import ArtLibrary

# 旧存档的便笺颜色名 → 新粉彩（与 backend/actions.py 保持一致）
LEGACY_NOTE_COLORS = {
    "yellow": "butter",
    "blue": "sky",
    "green": "sage",
    "pink": "blush",
    "purple": "lilac",
}


def normalize_note_color(value) -> str:
    # 不可哈希的值（list/dict）连 `in` 都会抛 TypeError，先挡掉
    if not isinstance(value, str):
        return NOTE_COLOR_ORDER[0]
    if value in NOTE_COLORS:
        return value
    return LEGACY_NOTE_COLORS.get(value, NOTE_COLOR_ORDER[0])

PHASE_LABEL = {
    "morning": "上午",
    "lunch": "午休",
    "midday": "中午",
    "afternoon": "下午",
    "before": "还没上班",
    "after": "下班了",
    "rest": "休息日",
}

# 桌宠可用状态，不再有「饿了 / 困了」这种索取感标签
PET_MOOD_TEXT = {
    "happy": "心情很好",
    "ok": "还不错",
    "sad": "有点安静",
    "sleeping": "睡着了",
}


def iso(value) -> Optional[str]:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _safe_float(value, default: float = 0.0) -> float:
    """存档里的数字字段不可信：字符串 / None / NaN 都不能让整页崩。

    以前 order="abc" 或 updated="oops" 会直接抛 ValueError，
    _state() 整页退化成失败页，用户看到的就是「打不开」。
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    if number != number or number in (float("inf"), float("-inf")):  # NaN / inf
        return float(default)
    return number


def _safe_int(value, default: int = 0) -> int:
    # int(float("inf")) 抛的是 OverflowError，不是 ValueError，必须一起接住
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)
    return number


def _today_mood(value, today: date) -> Dict:
    """今天选过的心情；存档里是别的类型（旧版/手工改坏）就当没选过。

    「此刻心情」是概览页的常驻卡片，这个字段坏掉不能让整页 failed：
    任何非 dict 一律当作「今天还没选」，前端会显示默认的未选状态。
    """
    if not isinstance(value, dict):
        return {}
    if value.get("day") != today.isoformat():
        return {}
    mood = value.get("value")
    # value 也要是字符串；不是就当没选过，避免前端拿到数字/对象
    if not isinstance(mood, str):
        return {}
    return {"day": value.get("day"), "value": mood}


def _safe_str(value, default: str = "") -> str:
    """存档里该是字符串的字段：int / None / dict 都转成安全字符串。"""
    if value is None:
        return default
    if isinstance(value, str):
        return value
    try:
        return str(value)
    except Exception:
        return default


def _as_dict_list(value) -> List[Dict]:
    """把存档里的集合字段收敛成「只含 dict 的 list」。

    todos 被写成 dict、notes 里混进 None / 字符串，都不该让整页崩：
    能用的条目留下，坏的丢掉，剩下的照常显示。
    """
    if isinstance(value, dict):
        # 极少数情况下被写成 {"0": {...}} 这种形状，取出值继续用
        value = list(value.values())
    if not isinstance(value, (list, tuple)):
        return []
    return [item for item in value if isinstance(item, dict)]


def _todo_due_key(todo: Dict) -> str:
    """排序用的截止日：统一成字符串，避免 int 和 str 直接比较抛 TypeError。"""
    due = todo.get("due")
    if not due:
        return "9999"
    return _safe_str(due)


def _quick_note_text(note: Dict) -> str:
    body = _safe_str(note.get("body")).strip()
    head = body.splitlines()[0] if body else ""
    return head[:28]


def _done_today(todos: List[Dict], today: date) -> int:
    """今天完成的待办数：看 done_at 是否落在今天。

    旧存档里 done_at 可能是 0/None/字符串；这些无法归属到今天，按 0 计。
    """
    count = 0
    epoch_today = datetime.combine(today, datetime.min.time()).timestamp()
    for todo in todos:
        if not todo.get("done"):
            continue
        done_at = _safe_float(todo.get("done_at"))
        if done_at >= epoch_today:
            count += 1
    return count


def _safe_due(value) -> Optional[str]:
    """把截止日收敛成「能解析的 ISO 日期字符串」，否则 None。

    due 可能被写成 int（20261206）、日期对象、dict、或垃圾字符串。
    直接把原值交给 due_label / 前端，会让比较和解析到处出错；
    这里只放行两种：date/datetime 对象，以及真能解析的 ISO 字符串。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        date.fromisoformat(text)
    except ValueError:
        return None
    return text


def todo_row(todo: Dict, today: date) -> Dict:
    """一条待办在界面上的样子（列表 / 概览 / 提醒卡共用）。"""
    # due 先归一：只有能解析的 ISO 日期才放行，int / dict / 垃圾串一律当没设
    due = _safe_due(todo.get("due"))
    due_text, due_kind = countdown.due_label(due, today)
    moment = reminders.to_datetime(todo.get("remind_at"))
    priority = _safe_int(todo.get("priority"), 2)
    if priority not in (1, 2, 3):
        priority = 2
    return {
        "id": todo.get("id"),
        "text": _safe_str(todo.get("text")),
        "done": bool(todo.get("done")),
        "priority": priority,
        "due": due,
        "due_text": due_text,
        "due_kind": due_kind,
        "remind_at": todo.get("remind_at"),
        "remind_text": reminders.format_reminder(todo.get("remind_at"), today) if moment else "",
    }


def reminder_card(todo: Dict, now: datetime) -> Dict:
    """右下角提醒卡的数据。文案温和：到点了也只是「这有一件事」。"""
    moment = reminders.to_datetime(todo.get("remind_at"))
    minutes = round((now - moment).total_seconds() / 60) if moment else 0
    if minutes <= 0:
        sub = "到时间了。想做就先做，不想做也可以改个时间。"
    elif minutes < 60:
        sub = f"这是 {minutes} 分钟前的提醒。不着急，按你的节奏来。"
    else:
        sub = f"这是 {minutes // 60} 小时前的提醒。可以稍后，也可以直接关掉。"
    return {
        "id": todo.get("id"),
        "text": todo.get("text", ""),
        "remind_at": todo.get("remind_at"),
        "remind_text": reminders.format_reminder(todo.get("remind_at"), now.date()),
        "late": minutes > 10,
        "sub": sub,
    }


_ART_CACHE: Dict[str, "ArtLibrary"] = {}


def get_art() -> "ArtLibrary":
    """美术清单只读一次；出错也只读一次，不要每个请求都去碰磁盘。"""
    if "lib" not in _ART_CACHE:
        try:
            _ART_CACHE["lib"] = ArtLibrary()
        except Exception as exc:  # 清单坏了也不能让界面挂掉
            lib = ArtLibrary.__new__(ArtLibrary)
            lib.art_root = config.app_root() / "assets" / "art"
            lib.manifest_path = lib.art_root / "manifests" / "art.json"
            lib.status = "invalid"
            lib.error = str(exc)
            lib.data = {}
            _ART_CACHE["lib"] = lib
    return _ART_CACHE["lib"]


def failed_state(error: str, now: Optional[datetime] = None) -> Dict:
    """数据读不出来时给前端的失败态。

    以前的 build() 会把任何 status 强行改成 ready，导致前端「失败 + 重试」
    那一整套 UI 永远不出现；数据真出问题时用户只会看到空列表。
    """
    now = now or datetime.now()
    art = get_art()
    return {
        "status": "failed",
        "error": error or "数据暂时没读出来。",
        "version": config.VERSION,
        "schema": config.SCHEMA_VERSION,
        "now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "today": now.date().isoformat(),
        "notice": "",
        "art": art.summary() if art is not None else {"status": "missing"},
    }


def build(store, status: Optional[str] = None, error: str = "", now: Optional[datetime] = None) -> Dict:
    """组装完整 state。status 只能是 ready / empty / failed；不给就按数据自己判断。"""
    if status == "failed":
        return failed_state(error, now)
    now = now or datetime.now()
    today = now.date()
    art = get_art()
    base: Dict = {
        "status": status,
        "error": error,
        "version": config.VERSION,
        "schema": config.SCHEMA_VERSION,
        "now": now.strftime("%Y-%m-%d %H:%M:%S"),
        "today": today.isoformat(),
        "notice": "",
        "art": art.summary() if art is not None else {"status": "missing"},
    }
    if store is None:
        return base

    settings = store.settings
    st = countdown.compute(now, settings)
    weekday = countdown.WEEKDAY_NAMES[today.weekday()]

    # 结构先收敛：todos 不是 list、notes 里混进 None，都要在组装前挡掉
    todo_items = _as_dict_list(store.todos)
    note_items = _as_dict_list(store.notes)

    todos = sorted(
        todo_items,
        key=lambda t: (bool(t.get("done")), _todo_due_key(t), _safe_float(t.get("order"))),
    )
    todo_rows = [todo_row(t, today) for t in todos]
    open_rows = [r for r in todo_rows if not r["done"]]

    # 便笺按更新时间倒序。updated 可能是字符串 / None / 坏值：
    # 排序键和展示字段都必须先过 _safe_float，否则一条脏数据就让整页 failed。
    def _note_updated(note: Dict) -> float:
        return _safe_float(note.get("updated"))

    notes = sorted(note_items, key=_note_updated, reverse=True)
    note_rows = [
        {
            "id": n.get("id"),
            "title": _safe_str(n.get("title")).strip() or "无标题",
            "body": _safe_str(n.get("body")),
            "preview": _quick_note_text(n),
            "color": normalize_note_color(n.get("color")),
            "updated": _note_updated(n),
            "updated_text": time.strftime("%m-%d %H:%M", time.localtime(_note_updated(n))),
            "chars": len(_safe_str(n.get("body")).strip()),
        }
        for n in notes
    ]

    pet = store.pet
    pet_level, pet_exp, pet_need = pet_core.level_progress(pet.get("exp", 0))
    stats = store.stats(today)
    if not isinstance(stats, dict):
        stats = {}
    quiet = quiet_state(settings, now)

    if status is None:
        onboarding = store.data.get("onboarding") is True
        has_own_note = any(_safe_str(n.get("title")) != "使用小抄" for n in note_items)
        status = "empty" if (onboarding and not open_rows and not has_own_note) else "ready"

    # 安静模式：桌宠主动说话和提醒卡都停，但只暂停、不丢
    due_reminders = [] if quiet["active"] else [
        reminder_card(t, now) for t in reminders.due_todos(todo_items, now)]
    pending = pending_reminder_cards(todo_items, now)
    # 喝水休息提醒：只在工作日的上午/下午、且没开安静时才给。
    # 它不写进待办，所以不需要「pending / 恢复后补齐」那一套。
    try:
        from core import rest_reminder
        rest_cards = [] if quiet["active"] else rest_reminder.rest_card(settings, now)
    except Exception:
        rest_cards = []

    base.update({
        # 数据读到了就是 ready。只有「一条待办、一张自己的便笺都没有」才算空态。
        "status": status if status in ("ready", "empty") else "ready",
        "clock": {
            "phase": st.phase,
            "label": PHASE_LABEL.get(st.phase, ""),
            "title": st.title,
            "clock": st.clock,
            "sub": st.sub,
            "detail": st.detail,
            "progress": round(_safe_float(st.progress, 0.0), 4),
            "work_remaining": _safe_int(st.work_remaining, 0),
            "day_remaining": _safe_int(st.day_remaining, 0),
            "human_day_remaining": countdown.human(st.day_remaining) if st.day_remaining else "",
            "is_workday": bool(st.is_workday),
        },
        "day": f"{weekday} · {today.month:02d}-{today.day:02d}",
        "quote": quotes.daily_quote(today),
        "schedule": countdown.schedule_summary(settings),
        "has_schedule": bool(settings.get("morning_start") and settings.get("afternoon_end")),
        "todos": todo_rows,
        "todos_open": open_rows,
        "notes": note_rows,
        "note_colors": [{"id": key, "hex": value} for key, value in NOTE_COLORS.items()],
        "note_color_order": list(NOTE_COLOR_ORDER),
        "pet": {
            "name": pet.get("name", "团子"),
            "mood": pet_core.mood_text(pet),
            "mood_text": PET_MOOD_TEXT.get(pet_core.mood_key(pet), "还不错"),
            "level": pet_level,
            "exp": pet_exp,
            "need": pet_need,
            "visible": bool(settings.get("pet_visible", True)) and not pet.get("hidden"),
            "pos": settings.get("pet_pos"),
            "skin": pet.get("skin", "cream"),
        },
        "summary": {
            # 今日小结只统计「今天完成的」：按 done_at 落在今天，
            # 不能用 todo.done（那是历史累计，会把上个月完成的也算进今天）。
            "done": _done_today(todo_items, today),
            "pats": _safe_int(stats.get("pats"), 0),
            "note": "今天先到这里，也可以。",
            "opened_before": settings.get("last_summary_day") == today.isoformat(),
        },
        "quiet": quiet,
        "reminders": {
            # due：现在就弹的卡片（安静模式下为空，但不会丢——见 pending）
            "due": due_reminders,
            # pending：已经到点、今天还没处理过的提醒（含安静模式期间攒下的）
            "pending": pending,
            "max_cards": settings.get("reminder_max_cards", 2),
            "quiet_held": len(pending) if quiet["active"] else 0,
            # rest：上班时段的喝水/休息提醒。它是程序给的，不是用户写的待办，
            # 所以单独一条通道，不混进 due 里。安静模式下同样不弹。
            "rest": [] if quiet["active"] else rest_cards,
        },
        "settings": {
            # daily_mood 旧版/手工改过时可能是字符串，直接 .get 会 AttributeError。
            # 不是当天的字典就当今天还没选过。
            "daily_mood": _today_mood(settings.get("daily_mood"), today),
            "theme": settings.get("theme", "system"),
            "font": settings.get("font", "yahei"),
            "always_on_top": bool(settings.get("always_on_top")),
            "start_compact": bool(settings.get("start_compact")),
            "show_seconds": bool(settings.get("show_seconds")),
            "show_progress": bool(settings.get("show_progress")),
            "pet_bubbles": bool(settings.get("pet_bubbles", True)),
            "pet_stay_on_top": bool(settings.get("pet_stay_on_top", True)),
            "rest_remind_enabled": bool(settings.get("rest_remind_enabled", True)),
            "workdays": countdown.safe_workdays(settings.get("workdays")),
            **{key: settings.get(key) for key in (
                "morning_start", "morning_end", "lunch_enabled", "lunch_start",
                "lunch_end", "afternoon_start", "afternoon_end")},
        },
        "data": {
            "path": str(store.path),
            "notice": store.notice,
            "recovered": bool(store.recovered_from_backup),
            "migrated_from": store.migrated_from,
            "save_error": store.last_error,
        },
    })
    return base


def quiet_state(settings: Dict, now: Optional[datetime] = None) -> Dict:
    """安静一会儿：暂停桌宠主动说话 + 提醒卡。"""
    now = now or datetime.now()
    mode = settings.get("quiet_mode", "off") or "off"
    until = _safe_float(settings.get("quiet_until"), 0.0)
    active = mode != "off" and until > now.timestamp()
    if mode != "off" and not active:
        mode = "off"  # 时间到了就自动恢复，不需要用户再点
    minutes = int((until - now.timestamp()) // 60) + (1 if (until - now.timestamp()) % 60 else 0) if active else 0
    if active and mode == "until":
        text = "安静中 · 直到你说恢复"
    elif active:
        text = f"安静中 · 还剩 {max(1, minutes)} 分钟"
    else:
        text = ""
    return {
        "mode": mode,
        "active": active,
        "until": until if active else 0,
        "minutes": max(0, minutes),
        "text": text,
    }


def pending_reminder_cards(todos: List[Dict], now: Optional[datetime] = None) -> List[Dict]:
    """已经到点、还没处理完的提醒。

    安静模式期间前端不弹卡片，但这里一直把它们列出来：
    恢复以后能一次补齐（多条会合并成「有 N 件事到点了」，不逐条爆）。

    已经点过「关闭」的（reminded=True）不再算进来，否则用户关掉的卡片
    会在安静模式里变成「有 1 件事到点了」重新冒出来。
    """
    now = now or datetime.now()
    rows = []
    for todo in todos:
        if todo.get("done") or todo.get("reminded"):
            continue
        moment = reminders.to_datetime(todo.get("remind_at"))
        if not moment or moment > now:
            continue
        rows.append(reminder_card(todo, now))
    rows.sort(key=lambda row: row.get("remind_at") or "")
    return rows
