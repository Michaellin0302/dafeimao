"""业务动作：前端能做的每一件事都在这里，最终都落到同一个 Store。

约定：
- 动作返回 {"ok": bool, "message": str, "error": str, ...}，需要刷新界面的返回 "state"
- 不做「保存失败还假装成功」：写盘失败要如实返回 error
- 删除、完成都留一步撤销（前端用 /api/undo）
"""
from __future__ import annotations

import time
import uuid
from datetime import date, datetime, timedelta
from typing import Dict, Optional

from core import config, countdown
from core import pet as pet_core, reminders
from core.store import NOTE_COLOR_ORDER

from . import state as state_builder

# 便笺纸的柔和粉彩（过去的高饱和黄/蓝/绿/粉/紫已弃用，旧值会自动映射）
VALID_NOTE_COLORS = tuple(NOTE_COLOR_ORDER)
LEGACY_NOTE_COLORS = {
    "yellow": "butter",
    "blue": "sky",
    "green": "sage",
    "pink": "blush",
    "purple": "lilac",
}


def normalize_note_color(value: Optional[str]) -> str:
    """旧存档里的颜色名映射到新粉彩；认不出来就用默认。"""
    if value in VALID_NOTE_COLORS:
        return value
    return LEGACY_NOTE_COLORS.get(value or "", VALID_NOTE_COLORS[0])
PRIORITY_VALUES = (1, 2, 3)


class ActionError(Exception):
    """可以直接展示给用户的错误。"""


def _new_id() -> str:
    return uuid.uuid4().hex[:8]


