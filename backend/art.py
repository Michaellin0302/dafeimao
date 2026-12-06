"""美术素材适配层：把现有业务状态映射到 manifest 里的真实素材。

职责（INTEGRATION_CN.md §3 / §8）：
    现有状态 → 素材查找 → 供前端/桌宠渲染

硬约束：
- 只认 `assets/art/manifests/art.json` 里的真实实体 ID。
- 找不到就返回 None，由调用方回退到「同类别正确占位」，绝不显示错物种。
- manifest 缺失/损坏时整层降级，不让界面崩。
- 业务数值（价格、成长时间、概率、奖励）留在 core/，这里只做视觉映射。
"""
from __future__ import annotations

import json
from pathlib import Path
from functools import lru_cache
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
ART_ROOT = ROOT / "assets" / "art"
MANIFEST_NAME = "manifests/art.json"


class ArtLibrary:
    """一次性读入 manifest，之后只做内存查找与路径校验。"""

    def __init__(self, manifest_path: Optional[Path] = None, art_root: Optional[Path] = None):
        self.art_root = Path(art_root or ART_ROOT)
        self.manifest_path = Path(manifest_path or (self.art_root / MANIFEST_NAME))
        self.status = "ready"
        self.error = ""
        self.data: Dict = {}
        self._load()

    # ------------------------------------------------------------ 载入
    def _load(self):
        if not self.manifest_path.exists():
            self.status = "missing"
            self.error = "还没有美术清单"
            return
        try:
            raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("清单根节点不是对象")
        except Exception as exc:
            self.status = "invalid"
            self.error = f"美术清单读不了：{exc}"
            return
        self.data = raw

    # ------------------------------------------------------------ 路径
    @lru_cache(maxsize=256)
    def url(self, relative) -> Optional[str]:
        """清单里存的是相对 art_root 的路径；转成前端可取的 URL 并校验存在。"""
        if not relative or not isinstance(relative, str):
            return None
        candidate = (self.art_root / relative).resolve()
        try:
            candidate.relative_to(self.art_root.resolve())
        except ValueError:
            return None            # 防 ../ 越界
        if not candidate.is_file():
            return None
        return "/" + str(Path("assets") / "art" / relative).replace("\\", "/")

    # ------------------------------------------------------------ 作物
    def crop_stages(self, crop_id: str) -> Optional[Dict[str, str]]:
        entry = (self.data.get("crop") or {}).get(crop_id)
        if not entry:
            return None
        out = {}
        for stage, relative in (entry.get("stages") or {}).items():
            u = self.url(relative)
            if u:
                out[str(stage)] = u
        return out or None

    def crop(self, crop_id: str, stage: int) -> Optional[Dict]:
        """stage: 0 刚播种 / 1 幼苗 / 2 生长 / 3 成熟。"""
        stages = self.crop_stages(crop_id)
        if not stages:
            return None
        key = str(max(0, min(3, int(stage))))
        url = stages.get(key)
        if not url:
            # 该阶段缺图就退到最接近的已存在阶段
            for fallback in ("2", "1", "0", "3"):
                if fallback in stages:
                    key, url = fallback, stages[fallback]
                    break
        if not url:
            return None
        entry = (self.data.get("crop") or {}).get(crop_id) or {}
        return {"url": url, "stage": int(key), "entity_id": crop_id,
                "anchor": entry.get("anchor"), "review": entry.get("review", "ok")}

    def crop_icon(self, crop_id: str) -> Optional[str]:
        """仓库/商店图标：优先专用物品图，否则用成熟态。"""
        item = (self.data.get("item") or {}).get(crop_id)
        if item:
            u = self.url(item.get("path"))
            if u:
                return u
        stages = self.crop_stages(crop_id) or {}
        return stages.get("3")

    # ------------------------------------------------------------ 鱼
    def fish(self, fish_id: str) -> Optional[Dict]:
        entry = (self.data.get("fish") or {}).get(fish_id)
        if not entry:
            return None
        u = self.url(entry.get("path"))
        if not u:
            return None
        return {"url": u, "entity_id": fish_id, "anchor": entry.get("anchor"),
                "review": entry.get("review", "ok"), "mirror": bool(entry.get("mirror"))}

    # ------------------------------------------------------------ 池塘
    def crab(self) -> Optional[str]:
        entry = (self.data.get("prop") or {}).get("crab")
        return self.url(entry.get("path")) if entry else None

    def plant(self, kind: str) -> Optional[str]:
        entry = (self.data.get("plant") or {}).get(kind)
        return self.url(entry.get("path")) if entry else None

    def plot(self, kind: str) -> Optional[str]:
        entry = (self.data.get("plot") or {}).get(kind)
        return self.url(entry.get("path")) if entry else None

    def prop(self, kind: str) -> Optional[str]:
        entry = (self.data.get("prop") or {}).get(kind)
        return self.url(entry.get("path")) if entry else None

    # ------------------------------------------------------------ 桌宠
    def pet_pose(self, species: str, pose: str) -> Optional[Dict]:
        entry = ((self.data.get("pet") or {}).get(species) or {}).get(pose)
        if not entry:
            return None
        u = self.url(entry.get("path"))
        if not u:
            return None
        return {"url": u, "anchor": entry.get("anchor"), "pixel": entry.get("pixel")}

    def pet_for_state(self, species: str, state: str) -> Optional[Dict]:
        """状态 → 姿态。没有动画帧就回退到清醒静止图，不做假动画。"""
        poses = (self.data.get("pet") or {}).get(species) or {}
        for pose in ("awake", "sleep"):
            info = poses.get(pose) or {}
            if state in (info.get("states") or []):
                found = self.pet_pose(species, pose)
                if found:
                    found["pose"] = pose
                    return found
        found = self.pet_pose(species, poses.get("fallback") or "awake")
        if found:
            found["pose"] = "awake"
        return found

    # ------------------------------------------------------------ 概览
    def summary(self) -> Dict:
        return {
            "status": self.status,
            "error": self.error,
            "pack": (self.data or {}).get("art_pack_version", ""),
            "crops": len((self.data or {}).get("crop") or {}),
            "fish": len((self.data or {}).get("fish") or {}),
            "missing": list(((self.data or {}).get("missing") or {}).keys()),
            "approx": [fid for fid, e in ((self.data or {}).get("fish") or {}).items()
                       if e.get("review") not in (None, "ok")],
        }
