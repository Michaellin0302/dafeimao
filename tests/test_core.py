"""纯逻辑回归测试：作息顺序、提醒解析、数据迁移、桌宠恢复。

不需要窗口，也不需要 WebView2。

2.1 起「小世界」（农场 / 鱼塘 / 金币 / 喂食）已经下线，
这里额外守住「旧存档迁移时只清小世界、不碰用户数据」这条线。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 任何测试都写临时目录，绝不碰用户真实存档
os.environ.setdefault("DAIFEIMAO_HOME", tempfile.mkdtemp(prefix="dfm-test-"))

from core import countdown, pet as pet_core, reminders  # noqa: E402
from core.store import Store  # noqa: E402
from backend.actions import Actions, ActionError  # noqa: E402
from backend import state as state_builder  # noqa: E402

SKIP_DIRS = {"vendor", "__pycache__", "node_modules", "data"}


def make_actions() -> tuple[Store, Actions]:
    path = Path(tempfile.mkdtemp(prefix="dfm-store-")) / "data.json"
    store = Store(path)
    return store, Actions(store)


class WorldRemovalTests(unittest.TestCase):
    """小世界下线后，数据层和动作层都不能再暴露农场 / 鱼塘。"""

    def test_store_has_no_farm_or_fish(self):
        store, _ = make_actions()
        self.assertFalse(hasattr(store, "farm"))
        self.assertFalse(hasattr(store, "fish"))
        self.assertNotIn("farm", store.data)
        self.assertNotIn("fish", store.data)

    def test_state_has_no_farm_or_fish(self):
        store, actions = make_actions()
        state = actions.state()
        self.assertNotIn("farm", state)
        self.assertNotIn("fish", state)

    def test_world_actions_are_gone(self):
        _, actions = make_actions()
        for name in ("farm_plant", "farm_plant_all", "farm_water", "farm_harvest",
                     "farm_buy_seed", "farm_sell", "farm_sell_all", "farm_buy_plot",
                     "fish_cast", "fish_buy_bait", "fish_sell", "fish_sell_all",
                     "fish_release", "fish_tank_add", "fish_tank_remove",
                     "pet_feed", "pet_buy_treat", "overtime_seed"):
            self.assertFalse(hasattr(actions, name), f"{name} 应该已经删掉")

    def test_toggle_todo_no_longer_pays_coins(self):
        store, actions = make_actions()
        todo_id = actions.add_todo("测试待办")["id"]
        for _ in range(6):
            actions.toggle_todo(todo_id)
        # 以前这里会给金币；现在只剩统计，不该凭空长出 farm 字段。
        # 6 次 toggle = 完成 3 次（3/1），统计本来就是按完成次数累计的。
        self.assertNotIn("farm", store.data)
        self.assertEqual(store.stats().get("todos_done"), 3)

    def test_summary_has_no_harvest(self):
        _, actions = make_actions()
        summary = actions.state()["summary"]
        self.assertNotIn("harvest", summary)
        self.assertNotIn("feeds", summary)
        self.assertEqual(sorted(summary), ["done", "note", "opened_before", "pats"])


class MigrationTests(unittest.TestCase):
    """旧存档迁移：只清小世界，便笺 / 待办 / 桌宠进度 / 设置必须完整保留。"""

    def _legacy_file(self) -> Path:
        path = Path(tempfile.mkdtemp(prefix="dfm-legacy-")) / "data.json"
        path.write_text(json.dumps({
            "version": 2,
            "schema": 3,
            "settings": {"work_start": "09:00", "work_end": "18:00", "theme": "warm"},
            "notes": [{"id": "n1", "title": "旧便笺", "body": "别丢", "color": "yellow",
                       "created": 1, "updated": 2}],
            "todos": [{"id": "t1", "text": "交周报", "done": False, "priority": 2,
                       "created": 1, "order": 0}],
            "farm": {"coins": 88, "plots": [None] * 6, "seeds": {"carrot": 3},
                     "inventory": {"carrot": 2}, "harvested": 9, "showcase": ["mouse_carrot"]},
            "fish": {"bait": 4, "tank": ["crucian"], "inventory": {"crucian": 2}},
            "crab_seen": True,
            "pet": {"name": "团子", "exp": 88.0, "mood": 70.0, "energy": 66.0,
                    "hunger": 12.0, "treats": {"fish": 2},
                    "owned_furniture": ["coffee"], "active_furniture": ["coffee"],
                    "last_furniture": 5, "last_feed_at": 9, "last_feed_line": "谢谢"},
        }, ensure_ascii=False), encoding="utf-8")
        return path

    def test_world_fields_dropped_but_user_data_kept(self):
        path = self._legacy_file()
        store = Store(path)
        store.save()

        disk = json.loads(path.read_text(encoding="utf-8"))
        for key in ("farm", "fish", "crab_seen"):
            self.assertNotIn(key, disk)
        for key in ("hunger", "treats", "owned_furniture", "active_furniture",
                    "last_furniture", "last_feed_at", "last_feed_line"):
            self.assertNotIn(key, disk["pet"])

        # 用户数据一个都不能少
        self.assertEqual([n["title"] for n in disk["notes"]], ["旧便笺"])
        self.assertEqual([n["body"] for n in disk["notes"]], ["别丢"])
        self.assertEqual([t["text"] for t in disk["todos"]], ["交周报"])
        self.assertEqual(disk["pet"]["exp"], 88.0)
        self.assertEqual(disk["pet"]["name"], "团子")
        self.assertEqual(disk["settings"]["theme"], "warm")

    def test_migration_persists_once(self):
        path = self._legacy_file()
        folder = path.parent
        store = Store(path)
        store.save()
        self.assertEqual(store.migrated_from, 3)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["schema"], 4)

        # 再开两次：不该重复迁移，也不该堆出多个 pre-v4 备份
        for _ in range(2):
            Store(path).save()
        backups = list(folder.glob("data.pre-v4-*.json"))
        self.assertEqual(len(backups), 1, backups)

    def test_old_schema_label_does_not_re_migrate(self):
        path = self._legacy_file()
        Store(path).save()
        again = Store(path)
        self.assertEqual(again.migrated_from, 0)

    def test_stale_world_fields_with_new_schema_are_cleaned(self):
        """手工改过 schema 的存档：结构上也不允许残留农场字段。"""
        folder = Path(tempfile.mkdtemp(prefix="dfm-stale-"))
        path = folder / "data.json"
        path.write_text(json.dumps({
            "schema": 4,
            "notes": [], "todos": [],
            "farm": {"coins": 1},
            "pet": {"hunger": 3.0},
        }, ensure_ascii=False), encoding="utf-8")
        store = Store(path)
        self.assertNotIn("farm", store.data)
        self.assertNotIn("hunger", store.pet)
        self.assertTrue(store.dirty, "清理过结构就应该标脏，否则下次启动又冒出来")

    def test_backup_is_previous_version(self):
        path = Path(tempfile.mkdtemp(prefix="dfm-bak-")) / "data.json"
        store = Store(path)
        store.notes[0]["title"] = "第一版"
        store.mark_dirty()
        store.save(force=True)
        store.notes[0]["title"] = "第二版"
        store.mark_dirty()
        store.save(force=True)
        self.assertEqual(Store(path.with_suffix(".bak")).notes[0]["title"], "第一版")


class PetTests(unittest.TestCase):
    """没有喂食之后，桌宠必须能自己从旧存档的低数值里缓过来。"""

    def test_mood_key_without_hunger(self):
        # 旧存档迁移后没有 hunger 字段，不能因此抛异常或永远「在打盹」
        for mood in (10.0, 50.0, 90.0):
            self.assertIn(pet_core.mood_key({"mood": mood, "energy": 66.0}), ("sad", "ok", "happy"))
        self.assertEqual(pet_core.mood_key({"sleeping": True}), "sleeping")

    def test_low_values_recover_to_floor(self):
        pet = {"mood": 14.0, "energy": 11.0, "last_tick": time.time() - 3600, "sleeping": False}
        pet_core.decay(pet)
        self.assertGreaterEqual(pet["mood"], 45.0)
        self.assertGreaterEqual(pet["energy"], 30.0)
        self.assertNotEqual(pet_core.mood_text(pet), "有点安静")

    def test_good_mood_is_not_clobbered(self):
        pet = {"mood": 95.0, "energy": 90.0, "last_tick": time.time() - 3600, "sleeping": False}
        pet_core.decay(pet)
        self.assertGreater(pet["mood"], 90.0)

    def test_sleep_restores_energy(self):
        pet = {"mood": 60.0, "energy": 40.0, "last_tick": time.time() - 3600, "sleeping": True}
        pet_core.decay(pet)
        self.assertGreater(pet["energy"], 40.0)

    def test_never_drops_below_floor(self):
        pet = {"mood": 70.0, "energy": 60.0, "last_tick": time.time(), "sleeping": False}
        for _ in range(200):
            pet["last_tick"] = time.time() - 10 * 3600
            pet_core.decay(pet)
        self.assertGreaterEqual(pet["mood"], 45.0)
        self.assertGreaterEqual(pet["energy"], 30.0)

    def test_pat_and_play_still_work(self):
        pet = {"name": "团子", "mood": 60.0, "energy": 60.0, "exp": 0.0}
        ok, message = pet_core.pat(pet)
        self.assertTrue(ok)
        self.assertIn("团子", message)
        self.assertGreater(pet["exp"], 0)
        ok, _ = pet_core.play(pet)
        self.assertTrue(ok)


class DirtyArchiveTests(unittest.TestCase):
    """存档脏了也不能整页崩。

    要求不只是「不崩」，而是「能修的修好、能显示的要显示出来」：
    status 必须是 ready / empty，且便笺 / 待办条数不能因为一个坏字段就归零。
    """

    def _state_with(self, mutator):
        store, actions = make_actions()
        mutator(store)
        return actions.state()

    def test_bad_todo_order_does_not_break_state(self):
        for bad in ("abc", None, float("nan"), float("inf")):
            store, actions = make_actions()
            before_notes = len(store.notes)
            store.data["todos"].append({
                "id": "x", "text": "脏", "done": False, "priority": 2,
                "created": 1, "order": bad, "due": None,
            })
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"), f"order={bad!r} 让整页崩了")
            self.assertIn("clock", state)
            self.assertEqual(len(state["todos"]), 1, f"order={bad!r} 把待办丢了")
            self.assertEqual(len(state["notes"]), before_notes, f"order={bad!r} 把便笺丢了")

    def test_mixed_int_and_str_due_does_not_crash_sort(self):
        """int 和 str 混在一起排序会抛 TypeError：必须收敛成同一种类型。"""
        state = self._state_with(lambda s: s.data["todos"].extend([
            {"id": "a", "text": "整数截止日", "done": False, "priority": 2,
             "created": 1, "order": 0, "due": 20261206},
            {"id": "b", "text": "字符串截止日", "done": False, "priority": 2,
             "created": 1, "order": 1, "due": "2026-12-07"},
        ]))
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertIn("clock", state)
        self.assertEqual(len(state["todos"]), 2, "两条待办都必须显示出来")

    def test_dirty_due_degrades_to_no_due(self):
        """due 是 int / dict / 垃圾字符串时，只能当成「没设截止日」，不能崩。"""
        state = self._state_with(lambda s: s.data["todos"].extend([
            {"id": "a", "text": "int", "done": False, "priority": 2,
             "created": 1, "order": 0, "due": 20261206},
            {"id": "b", "text": "dict", "done": False, "priority": 2,
             "created": 1, "order": 1, "due": {"d": 1}},
            {"id": "c", "text": "垃圾串", "done": False, "priority": 2,
             "created": 1, "order": 2, "due": "not-a-date"},
            {"id": "d", "text": "bool", "done": False, "priority": 2,
             "created": 1, "order": 3, "due": True},
        ]))
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertEqual(len(state["todos"]), 4, "四条待办都要显示出来")
        for row in state["todos"]:
            self.assertIsNone(row["due"], f"{row['text']} 的脏 due 应归一成 None")
            self.assertEqual(row["due_text"], "")

    def test_valid_due_still_renders(self):
        """归一逻辑不能把正常的截止日期也吃掉。"""
        store, actions = make_actions()
        actions.add_todo("明天交", due="明天")
        row = actions.state()["todos"][0]
        self.assertIsNotNone(row["due"])
        self.assertEqual(row["due_kind"], "tomorrow")
        self.assertEqual(row["due_text"], "明天")

    def test_safe_due_accepts_date_objects(self):
        from backend.state import _safe_due
        from datetime import date as _date, datetime as _dt
        self.assertEqual(_safe_due(_date(2026, 12, 7)), "2026-12-07")
        self.assertEqual(_safe_due(_dt(2026, 12, 7, 9, 30)), "2026-12-07")
        self.assertEqual(_safe_due(" 2026-12-07 "), "2026-12-07")
        for bad in (20261206, {"a": 1}, "abc", "", None, True):
            self.assertIsNone(_safe_due(bad), f"{bad!r} 应该归一成 None")

    def test_bad_note_updated_does_not_break_state(self):
        for bad in ("oops", None, float("nan"), float("inf")):
            store, actions = make_actions()
            before_notes = len(store.notes)
            store.notes[0]["updated"] = bad
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"), f"updated={bad!r} 让整页崩了")
            self.assertIn("clock", state)
            self.assertEqual(len(state["notes"]), before_notes, f"updated={bad!r} 把便笺丢了")

    def test_bad_priority_and_done_at_fall_back(self):
        state = self._state_with(lambda s: s.data["todos"].append({
            "id": "x", "text": "脏", "done": True, "done_at": "yesterday",
            "priority": "high", "created": 1, "order": 0, "due": None,
        }))
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertEqual(state["todos"][0]["priority"], 2)   # 退回「中」

    def test_bad_quiet_until_does_not_break_state(self):
        state = self._state_with(lambda s: s.settings.update({"quiet_until": "later"}))
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertFalse(state["quiet"]["active"])

    def test_daily_mood_wrong_type_is_ignored(self):
        """「此刻心情」是常驻卡片：字段坏掉只能显示未选状态，不能让整页 failed。"""
        for bad in ("happy", 123, True, [], ["happy"], None, {"day": None}, {"value": 123}):
            store, actions = make_actions()
            before_notes = len(store.notes)
            store.settings["daily_mood"] = bad
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"), f"daily_mood={bad!r} 让整页崩了")
            self.assertEqual(state["settings"]["daily_mood"], {}, f"daily_mood={bad!r} 应视为未选择")
            self.assertEqual(len(state["notes"]), before_notes)

    def test_daily_mood_valid_value_still_works(self):
        store, actions = make_actions()
        state = actions.set_daily_mood("calm")
        self.assertTrue(state["ok"])
        self.assertEqual(state["state"]["settings"]["daily_mood"]["value"], "calm")

    def test_bad_workdays_does_not_crash(self):
        """workdays 是 "mon" / 123 / True 时，`int in str` 会抛 TypeError。"""
        for bad in ("mon", 123, True, None, {}, [True], ["mon"], [0, 8, 99]):
            store, actions = make_actions()
            store.settings["workdays"] = bad
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"), f"workdays={bad!r} 让整页崩了")
            # 认不出来要退回默认工作日，而不是空列表
            self.assertEqual(state["settings"]["workdays"], [1, 2, 3, 4, 5])

    def test_bad_workdays_still_allows_valid_days(self):
        store, actions = make_actions()
        store.settings["workdays"] = [1, 2, "3", 99, "x", True]
        self.assertEqual(countdown.safe_workdays(store.settings["workdays"]), [1, 2, 3])

    def test_bad_overrides_does_not_crash(self):
        """overrides 不是 dict 时，(x or {}).get() 会抛 AttributeError。"""
        for bad in ("boom", 123, True, [], ["x"], None):
            store, actions = make_actions()
            store.settings["overrides"] = bad
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"), f"overrides={bad!r} 让整页崩了")

    def test_bad_pet_numbers_do_not_crash(self):
        for key in ("mood", "energy", "exp", "affection", "last_tick", "born"):
            for bad in ("boom", None, [], {}, float("nan"), float("inf")):
                store, actions = make_actions()
                store.data["pet"][key] = bad
                state = actions.state()
                self.assertIn(state["status"], ("ready", "empty"),
                              f"pet.{key}={bad!r} 让整页崩了")

    def test_bad_note_body_and_color_do_not_crash(self):
        for key, bad in (("body", 123), ("body", True), ("body", ["x"]),
                         ("color", []), ("color", {}), ("color", 123)):
            store, actions = make_actions()
            store.notes[0][key] = bad
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"),
                          f"note.{key}={bad!r} 让整页崩了")
            self.assertEqual(len(state["notes"]), 1)

    def test_bad_stats_does_not_crash(self):
        for bad in ("boom", 123, None, [], ["x"]):
            store, actions = make_actions()
            store.data["stats"] = bad
            state = actions.state()
            self.assertIn(state["status"], ("ready", "empty"), f"stats={bad!r} 让整页崩了")
            self.assertEqual(state["summary"]["pats"], 0)

    def test_inf_priority_does_not_crash(self):
        """int(float('inf')) 抛的是 OverflowError，不是 ValueError。"""
        state = self._state_with(lambda s: s.data["todos"].append({
            "id": "x", "text": "脏", "done": False, "priority": float("inf"),
            "created": 1, "order": 0, "due": None,
        }))
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertEqual(state["todos"][0]["priority"], 2)

    def test_todos_written_as_dict_keeps_items(self):
        """todos 被写成 dict：里面的条目要保住，不能整块丢掉。"""
        state = self._state_with(lambda s: s.data.update({
            "todos": {"k": {"id": "t1", "text": "保住我", "done": False,
                            "priority": 2, "created": 1, "order": 0, "due": None}},
        }))
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertEqual([t["text"] for t in state["todos"]], ["保住我"])

    def test_none_element_in_notes_is_dropped_but_others_kept(self):
        store, actions = make_actions()
        before_notes = len(store.notes)
        store.data["notes"].append(None)
        store.data["notes"].append("坏字符串")
        state = actions.state()
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertEqual(len(state["notes"]), before_notes, "合法便笺不该被坏元素连累")

    def test_structural_damage_is_repaired_on_disk(self):
        """结构坏了要在启动时修好并落盘，不能每次启动都在内存里修一遍。"""
        path = Path(tempfile.mkdtemp(prefix="dfm-heal-")) / "data.json"
        path.write_text(json.dumps({
            "schema": 4,
            "notes": [{"id": "n1", "title": "要保住", "updated": 1}, None],
            "todos": {"k": {"id": "t1", "text": "也要保住", "order": 0}},
            "settings": {}, "pet": {},
        }, ensure_ascii=False), encoding="utf-8")

        first = Store(path)
        self.assertTrue(first.dirty, "发现结构损坏就应该标脏")
        first.save()
        disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertIsInstance(disk["todos"], list)
        self.assertEqual([t["text"] for t in disk["todos"]], ["也要保住"])
        self.assertEqual([n["title"] for n in disk["notes"]], ["要保住"])

        second = Store(path)
        self.assertFalse(second.dirty, "修好之后二次启动不该再标脏")
        self.assertEqual(len(second.data["notes"]), 1)
        self.assertEqual(len(second.data["todos"]), 1)


class ApiInputTests(unittest.TestCase):
    """HTTP body 里的值不可信：非字符串 / 非数字要让接口友好失败，而不是 500。"""

    def test_add_todo_accepts_int_due(self):
        _, actions = make_actions()
        result = actions.add_todo("整数截止日", due=20261206)
        self.assertTrue(result["ok"], result)

    def test_add_todo_rejects_empty_text_with_friendly_error(self):
        # 注意：0 会转成 "0"（非空），所以不在此列；这里只测真正的空值
        for bad in (None, "", {}, []):
            _, actions = make_actions()
            with self.assertRaises(ActionError):
                actions.add_todo(bad)

    def test_set_workdays_rejects_bad_day(self):
        _, actions = make_actions()
        for bad in ("abc", 99, None, [1]):
            with self.assertRaises(ActionError):
                actions.set_workdays(bad, True)

    def test_set_workdays_still_works_for_valid_day(self):
        _, actions = make_actions()
        result = actions.set_workdays(6, True)
        self.assertTrue(result["ok"])
        self.assertIn(6, result["state"]["settings"]["workdays"])


class FreshInstallTests(unittest.TestCase):
    """新装用户的结构要和「喂食已下线」一致：不能带 hunger。"""

    def test_default_template_has_no_hunger(self):
        from core.store import default_data
        self.assertNotIn("hunger", default_data()["pet"])
        self.assertNotIn("treats", default_data()["pet"])

    def test_fresh_store_has_no_hunger_on_disk(self):
        path = Path(tempfile.mkdtemp(prefix="dfm-fresh-")) / "data.json"
        store = Store(path)
        self.assertNotIn("hunger", store.pet)
        self.assertNotIn("hunger", json.loads(path.read_text(encoding="utf-8"))["pet"])


class PetTickTests(unittest.TestCase):
    """decay 在短时间内的返回值必须全 0，否则后台会每 5 秒空转写盘。"""

    def test_short_interval_is_a_noop(self):
        import time as _time
        pet = {"mood": 60.0, "energy": 60.0, "last_tick": _time.time() - 2, "sleeping": False}
        delta = pet_core.decay(pet)
        self.assertEqual(delta["mood"], 0.0)
        self.assertEqual(delta["energy"], 0.0)

    def test_long_interval_reports_change(self):
        import time as _time
        pet = {"mood": 60.0, "energy": 60.0, "last_tick": _time.time() - 60, "sleeping": False}
        delta = pet_core.decay(pet)
        self.assertNotEqual(delta["mood"], 0.0)


class ScheduleOrderTests(unittest.TestCase):
    def _minutes(self, store):
        times = countdown.settings_times(store.settings)
        return {k: v.hour * 60 + v.minute for k, v in times.items()}

    def assert_ordered(self, store):
        order = ["morning_start", "morning_end", "lunch_start", "lunch_end",
                 "afternoon_start", "afternoon_end"]
        values = self._minutes(store)
        for left, right in zip(order, order[1:]):
            self.assertLessEqual(values[left], values[right],
                                 f"{left} -> {right} 倒序：{values}")

    def test_morning_end_late_is_rejected(self):
        """把上午结束拖到 20:00 会把下班推到 26:00，应明确拒绝而不是截断。"""
        store, actions = make_actions()
        with self.assertRaises(ActionError):
            actions.set_setting("morning_end", "20:00")
        self.assert_ordered(store)
        self.assertEqual(store.settings["morning_end"], "12:00")

    def test_afternoon_end_early(self):
        store, actions = make_actions()
        actions.set_setting("afternoon_end", "19:30")
        self.assert_ordered(store)
        values = self._minutes(store)
        self.assertEqual(values["afternoon_end"], 19 * 60 + 30)

    def test_morning_start_earlier(self):
        store, actions = make_actions()
        actions.set_setting("morning_start", "08:00")
        self.assert_ordered(store)
        values = self._minutes(store)
        self.assertEqual(values["morning_end"] - values["morning_start"], 180)

    def test_never_inverts(self):
        """明显不合法的改法应该被拒绝；合法改法都不能倒序。"""
        for key, value in (("morning_start", "21:00"), ("morning_end", "06:00"),
                           ("lunch_start", "23:00"), ("lunch_end", "01:00")):
            store, actions = make_actions()
            with self.assertRaises(ActionError):
                actions.set_setting(key, value)
            self.assert_ordered(store)


class StateTests(unittest.TestCase):
    def test_pending_excludes_dismissed(self):
        store, actions = make_actions()
        past = (datetime.now() - timedelta(minutes=5)).strftime(reminders.REMIND_FMT)
        store.data["todos"].append({
            "id": "x", "text": "交周报", "done": False, "priority": 2,
            "created": 0, "done_at": None, "order": 0,
            "remind_at": past, "reminded": False, "rewarded": False,
        })
        store.mark_dirty()
        self.assertEqual(len(actions.state()["reminders"]["pending"]), 1)
        actions.dismiss_reminder("x")
        state = actions.state()
        self.assertEqual(state["reminders"]["pending"], [])
        actions.set_quiet("until")
        self.assertEqual(actions.state()["reminders"]["quiet_held"], 0)

    def test_summary_counts_only_today(self):
        store, actions = make_actions()
        store.data["todos"][:] = [
            {"id": "a", "text": "昨天", "done": True, "done_at": time.time() - 86400,
             "priority": 2, "created": 0, "order": 0},
            {"id": "b", "text": "今天", "done": True, "done_at": time.time(),
             "priority": 2, "created": 0, "order": 1},
            {"id": "c", "text": "没完", "done": False, "done_at": None,
             "priority": 2, "created": 0, "order": 2},
        ]
        self.assertEqual(actions.state()["summary"]["done"], 1)

    def test_field_corruption_degrades_gracefully_not_fatally(self):
        """2.1 起换了策略：脏字段就地修好继续显示，而不是整页 failed。

        （以前这里是断言 status == "failed"；但那等于让一个坏字段
        把用户的便笺和待办全部藏起来，属于「宁可不可用也要正确」的旧思路。）
        """
        store, actions = make_actions()
        store.data["todos"] = [{"id": "x", "text": "a", "priority": "high",
                                "due": 123, "order": "abc"}]
        state = actions.state()
        self.assertIn(state["status"], ("ready", "empty"))
        self.assertIn("clock", state)
        self.assertEqual(len(state["todos"]), 1, "这条待办本身还是应该显示出来")

    def test_ready_state_has_clock(self):
        _, actions = make_actions()
        state = actions.state()
        self.assertEqual(state["status"], "empty")   # 只有欢迎便笺时算空态
        self.assertIn("clock", state)
        self.assertIn("quote", state)


class ReminderParseTests(unittest.TestCase):
    def test_time_forms(self):
        self.assertEqual(reminders.parse_time_text("930").strftime("%H:%M"), "09:30")
        self.assertEqual(reminders.parse_time_text("9:05").strftime("%H:%M"), "09:05")
        self.assertEqual(reminders.parse_time_text("9点5分").strftime("%H:%M"), "09:05")
        for bad in ("24:00", "abc", "", "12:60"):
            self.assertIsNone(reminders.parse_time_text(bad))

    def test_date_forms(self):
        today = date(2026, 12, 7)  # 周一
        self.assertEqual(countdown.parse_date_input("今天", today), "2026-12-07")
        self.assertEqual(countdown.parse_date_input("明天", today), "2026-12-08")
        self.assertEqual(countdown.parse_date_input("周五", today), "2026-12-11")
        self.assertEqual(countdown.parse_date_input("11-08", today), "2026-11-08")
        self.assertEqual(countdown.parse_date_input("2026-11-08", today), "2026-11-08")


class DataIsolationTests(unittest.TestCase):
    def test_tests_never_write_user_appdata(self):
        # 环境变量在模块顶层就设好了，Store 默认路径必须在临时目录里
        from core import config
        self.assertNotIn("DaFeiMao", str(config.data_dir().parent.name))


class RestReminderTests(unittest.TestCase):
    """上班时段的喝水休息提醒：只在上午/下午的工作时段，午休和休息日不提醒。"""

    BASE = {
        "morning_start": "09:00", "morning_end": "12:00",
        "lunch_enabled": True, "lunch_start": "12:00", "lunch_end": "13:30",
        "afternoon_start": "13:30", "afternoon_end": "18:00",
        "workdays": [1, 2, 3, 4, 5],
        "rest_remind_enabled": True,
    }

    @staticmethod
    def at(hour, minute, day=7):
        return datetime(2026, 12, day, hour, minute)   # 12-07 是周一

    def settings(self, **extra):
        data = dict(self.BASE)
        data.update(extra)
        return data

    def test_morning_and_afternoon_remind_at_hourly_slots(self):
        from core import rest_reminder

        s = self.settings()
        fired = []
        for hour in range(6, 24):
            for minute in range(60):
                card = rest_reminder.due_rest_reminder(s, self.at(hour, minute))
                if card:
                    fired.append("%02d:%02d" % (hour, minute))
                    s["rest_remind_last_slot"] = card["slot_key"]
        self.assertEqual(
            fired,
            ["09:20", "10:20", "11:20", "13:50", "14:50", "15:50", "16:50", "17:50"],
        )

    def test_no_reminder_outside_work_phases(self):
        from core import rest_reminder

        for label, moment in [
            ("before work", self.at(8, 30)),
            ("too soon after start", self.at(9, 19)),
            ("lunch break", self.at(12, 30)),
            ("just after lunch", self.at(13, 30)),
            ("after work", self.at(18, 0)),
            ("weekend", self.at(10, 20, day=13)),
        ]:
            with self.subTest(label):
                self.assertIsNone(rest_reminder.due_rest_reminder(self.settings(), moment))

    def test_same_slot_only_fires_once(self):
        from core import rest_reminder

        s = self.settings()
        card = rest_reminder.due_rest_reminder(s, self.at(9, 20))
        self.assertIsNotNone(card)
        s["rest_remind_last_slot"] = card["slot_key"]
        for minute in (25, 30, 40, 59):
            self.assertIsNone(rest_reminder.due_rest_reminder(s, self.at(9, minute)))

    def test_snooze_suppresses_then_resumes(self):
        from core import rest_reminder

        s = self.settings()
        s["rest_remind_last_slot"] = rest_reminder.snooze_key(10, self.at(9, 20))
        self.assertIsNone(rest_reminder.due_rest_reminder(s, self.at(9, 25)))
        self.assertIsNotNone(rest_reminder.due_rest_reminder(s, self.at(9, 31)))

    def test_disabled_switch_stops_everything(self):
        from core import rest_reminder

        s = self.settings(rest_remind_enabled=False)
        self.assertIsNone(rest_reminder.due_rest_reminder(s, self.at(10, 20)))

    def test_state_hides_rest_cards_in_quiet_mode(self):
        store, actions = make_actions()
        store.settings.update(self.settings())
        store.settings["quiet_mode"] = "30m"
        store.settings["quiet_until"] = self.at(11, 0).timestamp()
        state = actions._state(now=self.at(10, 20))
        self.assertTrue(state["quiet"]["active"])
        self.assertEqual(state["reminders"]["rest"], [])
        store.settings["quiet_mode"] = "off"
        store.settings["quiet_until"] = 0
        state = actions._state(now=self.at(10, 20))
        self.assertEqual(len(state["reminders"]["rest"]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
