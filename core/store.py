"""数据存储：便笺、待办、桌宠、设置都存在一个 JSON 里。

写入用临时文件 + 原子替换，并保留一份 .bak，避免写着写着断电把数据弄坏。
（2.1 起「小世界」农场/鱼塘下线；旧存档里的 farm/fish 字段在迁移时清掉，见 _drop_world。）
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from .config import APP_ID, LEGACY_APP_ID, SCHEMA_VERSION, app_root, data_file

WELCOME_NOTE = """欢迎来到大肥猫。

· 拖住窗口顶部可以挪动位置，右上角图钉可以钉在最前面
· 便笺会自己保存，不用点保存按钮
· 待办的截止日可以直接写「今天」「明天」「周五」「11-08」
· 想到什么就先写下来，不用分类

右下角的团子会一直陪着你，摸摸它就好。
"""

# 便笺纸：柔和粉彩（pastel），和窗边柔光一起用；不用刺眼的高饱和色
NOTE_COLORS: Dict[str, str] = {
    "butter": "#FBF3DC",     # 奶油黄
    "sky": "#E8F0FA",        # 雾蓝
    "sage": "#EAF2E7",       # 鼠尾草
    "blush": "#FBEDEB",      # 淡腮红
    "lilac": "#F1EDF8",      # 薄紫
}
NOTE_COLOR_ORDER = ["butter", "sky", "sage", "blush", "lilac"]


def _now_iso() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def new_id() -> str:
    return uuid.uuid4().hex[:8]


DEFAULT_SETTINGS = {
    "morning_start": "09:00",
    "morning_end": "12:00",
    "lunch_enabled": True,
    "lunch_start": "12:00",
    "lunch_end": "13:30",
    "afternoon_start": "13:30",
    "afternoon_end": "18:00",
    "workdays": [1, 2, 3, 4, 5],
    "overrides": {},
    "always_on_top": False,
    "remind_minutes": [30, 10, 5, 1],
    "start_compact": True,
    "theme": "system",
    "font": "yahei",
    "pet_visible": True,
    "pet_pos": None,
    # ---- V2 新增（全部默认关闭，不替用户做决定） ----
    "quiet_until": 0,               # 安静一会儿：到什么时候为止（epoch）；0 = 不安静
    "quiet_mode": "off",            # off / 30m / 60m / until
    "show_seconds": False,          # 首屏是否秒级跳动
    "show_progress": True,          # 是否显示进度条
    "pet_bubbles": True,            # 桌宠是否偶尔小声说话
    "pet_stay_on_top": True,        # 桌宠窗口是否始终置顶（默认在最前面，桌面小宠物的常态）
    # 喝水休息提醒：只在工作日的上午/下午按间隔弹一张卡，午休不提醒。
    # 用户明确要的功能，所以默认开；不想要可以在设置里关掉。
    "rest_remind_enabled": True,
    "rest_remind_minutes": 60,      # 提醒间隔（分钟）
    "rest_remind_last_slot": "",    # 已经提醒过哪一档（"<日期>#<阶段>#<序号>"）
    # 陪伴物：物种 / 每个物种各自记住的外观 / 尺寸 / 贴边。
    # 默认不显示（visible=False），等用户自己选；与 pet_visible 同时生效。
    "companion": {
        "visible": False,
        "species": "cat",
        "looks": {},
        "size": "standard",
        "edge": "bottom_right",
    },
    "last_summary_day": "",         # 最近一次打开今日小结的日期（不自动弹，只用于文案）
}


def default_data() -> Dict:
    now = time.time()
    return {
        "version": 2,                 # 旧字段：历史的整数版本，保留只为兼容
        "schema": SCHEMA_VERSION,     # 数据结构版本，和 APP 版本分开
        "created_at": now,
        "settings": copy.deepcopy(DEFAULT_SETTINGS),
        "notes": [
            {
                "id": new_id(),
                "title": "使用小抄",
                "body": WELCOME_NOTE,
                "color": "yellow",
                "created": now,
                "updated": now,
            }
        ],
        "todos": [],
        "pet": {
            "name": "团子",
            "skin": "cream",
            # 没有 hunger：喂食已下线，新装用户也不该带这个字段
            "mood": 76.0,
            "energy": 70.0,
            "exp": 0,
            "affection": 0,
            "sleeping": False,
            "hidden": False,
            "last_tick": now,
            "born": now,
            "pos": None,
        },
        "stats": {},
        "onboarding": True,           # 第一次打开：显示完整概览 + 空态引导，不弹桌宠
        "ui": {"mode": "full", "tab": "overview", "full_pos": None, "compact_pos": None},
    }


def _deep_fill(target, template):
    """用模板把缺失的键补齐，但保留用户已有的值。"""
    if isinstance(template, dict):
        if not isinstance(target, dict):
            return copy.deepcopy(template)
        for key, value in template.items():
            if key not in target:
                target[key] = copy.deepcopy(value)
            else:
                target[key] = _deep_fill(target[key], value)
        return target
    if isinstance(template, list):
        if not isinstance(target, list):
            return copy.deepcopy(template)
        return target
    return target


class Store:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else data_file()
        self.dirty = False
        self.last_saved = 0.0
        self.last_error = ""
        self.notice = ""
        self.recovered_from_backup = False
        self.migrated_from = 0
        self.data = self._load()
        self._normalize()

    # ------------------------------------------------------------ 读写
    def _legacy_path(self):
        """从旧名字升级过来时，自动把旧数据搬到新目录。"""
        if self.path.parent.name not in (APP_ID, LEGACY_APP_ID):
            return None
        legacy = self.path.parent.parent / "MoyuStation" / "data.json"
        return legacy if legacy.exists() else None

    def _migrate(self, raw: Dict) -> Dict:
        """把旧版数据结构一路迁到当前 schema。

        每一步只认「低于该版本」的存档，所以新旧存档混着来都能跑；
        迁移与业务分开：``_migrate`` 只改结构，不碰业务语义。
        """
        if not isinstance(raw, dict):
            return raw
        settings = raw.setdefault("settings", {})
        if not isinstance(settings, dict):
            settings = raw["settings"] = {}

        # schema 1：旧版「上班 / 下班 / 午休」四个时间 → 上下午分开的六个时间
        if "morning_start" not in settings and ("work_start" in settings or "work_end" in settings):
            start = settings.get("work_start", "09:00")
            end = settings.get("work_end", "18:00")
            lunch_start = settings.get("lunch_start", "12:00")
            lunch_end = settings.get("lunch_end", "13:30")
            settings.setdefault("morning_start", start)
            settings.setdefault("morning_end", lunch_start)
            settings.setdefault("lunch_start", lunch_start)
            settings.setdefault("lunch_end", lunch_end)
            settings.setdefault("afternoon_start", lunch_end)
            settings.setdefault("afternoon_end", end)

        # schema 2：老版本把 mode 写成 compact；V2 首屏必须是完整概览
        ui = raw.get("ui")
        if isinstance(ui, dict) and ui.get("mode") == "compact":
            ui["mode"] = "full"

        # schema 3：V2 设置字段；quiet/bubbles 等新字段由 _deep_fill 补默认
        # schema 4：「小世界」（农场 / 鱼塘 / 金币 / 零食 / 家具）整块下线。
        # 这里只清掉这些字段，便笺、待办、桌宠进度、设置一律保留。
        if int(raw.get("schema") or 1) < 4:
            self._drop_world(raw)

        # 结构修复必须发生在 _deep_fill 之前：
        # 模板里 todos / notes 是 list，_deep_fill 遇到 dict 会直接换成 []，
        # 用户的待办就在净化前先丢了。这里先把 dict 形状拆成 list。
        for key in ("todos", "notes"):
            value = raw.get(key)
            if isinstance(value, dict):
                raw[key] = list(value.values())

        raw["schema"] = SCHEMA_VERSION
        return raw

    @staticmethod
    def _drop_world(raw: Dict) -> bool:
        """把旧存档里已下线功能的数据清掉。返回是否有改动。

        - 小世界：农场 / 鱼塘 / 金币 / 零食 / 家具
        - 在线陪伴：keepalive_v2 开关（功能已整体移除，留着只会让人以为还能开）
        """
        if not isinstance(raw, dict):
            return False
        changed = False
        for key in ("farm", "fish", "crab_seen"):
            if key in raw:
                raw.pop(key, None)
                changed = True
        settings = raw.get("settings")
        if isinstance(settings, dict) and "keepalive_v2" in settings:
            settings.pop("keepalive_v2", None)
            changed = True
        pet = raw.get("pet")
        if isinstance(pet, dict):
            # hunger：喂食下线后没有饱食度了，旧值留着只会让人误以为它还会饿
            for key in ("hunger", "treats", "owned_furniture", "active_furniture",
                        "last_furniture", "furniture", "last_feed_at", "last_feed_line"):
                if key in pet:
                    pet.pop(key, None)
                    changed = True
        return changed

    def schema_of(self, raw: Dict) -> int:
        """读旧存档时它自称的 schema（缺失按 1 处理）。"""
        try:
            return int(raw.get("schema") or 1)
        except (TypeError, ValueError):
            return 1

    def _find_previous_data(self):
        """新版本解压到新文件夹时，自动找旧版/非便携版的最新 data.json。"""
        if os.environ.get("DAIFEIMAO_HOME"):
            return None
        try:
            if self.path.resolve() != data_file().resolve():
                return None
        except Exception:
            return None
        candidates = []
        own_bak = self.path.with_suffix(".bak")
        if own_bak.exists():
            candidates.append(own_bak)
        appdata = os.environ.get("APPDATA")
        if appdata:
            # 老版本「桌角」的存档目录，改名后自动继承
            for folder_name in (LEGACY_APP_ID, APP_ID):
                old = Path(appdata) / folder_name / "data.json"
                if old.exists() and old.resolve() != self.path.resolve():
                    candidates.append(old)
                old_bak = Path(appdata) / folder_name / "data.bak"
                if old_bak.exists() and old_bak.resolve() != self.path.resolve():
                    candidates.append(old_bak)
        root = app_root()
        try:
            for folder in root.parent.iterdir():
                if not folder.is_dir() or folder.resolve() == root.resolve():
                    continue
                lowered = folder.name.lower()
                if "大肥猫" not in folder.name and "dafeimao" not in lowered \
                        and "桌角" not in folder.name and "zhuojiao" not in lowered:
                    continue
                data = folder / "data" / "data.json"
                if data.exists():
                    candidates.append(data)
                backup = folder / "data" / "data.bak"
                if backup.exists():
                    candidates.append(backup)
        except Exception:
            pass
        if not candidates:
            return None
        try:
            return max(candidates, key=lambda item: item.stat().st_mtime)
        except Exception:
            return candidates[0]

    def _load(self) -> Dict:
        if not self.path.exists():
            if self._legacy_path() is None:
                previous = self._find_previous_data()
                if previous is not None:
                    try:
                        self.path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(str(previous), str(self.path))
                    except Exception:
                        pass
        if not self.path.exists():
            legacy = self._legacy_path()
            if legacy is not None:
                try:
                    raw = json.loads(legacy.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        data = _deep_fill(self._migrate(raw), default_data())
                        self.data = data
                        self._write(data)
                        return data
                except Exception:
                    pass
            data = default_data()
            self.data = data
            self._write(data)
            return data
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("根节点不是对象")
        except Exception:
            return self._recover_from_backup()

        template = default_data()
        before = self.schema_of(raw)
        if before < SCHEMA_VERSION:
            # 迁移前先留一份原始存档，出问题可以手工回滚。
            # 注意：同一个旧存档只留一份，否则每次启动都会多出一个 pre-v3 文件。
            try:
                existing = list(self.path.parent.glob(f"data.pre-v{SCHEMA_VERSION}-*.json"))
                if not existing:
                    stamp = time.strftime("%Y%m%d-%H%M%S")
                    shutil.copy2(str(self.path),
                                 str(self.path.with_name(f"data.pre-v{SCHEMA_VERSION}-{stamp}.json")))
            except Exception:
                pass
            self.migrated_from = before
            # 迁移结果必须落盘：否则 schema 永远升不上去，每次启动都重新迁移一次。
            self.dirty = True
        # schema 已经是最新，但结构仍然是坏的（todos/notes 被写成 dict）：
        # 这种修复也必须在本次启动落盘，否则每次启动都在内存里修一遍、磁盘上永远是坏的。
        if any(isinstance(raw.get(key), dict) for key in ("todos", "notes")):
            self.dirty = True
        return _deep_fill(self._migrate(raw), template)

    def _recover_from_backup(self) -> Dict:
        """主 JSON 坏了：先尝试 data.bak，再退回默认配置，绝不让程序起不来。"""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            shutil.move(str(self.path), str(self.path.with_name(f"data.corrupt-{stamp}.json")))
        except Exception:
            pass
        backup = self.path.with_suffix(".bak")
        if backup.exists():
            try:
                raw = json.loads(backup.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = _deep_fill(self._migrate(raw), default_data())
                    self.data = data
                    self._write(data)
                    self.recovered_from_backup = True
                    self.notice = "数据文件损坏，已从 data.bak 自动恢复"
                    return data
            except Exception:
                pass
        data = default_data()
        self.data = data
        self._write(data)
        self.notice = "数据文件损坏，已使用默认配置；坏文件已留档"
        return data

    def _normalize(self):
        # 小世界下线后旧存档可能还带着 farm/fish（比如手工改过 schema），
        # 这里再兜一次：结构上不允许它们存在，避免哪个旧模块读到一半的字段。
        # 真删掉了东西就要标脏，否则这次清理只活在内存里，下次启动又冒出来。
        if self._drop_world(self.data):
            self.mark_dirty()
        pet = self.data.setdefault("pet", {})
        pet.setdefault("name", "团子")
        pet.setdefault("born", time.time())
        pet.setdefault("memories", [])
        pet.setdefault("memory_keys", [])
        pet.pop("species", None)

        # 结构净化：todos / notes 必须是「只含 dict 的 list」。
        # 存档被外部工具改坏（todos 变成 dict、notes 里混进 None / 字符串）时，
        # 这里就地修好并落盘，而不是让每次读数都退化成「打不开」。
        if self._normalize_items("todos"):
            self.mark_dirty()
        if self._normalize_items("notes"):
            self.mark_dirty()
        for todo in self.data["todos"]:
            before = dict(todo)
            todo.setdefault("remind_at", None)
            todo.setdefault("reminded", False)
            todo.setdefault("rewarded", False)
            if todo != before:
                self.mark_dirty()

    def _normalize_items(self, key: str) -> bool:
        """把 data[key] 收敛成只含 dict 的 list；返回是否改动过。"""
        raw = self.data.get(key)
        was_dict = isinstance(raw, dict)
        if was_dict:
            raw = list(raw.values())
        if not isinstance(raw, list):
            self.data[key] = []
            return True
        cleaned = [item for item in raw if isinstance(item, dict)]
        # was_dict 时形状变了（dict → list），即使元素全合法也要写回。
        # 注意不能用 `cleaned is not raw` 判断：列表推导永远生成新对象，那样每次启动都会标脏。
        if was_dict or len(cleaned) != len(raw):
            self.data[key] = cleaned
            return True
        return False

    def _write(self, data: Dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 临时文件带上 pid：并发/残留进程同时写盘时不会互相抢同一个 .tmp
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        payload = json.dumps(data, ensure_ascii=False, indent=1)
        json.loads(payload)  # 写盘前先校验，序列化失败就不要碰旧文件
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            if self.path.exists():
                try:
                    shutil.copy2(str(self.path), str(self.path.with_suffix(".bak")))
                except Exception:
                    pass
            os.replace(str(tmp), str(self.path))
        finally:
            # 写失败时别留下半截临时文件
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass

    def save(self, force: bool = False) -> bool:
        """保存；返回是否真的写成功了（失败时保留 dirty，下次自动重试）。"""
        if not force and not self.dirty:
            return True
        try:
            self._write(self.data)
            self.dirty = False
            self.last_saved = time.time()
            self.last_error = ""
            return True
        except Exception as exc:  # 保存失败时不要清掉 dirty，下次还会重试
            self.last_error = f"{type(exc).__name__}: {exc}"
            return False

    def mark_dirty(self):
        self.dirty = True

    # ------------------------------------------------------------ 便捷属性
    @property
    def settings(self) -> Dict:
        return self.data["settings"]

    @property
    def notes(self) -> List[Dict]:
        return self.data["notes"]

    @property
    def todos(self) -> List[Dict]:
        return self.data["todos"]

    @property
    def pet(self) -> Dict:
        return self.data["pet"]

    @property
    def ui(self) -> Dict:
        return self.data["ui"]

    def stats(self, day: Optional[date] = None) -> Dict:
        key = (day or date.today()).isoformat()
        # stats 被写坏（不是 dict）时不能抛异常，重建一个空的
        stats = self.data.get("stats")
        if not isinstance(stats, dict):
            stats = self.data["stats"] = {}
            self.mark_dirty()
        day_stats = stats.get(key)
        if not isinstance(day_stats, dict):
            day_stats = stats[key] = {}
            self.mark_dirty()
        day_stats.setdefault("pats", 0)
        day_stats.setdefault("todos_done", 0)
        return day_stats

    def bump(self, key: str, amount: int = 1):
        self.stats()[key] = self.stats().get(key, 0) + amount
        self.mark_dirty()

    def cleanup_stats(self, keep_days: int = 60):
        stats = self.data.get("stats") or {}
        if len(stats) <= keep_days:
            return
        keys = sorted(stats.keys())
        for key in keys[:-keep_days]:
            stats.pop(key, None)
