"""下班倒计时的全部计算逻辑（不依赖界面，方便测试）。

时间模型：
    上午上班 morning_start  →  上午下班 morning_end
    午休     lunch_start    →  午休结束 lunch_end
    下午上班 afternoon_start →  下午下班 afternoon_end

午休和上下午之间的空档都算休息，不计入有效工作时间。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Dict, Optional, Tuple

WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

DEFAULT_BLOCKS = {
    "morning_start": "09:00",
    "morning_end": "12:00",
    "lunch_start": "12:00",
    "lunch_end": "13:30",
    "afternoon_start": "13:30",
    "afternoon_end": "18:00",
}


# ----------------------------------------------------------------- 格式化
def parse_hm(text: str, fallback: time) -> time:
    try:
        raw = str(text).strip().replace("：", ":").replace(".", ":")
        hour, minute = raw.split(":")
        hour, minute = int(hour), int(minute)
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
        return time(hour, minute)
    except Exception:
        return fallback


def fmt_hm(value: time) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def fmt_hms(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def human(seconds: float) -> str:
    """把秒数说成人话：3 小时 24 分 / 12 分钟 / 45 秒。"""
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} 秒"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} 分钟"
    hours, minutes = divmod(minutes, 60)
    if minutes == 0:
        return f"{hours} 小时"
    return f"{hours} 小时 {minutes} 分"


def day_label(value: date) -> str:
    return f"{WEEKDAY_NAMES[value.weekday()]} {value.month:02d}-{value.day:02d}"


# ----------------------------------------------------------------- 时间设置
def settings_times(settings: Dict) -> Dict[str, time]:
    """把设置里的六个时间字段解析成 time 对象，非法值自动回退。"""
    defaults = DEFAULT_BLOCKS
    return {
        "morning_start": parse_hm(settings.get("morning_start", defaults["morning_start"]), time(9, 0)),
        "morning_end": parse_hm(settings.get("morning_end", defaults["morning_end"]), time(12, 0)),
        "lunch_start": parse_hm(settings.get("lunch_start", defaults["lunch_start"]), time(12, 0)),
        "lunch_end": parse_hm(settings.get("lunch_end", defaults["lunch_end"]), time(13, 30)),
        "afternoon_start": parse_hm(
            settings.get("afternoon_start", defaults["afternoon_start"]), time(13, 30)
        ),
        "afternoon_end": parse_hm(settings.get("afternoon_end", defaults["afternoon_end"]), time(18, 0)),
    }


def schedule_summary(settings: Dict, short: bool = False) -> str:
    times = settings_times(settings)
    morning = f"上午 {fmt_hm(times['morning_start'])}-{fmt_hm(times['morning_end'])}"
    afternoon = f"下午 {fmt_hm(times['afternoon_start'])}-{fmt_hm(times['afternoon_end'])}"
    if short:
        return f"{fmt_hm(times['morning_start'])}-{fmt_hm(times['afternoon_end'])}"
    if settings.get("lunch_enabled", True):
        lunch = f"午休 {fmt_hm(times['lunch_start'])}-{fmt_hm(times['lunch_end'])}"
        return f"{morning} · {lunch} · {afternoon}"
    return f"{morning} · {afternoon}"


# ----------------------------------------------------------------- 工作日
DEFAULT_WORKDAYS = (1, 2, 3, 4, 5)


def safe_workdays(value):
    """workdays 必须是 1..7 的整数集合。

    存档被写成 "mon" / 123 / True 时，`day.isoweekday() in workdays`
    会抛 TypeError（int 不能 `in` str）或把 bool 当成星期几，整页 build 就挂了。
    认不出来就退回默认工作日，而不是让用户打不开。
    """
    if not isinstance(value, (list, tuple, set)):
        return list(DEFAULT_WORKDAYS)
    days = set()
    for item in value:
        if isinstance(item, bool):
            continue                    # True 会被当成 1，属于脏数据
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if 1 <= number <= 7:
            days.add(number)
    return sorted(days) if days else list(DEFAULT_WORKDAYS)


def safe_overrides(value):
    """overrides 必须是 {日期字符串: "work"/"off"}；其余形状一律当没有。"""
    if not isinstance(value, dict):
        return {}
    return {key: item for key, item in value.items()
            if isinstance(key, str) and item in ("work", "off")}


def is_workday(day: date, settings: Dict) -> bool:
    override = safe_overrides(settings.get("overrides")).get(day.isoformat())
    if override == "off":
        return False
    if override == "work":
        return True
    workdays = safe_workdays(settings.get("workdays"))
    return day.isoweekday() in workdays


def day_times(now: datetime, settings: Dict) -> Dict[str, datetime]:
    times = settings_times(settings)
    values = {
        "morning_start": datetime.combine(now.date(), times["morning_start"]),
        "morning_end": datetime.combine(now.date(), times["morning_end"]),
        "lunch_start": datetime.combine(now.date(), times["lunch_start"]),
        "lunch_end": datetime.combine(now.date(), times["lunch_end"]),
        "afternoon_start": datetime.combine(now.date(), times["afternoon_start"]),
        "afternoon_end": datetime.combine(now.date(), times["afternoon_end"]),
    }
    if values["morning_end"] <= values["morning_start"]:
        values["morning_end"] += timedelta(days=1)
    if values["lunch_end"] <= values["lunch_start"]:
        values["lunch_end"] += timedelta(days=1)
    if values["afternoon_end"] <= values["afternoon_start"]:
        values["afternoon_end"] += timedelta(days=1)
    return values


def next_work_start(now: datetime, settings: Dict) -> datetime:
    for offset in range(0, 15):
        day = now.date() + timedelta(days=offset)
        if not is_workday(day, settings):
            continue
        start = datetime.combine(day, settings_times(settings)["morning_start"])
        if start > now:
            return start
    return now + timedelta(days=1)


# ----------------------------------------------------------------- 状态
@dataclass
class ClockState:
    phase: str            # rest / before / morning / lunch / midday / afternoon / after
    title: str
    clock: str
    sub: str
    progress: float
    target: Optional[datetime]
    remaining: int        # 距离当前阶段结束的秒数
    accent: str = ""
    is_workday: bool = True
    detail: str = ""
    day_remaining: int = 0     # 距离今天下班的秒数（提醒用）
    work_remaining: int = 0    # 剩余有效工作时间


def _work_total(blocks: Dict[str, datetime]) -> float:
    morning = (blocks["morning_end"] - blocks["morning_start"]).total_seconds()
    afternoon = (blocks["afternoon_end"] - blocks["afternoon_start"]).total_seconds()
    return max(1.0, morning + afternoon)


def _work_done(now: datetime, blocks: Dict[str, datetime]) -> float:
    done = 0.0
    if now > blocks["morning_start"]:
        done += max(0.0, (min(now, blocks["morning_end"]) - blocks["morning_start"]).total_seconds())
    if now > blocks["afternoon_start"]:
        done += max(0.0, (min(now, blocks["afternoon_end"]) - blocks["afternoon_start"]).total_seconds())
    return done


def compute(now: datetime, settings: Dict) -> ClockState:
    from . import theme

    if not is_workday(now.date(), settings):
        target = next_work_start(now, settings)
        gap = max(0.0, (target - now).total_seconds())
        return ClockState(
            phase="rest",
            title="今天休息",
            clock="好好休息",
            sub=f"下次上班 {day_label(target.date())} {target:%H:%M} · 还有 {human(gap)}",
            progress=0.0,
            target=target,
            remaining=int(gap),
            accent=theme.GREEN,
            is_workday=False,
            detail="不用上班的日子，想干嘛就干嘛。",
        )

    blocks = day_times(now, settings)
    times = settings_times(settings)
    total = _work_total(blocks)
    done = min(total, _work_done(now, blocks))
    progress = max(0.0, min(1.0, done / total))
    work_remaining = int(max(0.0, total - done))
    day_remaining = int(max(0.0, (blocks["afternoon_end"] - now).total_seconds()))
    lunch_on = bool(settings.get("lunch_enabled", True))

    # 还没上班
    if now < blocks["morning_start"]:
        gap = (blocks["morning_start"] - now).total_seconds()
        return ClockState(
            phase="before",
            title="还没到上班时间",
            clock=fmt_hms(gap),
            sub=f"上午 {fmt_hm(times['morning_start'])} 上班 · "
                f"下午 {fmt_hm(times['afternoon_start'])}-{fmt_hm(times['afternoon_end'])}",
            progress=0.0,
            target=blocks["morning_start"],
            remaining=int(gap),
            accent=theme.PURPLE,
            detail=f"距上班还有 {human(gap)}。",
            day_remaining=day_remaining,
            work_remaining=work_remaining,
        )

    # 上午
    if now < blocks["morning_end"]:
        gap = (blocks["morning_end"] - now).total_seconds()
        lunch_text = (
            f"午休 {fmt_hm(times['lunch_start'])}-{fmt_hm(times['lunch_end'])}"
            if lunch_on
            else f"下午 {fmt_hm(times['afternoon_start'])} 继续"
        )
        return ClockState(
            phase="morning",
            title="上午工作中",
            clock=fmt_hms(gap),
            sub=f"{lunch_text} · 距离下班 {human(day_remaining)}",
            progress=progress,
            target=blocks["morning_end"],
            remaining=int(gap),
            accent=theme.ACCENT,
            detail=f"上午 {fmt_hm(times['morning_start'])}-{fmt_hm(times['morning_end'])}。",
            day_remaining=day_remaining,
            work_remaining=work_remaining,
        )

    # 午休
    if lunch_on and blocks["lunch_start"] <= now < blocks["lunch_end"]:
        gap = (blocks["lunch_end"] - now).total_seconds()
        return ClockState(
            phase="lunch",
            title="午休中",
            clock=fmt_hms(gap),
            sub=f"{fmt_hm(times['lunch_start'])}-{fmt_hm(times['lunch_end'])} 休息一下，"
                f"下午 {fmt_hm(times['afternoon_start'])} 上班",
            progress=progress,
            target=blocks["lunch_end"],
            remaining=int(gap),
            accent=theme.AMBER,
            detail=f"午休还剩 {human(gap)}，下午 {fmt_hm(times['afternoon_end'])} 下班。",
            day_remaining=day_remaining,
            work_remaining=work_remaining,
        )

    # 午休前/后的空档，或没有午休时的中午
    if now < blocks["afternoon_start"]:
        gap = (blocks["afternoon_start"] - now).total_seconds()
        return ClockState(
            phase="midday",
            title="中午休息",
            clock=fmt_hms(gap),
            sub=f"下午 {fmt_hm(times['afternoon_start'])} 上班，"
                f"{fmt_hm(times['afternoon_end'])} 下班",
            progress=progress,
            target=blocks["afternoon_start"],
            remaining=int(gap),
            accent=theme.AMBER,
            detail=f"下午上班还有 {human(gap)}。",
            day_remaining=day_remaining,
            work_remaining=work_remaining,
        )

    # 下午
    if now < blocks["afternoon_end"]:
        gap = (blocks["afternoon_end"] - now).total_seconds()
        return ClockState(
            phase="afternoon",
            title="距离下班",
            clock=fmt_hms(gap),
            sub=f"下午 {fmt_hm(times['afternoon_start'])}-{fmt_hm(times['afternoon_end'])} · "
                f"距离下班 {human(day_remaining)}",
            progress=progress,
            target=blocks["afternoon_end"],
            remaining=int(gap),
            accent=theme.ACCENT,
            detail=f"今天已完成 {progress * 100:.0f}%，距离下班 {human(day_remaining)}。",
            day_remaining=day_remaining,
            work_remaining=work_remaining,
        )

    # 已经下班
    overtime = (now - blocks["afternoon_end"]).total_seconds()
    return ClockState(
        phase="after",
        title="已经下班啦",
        clock=f"+{fmt_hms(overtime)}",
        sub="今天辛苦了，早点回去休息",
        progress=1.0,
        target=blocks["afternoon_end"],
        remaining=0,
        accent=theme.GREEN,
        detail=f"加班 {human(overtime)}。要不明天再做？",
        day_remaining=0,
        work_remaining=0,
    )


def next_reminder(remaining: int, thresholds, fired, window_seconds: int = 180) -> Optional[int]:
    """返回应该触发的提醒分钟数。

    只认「刚刚跨过」的那个档位：remaining 590 秒对应 10 分钟档，
    已经提醒过就不再往更早的档位补提醒。
    """
    candidates = sorted(
        m for m in thresholds if m * 60 - window_seconds < remaining <= m * 60
    )
    if not candidates:
        return None
    minute = candidates[0]
    if minute in fired:
        return None
    return minute


def parse_date_input(text: str, today: date) -> Optional[str]:
    """把「今天 / 明天 / 周五 / 11-08 / 2026-11-08」解析成 ISO 日期。"""
    raw = (text or "").strip()
    if not raw:
        return None
    low = raw.lower()
    if low in ("今天", "today", "今日"):
        return today.isoformat()
    if low in ("明天", "tomorrow", "明日"):
        return (today + timedelta(days=1)).isoformat()
    if low in ("后天",):
        return (today + timedelta(days=2)).isoformat()
    for index, name in enumerate(WEEKDAY_NAMES):
        if name in raw or raw in name:
            delta = (index + 1) - today.isoweekday()
            if delta <= 0:
                delta += 7
            return (today + timedelta(days=delta)).isoformat()
    cleaned = raw.replace("/", "-").replace(".", "-")
    if cleaned.count("-") == 2:
        try:
            year, month, day = (int(part) for part in cleaned.split("-"))
            return date(year, month, day).isoformat()
        except ValueError:
            pass
    if cleaned.count("-") == 1:
        try:
            month, day = (int(part) for part in cleaned.split("-"))
            return date(today.year, month, day).isoformat()
        except ValueError:
            pass
    if cleaned.isdigit():
        if len(cleaned) == 8:
            try:
                return date(int(cleaned[:4]), int(cleaned[4:6]), int(cleaned[6:])).isoformat()
            except ValueError:
                pass
        if len(cleaned) <= 2:
            try:
                return today.replace(day=int(cleaned)).isoformat()
            except ValueError:
                pass
    return None


def due_label(iso: Optional[str], today: date) -> Tuple[str, str]:
    """返回 (显示文本, 语义)。语义: none / today / tomorrow / overdue / future

    存档里的 due 可能是旧格式或手工改坏的非字符串，fromisoformat 遇到
    int/dict 抛的是 TypeError 而不是 ValueError，这里一并兜住。
    """
    if not iso or not isinstance(iso, str):
        return "", "none"
    try:
        due = date.fromisoformat(iso)
    except (ValueError, TypeError):
        return "", "none"
    delta = (due - today).days
    if delta < 0:
        return f"逾期 {abs(delta)} 天", "overdue"
    if delta == 0:
        return "今天", "today"
    if delta == 1:
        return "明天", "tomorrow"
    if delta <= 7:
        return f"{WEEKDAY_NAMES[due.weekday()]}", "future"
    return f"{due.month:02d}-{due.day:02d}", "future"
