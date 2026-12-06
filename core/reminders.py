"""待办提醒的解析与到点判断（纯逻辑，方便测试）。

提醒时间存成 ``"YYYY-MM-DD HH:MM"``，精确到分钟；到点后由 App 让桌宠
说话提醒，不响铃。日期支持「今天 / 明天 / 周五 / 11-08 / 2026-12-01」，
时间支持「9:05 / 09:05 / 905 / 9点5分」。
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Dict, List, Optional

from . import countdown

REMIND_FMT = "%Y-%m-%d %H:%M"


def parse_time_text(text: str) -> Optional[time]:
    """把用户输入的时间解析成 time；看不懂返回 None。"""
    raw = (
        str(text or "")
        .strip()
        .replace("：", ":")
        .replace("点", ":")
        .replace("时", ":")
        .replace("分", "")
        .replace(" ", "")
    )
    if not raw:
        return None
    if raw.endswith(":"):
        raw += "00"
    if ":" in raw:
        parts = raw.split(":")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return None
        try:
            hour, minute = int(parts[0]), int(parts[1])
        except ValueError:
            return None
    elif raw.isdigit():
        if len(raw) <= 2:
            hour, minute = int(raw), 0
        elif len(raw) in (3, 4):
            hour, minute = int(raw[:-2]), int(raw[-2:])
        else:
            return None
    else:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return time(hour, minute)


def parse_reminder(date_text: str, time_text: str,
                   today: Optional[date] = None) -> Optional[str]:
    """把「日期 + 时间」解析成提醒字符串。

    两个都留空返回 None；只填一个或格式非法时抛 ValueError（文案可直接展示）。
    """
    date_raw = (date_text or "").strip()
    time_raw = (time_text or "").strip()
    if not date_raw and not time_raw:
        return None
    if not date_raw or not time_raw:
        raise ValueError("提醒要同时填日期和时间，或者都留空")

    base = today or date.today()
    iso = countdown.parse_date_input(date_raw, base)
    if not iso:
        raise ValueError("日期看不懂，可以写 今天 / 明天 / 周五 / 11-08")
    clock = parse_time_text(time_raw)
    if clock is None:
        raise ValueError("时间看不懂，可以写 14:30 / 1430 / 14点30")
    return datetime.combine(date.fromisoformat(iso), clock).strftime(REMIND_FMT)


def parse_optional_reminder(date_text: str, time_text: str,
                            today: Optional[date] = None) -> Optional[str]:
    """提醒是可选的：只填截止日、或都不填，都合法；只填时间默认今天。"""
    date_raw = (date_text or "").strip()
    time_raw = (time_text or "").strip()
    if not time_raw:
        return None
    if not date_raw:
        date_raw = "今天"
    return parse_reminder(date_raw, time_raw, today)


def to_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), REMIND_FMT)
    except (TypeError, ValueError):
        return None


def is_due(todo: Dict, now: Optional[datetime] = None) -> bool:
    """这条待办是否该现在提醒。"""
    if todo.get("done") or todo.get("reminded"):
        return False
    moment = to_datetime(todo.get("remind_at"))
    if moment is None:
        return False
    return (now or datetime.now()) >= moment


def due_todos(todos: List[Dict], now: Optional[datetime] = None) -> List[Dict]:
    """返回所有到点且未提醒的待办，按提醒时间从早到晚排序。"""
    moment = now or datetime.now()
    due = [todo for todo in todos if is_due(todo, moment)]
    due.sort(key=lambda todo: to_datetime(todo.get("remind_at")) or moment)
    return due


def format_reminder(value: Optional[str], today: Optional[date] = None) -> str:
    """列表里显示的短文案：今天 14:30 / 明天 09:00 / 11-04 18:30。"""
    moment = to_datetime(value)
    if moment is None:
        return ""
    base = today or date.today()
    delta = (moment.date() - base).days
    if delta == 0:
        return f"今天 {moment:%H:%M}"
    if delta == 1:
        return f"明天 {moment:%H:%M}"
    if moment.year == base.year:
        return f"{moment:%m-%d %H:%M}"
    return f"{moment:%Y-%m-%d %H:%M}"


def is_late(value: Optional[str], now: Optional[datetime] = None,
            minutes: int = 10) -> bool:
    """提醒时间已经过去超过 minutes 分钟（用于「补提醒」文案）。"""
    moment = to_datetime(value)
    if moment is None:
        return False
    return (now or datetime.now()) - moment > timedelta(minutes=minutes)