def _as_text(value) -> str:
    """HTTP body / 存档里的值统一收敛成字符串。

    JSON 里 due 可能是 int、text 可能是 null、remind_at 可能是数字，
    直接 .strip() 会抛 AttributeError 让整个接口 500。
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_list(value) -> list:
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


class Actions:
    def __init__(self, store):
        self.store = store

    # ------------------------------------------------------------ 内部
    def _state(self, now: Optional[datetime] = None) -> Dict:
        try:
            return state_builder.build(self.store, now=now)
        except Exception as exc:
            # 数据里混进坏字段时，宁可如实报「读不出来」，也不要假装成 0
            _log_state_error(exc)
            return state_builder.failed_state(
                f"数据读取出错：{type(exc).__name__}。可以打开数据文件夹查看，或从 data.bak 恢复。",
                now=now)

    def _commit(self, now: Optional[datetime] = None) -> Dict:
        saved = self.store.save(force=True)
        result = {"ok": True, "state": self._state(now)}
        if not saved:
            result["ok"] = False
            result["error"] = "数据没能写入本地文件，刚才的改动还在内存里，稍后会再试。"
        return result

    # ------------------------------------------------------------ 待办
    def add_todo(self, text: str = "", due: str = "", remind_date: str = "",
                 remind_time: str = "", priority=2, remind_at: str = "") -> Dict:
        # HTTP body 里的值不可信：int / None / 容器都可能传进来，
        # 直接 .strip() 会抛 AttributeError，整个接口 500。这里统一收敛成字符串。
        # 但非字符串一律当作「没写」：把 0 收敛成 "0" 会凭空多一条
        # 文字是 "0" 的待办，用户看到的是自己没写过的东西。
        if not isinstance(text, str):
            raise ActionError("先写一件要做什么，再点添加。")
        text = text.strip()
        if not text:
            raise ActionError("先写一件要做什么，再点添加。")
        if len(text) > 200:
            text = text[:200]
        due = _as_text(due)
        remind_date = _as_text(remind_date)
        remind_at = _as_text(remind_at)
        remind_time = _as_text(remind_time)
        today = date.today()

        due_iso = None
        if due.strip():
            parsed = countdown.parse_date_input(due, today)
            if not parsed:
                raise ActionError("截止日期没看懂，可以选今天 / 明天，或者用日期选择器。")
            due_iso = parsed

        remind_value = None
        if remind_at.strip():
            moment = reminders.to_datetime(remind_at.strip())
            if moment is None:
                raise ActionError("提醒时间格式不对。")
            remind_value = moment.strftime(reminders.REMIND_FMT)
        elif remind_time.strip():
            # 只填时间、不填日期：今天这个点已经过了，就顺延到明天的同一时间，
            # 而不是直接报错（「不设置就必须合法」的另一面：设置也要尽量能成）。
            try:
                moment = reminders.parse_time_text(remind_time)
            except Exception:
                moment = None
            if moment is None:
                raise ActionError("时间看不懂，可以写 14:30。")
            target = datetime.combine(today, moment)
            if target <= datetime.now():
                target += timedelta(days=1)
            remind_value = target.strftime(reminders.REMIND_FMT)
        # 只设日期、只设时间、都不设，全都合法；只有「设了但已经过去」才提示
        if remind_value and reminders.to_datetime(remind_value) <= datetime.now():
            raise ActionError("这个提醒时间已经过去了，换个晚一点的吧。")

        try:
            priority_value = int(priority)
        except (TypeError, ValueError):
            priority_value = 2
        if priority_value not in PRIORITY_VALUES:
            priority_value = 2

        orders = [float(t.get("order") or 0) for t in self.store.todos]
        todo = {
            "id": _new_id(),
            "text": text,
            "done": False,
            "priority": priority_value,
            "due": due_iso,
            "created": time.time(),
            "done_at": None,
            "order": (min(orders) - 1) if orders else 0,
            "remind_at": remind_value,
            "reminded": False,
            "rewarded": False,
        }
        self.store.todos.append(todo)
        self.store.data["onboarding"] = False
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "写下来了。" if not remind_value else "写下来了，到点再提醒你。"
        result["id"] = todo["id"]
        return result

    def _find_todo(self, todo_id: str) -> Dict:
        for todo in self.store.todos:
            if todo.get("id") == todo_id:
                return todo
        raise ActionError("这条待办已经不在了。")

    def toggle_todo(self, todo_id: str) -> Dict:
        todo = self._find_todo(todo_id)
        todo["done"] = not bool(todo.get("done"))
        todo["done_at"] = time.time() if todo["done"] else None
        if todo["done"]:
            todo["reminded"] = True
            self.store.bump("todos_done")
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "完成了。" if todo["done"] else "又放回未完成。"
        result["undo"] = {"kind": "toggle_todo", "id": todo_id}
        return result

    def delete_todo(self, todo_id: str) -> Dict:
        todo = self._find_todo(todo_id)
        snapshot = dict(todo)
        self.store.todos[:] = [t for t in self.store.todos if t.get("id") != todo_id]
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "删掉了，需要的话可以撤销。"
        result["undo"] = {"kind": "restore_todo", "todo": snapshot}
        return result

    def snooze_reminder(self, todo_id: str, minutes=10) -> Dict:
        todo = self._find_todo(todo_id)
        try:
            minutes = max(1, min(600, int(minutes)))
        except (TypeError, ValueError):
            minutes = 10
        moment = reminders.to_datetime(todo.get("remind_at"))
        base = moment if moment and moment > datetime.now() else datetime.now()
        todo["remind_at"] = (base + timedelta(minutes=minutes)).strftime(reminders.REMIND_FMT)
        todo["reminded"] = False
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = f"好，{minutes} 分钟后再提一次。"
        return result

    def dismiss_reminder(self, todo_id: str) -> Dict:
        """关掉提醒卡：只标记已提醒，不改待办本身。"""
        todo = self._find_todo(todo_id)
        todo["reminded"] = True
        self.store.mark_dirty()
        return self._commit()

    def clear_reminder(self, todo_id: str) -> Dict:
        todo = self._find_todo(todo_id)
        todo["remind_at"] = None
        todo["reminded"] = False
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "这条不再提醒了。"
        return result

    # ------------------------------------------------ 喝水休息提醒
    def rest_ack(self) -> Dict:
        """「喝过了」：把当前这一档记为已完成，今天的这一档不再弹。"""
        from core import rest_reminder

        card = rest_reminder.due_rest_reminder(self.store.settings)
        if card:
            self.store.settings["rest_remind_last_slot"] = card["slot_key"]
            self.store.mark_dirty()
        result = self._commit()
        result["message"] = "好，喝点水，接着来。"
        return result

    def rest_snooze(self, minutes=10) -> Dict:
        """「稍后再说」：接下来几分钟内不提醒，之后允许下一档正常触发。"""
        from core import rest_reminder

        try:
            value = int(minutes)
        except (TypeError, ValueError):
            value = 10
        value = max(1, min(value, 120))
        self.store.settings["rest_remind_last_slot"] = rest_reminder.snooze_key(value)
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = f"好，{value} 分钟后再提一次。"
        return result

    # ------------------------------------------------------------ 便笺
    def add_note(self, title: str = "", body: str = "", color: str = "",
                 quick: bool = False) -> Dict:
        now = time.time()
        note = {
            "id": _new_id(),
            "title": (title or ("随手记" if quick else "新便笺")).strip()[:60] or "新便笺",
            "body": body or "",
            "color": normalize_note_color(color),
            "created": now,
            "updated": now,
            "quick": bool(quick),
        }
        self.store.notes.insert(0, note)
        self.store.data["onboarding"] = False
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "放在这里了。"
        result["selected"] = note["id"]
        return result

    def save_note(self, note_id: str, title: str = "", body: str = "",
                  color: Optional[str] = None) -> Dict:
        for note in self.store.notes:
            if note.get("id") == note_id:
                note["title"] = (title or "").strip()[:60] or "无标题"
                note["body"] = body or ""
                if color:
                    note["color"] = normalize_note_color(color)
                note["updated"] = time.time()
                self.store.mark_dirty()
                result = self._commit()
                result["message"] = "已保存。"
                return result
        raise ActionError("这张便笺已经不在了。")

    def delete_note(self, note_id: str) -> Dict:
        note = next((n for n in self.store.notes if n.get("id") == note_id), None)
        if note is None:
            raise ActionError("这张便笺已经不在了。")
        snapshot = dict(note)
        self.store.notes[:] = [n for n in self.store.notes if n.get("id") != note_id]
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "删掉了，需要的话可以撤销。"
        result["undo"] = {"kind": "restore_note", "note": snapshot}
        return result

    # ------------------------------------------------------------ 桌宠
    def pet_pat(self) -> Dict:
        ok, message = pet_core.pat(self.store.pet)
        if ok:
            self.store.bump("pats")
            self.store.mark_dirty()
            result = self._commit()
            result["message"] = message
        else:
            result = {"ok": False, "error": message, "state": self._state()}
        result["line"] = state_builder_pet_line(self.store.pet)
        result["visible"] = bool(self.store.settings.get("pet_visible", True)) and not self.store.pet.get("hidden")
        return result

    def pet_play(self) -> Dict:
        """陪玩：只是增加反应，不消耗任何「维持生命」的资源。"""
        ok, message = pet_core.play(self.store.pet)
        if not ok:
            raise ActionError(message)
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = message
        result["line"] = pet_core.speech(self.store.pet, "play")
        return result

    def pet_sleep(self) -> Dict:
        message = pet_core.toggle_sleep(self.store.pet)
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = message
        return result

    def pet_hide(self) -> Dict:
        """把桌宠收起来。

        只改 pet_visible 这一个开关。以前这里同时写 settings.pet_visible=False
        和 pet.hidden=True，两个状态互相独立却要一起恢复：用户点一次「收起」，
        之后就算在设置里打开 pet_visible，hidden 仍是 True，猫永远出不来。
        """
        self.store.settings["pet_visible"] = False
        self.store.pet["hidden"] = False   # 统一到一个状态源，避免两处打架
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "团子先收起来了，需要时再叫它出来。"
        return result

    def pet_recover(self) -> Dict:
        self.store.settings["pet_pos"] = None
        self.store.pet["pos"] = None
        self.store.settings["pet_stay_on_top"] = True
        return self.pet_show()

    def set_daily_mood(self, value: str) -> Dict:
        if value not in ("low", "tired", "calm", "relaxed", "happy", ""):
            raise ActionError("没有这个心情选项。")
        from datetime import date
        self.store.settings["daily_mood"] = {"day": date.today().isoformat(), "value": value}
        self.store.mark_dirty()
        return self._commit()

    def pet_show(self) -> Dict:
        self.store.settings["pet_visible"] = True
        self.store.pet["hidden"] = False
        # 睡着状态的旧存档也要能唤醒，否则启动了也是「睡着不动」的样子
        if self.store.pet.get("sleeping"):
            self.store.pet["sleeping"] = False
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "团子回来了。"
        return result

    def pet_move(self, x: int, y: int) -> Dict:
        """记住桌宠位置；屏幕变化后由桌宠窗口自己夹回可见区域。"""
        try:
            pos = {"x": int(x), "y": int(y)}
        except (TypeError, ValueError):
            raise ActionError("位置不对。")
        self.store.settings["pet_pos"] = pos
        self.store.pet["pos"] = pos
        self.store.mark_dirty()
        return {"ok": self.store.save(force=True), "pos": pos}

    def pet_say(self, kind: str = "idle") -> Dict:
        quiet = state_builder.quiet_state(self.store.settings)
        if quiet["active"]:
            return {"ok": True, "line": "", "quiet": True}
        return {"ok": True, "line": state_builder_pet_line(self.store.pet)}

    def pet_state(self) -> Dict:
        pet = self.store.pet
        companion = pet_core.normalize_companion(self.store.settings.get("companion"))
        quiet = state_builder.quiet_state(self.store.settings)
        return {
            "ok": True,
            "name": pet.get("name", "团子"),
            "species": companion["species"],
            "look": companion["looks"].get(companion["species"], ""),
            "size": companion["size"],
            "hidden": bool(pet.get("hidden")) or not self.store.settings.get("pet_visible", True),
            "sleeping": bool(pet.get("sleeping")),
            "mood": state_builder.PET_MOOD_TEXT.get(pet_core.mood_key(pet), "还不错"),
            "skin": pet.get("skin", "cream"),
            "pos": self.store.settings.get("pet_pos") or pet.get("pos"),
            "quiet": quiet,
            "bubbles": bool(self.store.settings.get("pet_bubbles", True)),
            "stay_on_top": bool(self.store.settings.get("pet_stay_on_top", True)),
            "theme": self.store.settings.get("theme", "light"),
            "font": self.store.settings.get("font", "yahei"),
            "line": state_builder_pet_line(pet),
        }

    # ------------------------------------------------------------ 设置
    TIME_KEYS = ("morning_start", "morning_end", "lunch_start", "lunch_end",
                 "afternoon_start", "afternoon_end")
    BOOL_KEYS = ("always_on_top", "start_compact", "pet_visible",
                 "show_seconds", "show_progress", "pet_bubbles", "lunch_enabled",
                 "pet_stay_on_top", "rest_remind_enabled")

    def set_setting(self, key: str, value) -> Dict:
        settings = self.store.settings
        if key in self.TIME_KEYS:
            raw = str(value or "").strip().replace("：", ":")
            try:
                hour, minute = (int(part) for part in raw.split(":"))
                if not (0 <= hour <= 23 and 0 <= minute <= 59):
                    raise ValueError
            except (TypeError, ValueError):
                raise ActionError("时间要用 09:30 这样的格式。")
            # 先拍下修改前的快照，段长要按修改前算
            previous = {}
            for _key in self.TIME_KEYS:
                _v = countdown.settings_times(settings)[_key]
                previous[_key] = _v.hour * 60 + _v.minute

            new_minutes = hour * 60 + minute
            self._check_time_editable(key, new_minutes, previous)
            settings[key] = f"{hour:02d}:{minute:02d}"
            try:
                self._fix_schedule_order(key, previous)
            except Exception:
                # 排不下时把这一项还原，不能留下「一半已改」的脏设置
                old = previous[key]
                settings[key] = f"{old // 60:02d}:{old % 60:02d}"
                raise
        elif key in self.BOOL_KEYS:
            settings[key] = bool(value)
        elif key == "theme":
            if value not in ("system", "light", "dark", "warm", "orange"):
                raise ActionError("没有这套主题。")
            settings[key] = value
        elif key == "font":
            if value in ("lxgw", "xiaolai"):
                value = "kaiti"
            if value not in ("kaiti", "yahei"):
                raise ActionError("没有这个字体。")
            settings[key] = value
        elif key == "workdays":
            days = sorted({int(d) for d in (value or []) if str(d).isdigit() and 1 <= int(d) <= 7})
            if not days:
                raise ActionError("至少留一个工作日。")
            settings[key] = days
        elif key in ("quiet_mode", "quiet"):
            return self.set_quiet(value)
        else:
            raise ActionError(f"不认识的设置项：{key}")
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "已保存。"
        return result

    def _check_time_editable(self, key: str, value: int, previous: Dict[str, int]) -> None:
        """挡住明显不合法的单点修改（例如把上午结束设到上午开始之前）。

        允许「跨天」的写法（下午结束 01:00 表示凌晨），但同一天之内
        起点不能被设到终点之后，否则会算出 23 小时的「上午」。
        """
        blocks = [("morning_start", "morning_end"),
                  ("lunch_start", "lunch_end"),
                  ("afternoon_start", "afternoon_end")]
        for start, end in blocks:
            if key == start:
                limit = previous[end]
                if value >= limit:
                    raise ActionError("开始时间要早于本段结束时间。")
                return
            if key == end:
                limit = previous[start]
                if value <= limit:
                    raise ActionError("结束时间要晚于本段开始时间。")
                return

    def _fix_schedule_order(self, changed_key: str = "", previous: Optional[Dict] = None):
        """保证六段时间不倒序：只把「被改坏的一侧」整体推移，不动用户改的那一段。

        默认向后顺延（用户改的都是起点/结束，后面的时段跟着走最符合直觉）：
            改 morning_end=20:00  -> 午休、下午整体后移到 20:00 之后
            改 morning_start=08:00 -> 上午结束、午休、下午整体前移
        ``previous`` 是修改前的快照，用来保留各段原有长度。
        """
        settings = self.store.settings
        order = ["morning_start", "morning_end", "lunch_start", "lunch_end",
                 "afternoon_start", "afternoon_end"]

        def minutes_of(key: str) -> int:
            value = countdown.settings_times(settings)[key]
            return value.hour * 60 + value.minute

        def set_minutes(key: str, total: int) -> None:
            total = max(0, min(int(total), 24 * 60 - 1))
            settings[key] = f"{total // 60:02d}:{total % 60:02d}"

        if changed_key not in order or previous is None:
            # 没有上下文：兜底按顺序单向修正，只保证不倒序
            for left, right in zip(order, order[1:]):
                times = countdown.settings_times(settings)
                if times[right] < times[left]:
                    settings[right] = countdown.fmt_hm(times[left])
            return

        # 三段各自的长度（按修改前算）。注意午休/下午的起点默认与上一段结束重合，
        # 所以不能用「相邻时间点差」当段长，必须按 起点→终点 来算。
        blocks = [("morning_start", "morning_end"),
                  ("lunch_start", "lunch_end"),
                  ("afternoon_start", "afternoon_end")]
        lengths = [max(1, previous[end] - previous[start]) for start, end in blocks]

        block_of = {}
        for bi, (start, end) in enumerate(blocks):
            block_of[start] = block_of[end] = bi

        bi = block_of[changed_key]

        # 改的是「结束时间」：用户想让这一段更长/更短，后面的时段跟着顺延。
        # 但一天只有 24 小时——顺延会越过午夜时直接告诉用户排不下，
        # 而不是把下午截断成 23:59（那样等于悄悄改了用户没碰的时段长度）。
        if changed_key == blocks[bi][1]:
            projected_end = minutes_of(changed_key)
            for j in range(bi + 1, len(blocks)):
                start, end = blocks[j]
                projected_start = projected_end
                projected_end = projected_start + lengths[j]
            if projected_end > 24 * 60:
                raise ActionError(
                    "这样排会超过 24:00。可以先把午休或下午的时间调短一点。")
            for j in range(bi + 1, len(blocks)):
                start, end = blocks[j]
                set_minutes(start, minutes_of(blocks[j - 1][1]))
                set_minutes(end, minutes_of(start) + lengths[j])
            return

        # 改的是「开始时间」：保持本段长度不变，结束跟着动，后面依次顺延
        set_minutes(blocks[bi][1], minutes_of(blocks[bi][0]) + lengths[bi])
        for j in range(bi + 1, len(blocks)):
            start, end = blocks[j]
            set_minutes(start, minutes_of(blocks[j - 1][1]))
            set_minutes(end, minutes_of(start) + lengths[j])

        # 超出 24:00 时整体往前平移，而不是截断成 23:59
        overflow = minutes_of(order[-1]) - (24 * 60 - 1)
        if overflow > 0:
            for key in order:
                set_minutes(key, minutes_of(key) - overflow)
            underflow = -min(minutes_of(key) for key in order)
            if underflow > 0:
                for key in order:
                    set_minutes(key, minutes_of(key) + underflow)

    def set_workdays(self, day: int, active: bool) -> Dict:
        settings = self.store.settings
        # workdays 可能被存档写坏（"mon" / 123 / True），先收敛成 1..7 的整数
        days = set(countdown.safe_workdays(settings.get("workdays")))
        try:
            day = int(day)
        except (TypeError, ValueError):
            raise ActionError("没有这个星期几。")
        if not 1 <= day <= 7:
            raise ActionError("没有这个星期几。")
        if active:
            days.add(day)
        else:
            days.discard(day)
        if not days:
            raise ActionError("至少要留一个工作日。")
        settings["workdays"] = sorted(days)
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "已保存。"
        return result

    # ------------------------------------------------------------ 安静一会儿
    def set_quiet(self, mode: str, minutes: int = 0) -> Dict:
        settings = self.store.settings
        now = datetime.now().timestamp()
        if mode in ("off", "resume", False):
            settings["quiet_mode"] = "off"
            settings["quiet_until"] = 0
            message = "好了，恢复提醒。"
        elif mode in ("until", True):
            settings["quiet_mode"] = "until"
            settings["quiet_until"] = 253402300799  # 9999-12-31，等人手动恢复
            message = "安静中，直到你说恢复。"
        else:
            try:
                minutes = int(minutes)
            except (TypeError, ValueError):
                minutes = 30
            minutes = max(5, min(600, minutes))
            settings["quiet_mode"] = f"{minutes}m"
            settings["quiet_until"] = now + minutes * 60
            message = f"好，安静 {minutes} 分钟。"
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = message
        return result

    # ------------------------------------------------------------ 今日小结
    def mark_summary_opened(self) -> Dict:
        self.store.settings["last_summary_day"] = date.today().isoformat()
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = ""
        return result

    # ------------------------------------------------------------ 撤销
    def undo(self, payload: Dict) -> Dict:
        kind = (payload or {}).get("kind")
        if kind == "restore_todo":
            todo = payload.get("todo") or {}
            if not todo.get("id"):
                raise ActionError("没找到要恢复的待办。")
            if any(t.get("id") == todo["id"] for t in self.store.todos):
                return {"ok": True, "message": "已经在了。", "state": self._state()}
            self.store.todos.append(todo)
        elif kind == "restore_note":
            note = payload.get("note") or {}
            if not note.get("id"):
                raise ActionError("没找到要恢复的便笺。")
            if any(n.get("id") == note["id"] for n in self.store.notes):
                return {"ok": True, "message": "已经在了。", "state": self._state()}
            self.store.notes.insert(0, note)
        elif kind == "toggle_todo":
            todo = self._find_todo(payload.get("id"))
            todo["done"] = not bool(todo.get("done"))
            todo["done_at"] = None if not todo["done"] else todo.get("done_at")
        else:
            raise ActionError("这一步没法撤销。")
        self.store.mark_dirty()
        result = self._commit()
        result["message"] = "已撤销。"
        return result

    # ------------------------------------------------------------ 只读
    def state(self) -> Dict:
        return self._state()

    def info(self) -> Dict:
        return {
            "ok": True,
            "version": config.VERSION,
            "schema": config.SCHEMA_VERSION,
            "data_path": str(self.store.path),
            "data_dir": str(self.store.path.parent),
            "asset_root": str(config.app_root()),
        }

    def open_data_folder(self) -> Dict:
        if __import__("os").name == "nt":
            try:
                __import__("os").startfile(str(self.store.path.parent))
                return {"ok": True}
            except Exception as exc:
                raise ActionError(f"打不开文件夹：{exc}")
        return {"ok": False, "error": "只有 Windows 支持这一项。"}


def _log_state_error(exc: Exception) -> None:
    try:
        from core.config import log_file
        import traceback

        with open(log_file(), "a", encoding="utf-8") as handle:
            handle.write("\n--- state build error ---\n")
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=handle)
    except Exception:
        pass


def state_builder_pet_line(pet: Dict) -> str:
    """桌宠主动说的话：自给自足，不喊饿、不制造内疚。"""
    return pet_core.speech(pet, "idle")
