"""Куда брелок висит в покое и куда смотрит ось up его кости

Покой - низ мира в первом кадре idle от первого лица. Ось up jigglebone
выбирается дальше всего от низа во ВСЕХ кадрах всех анимаций оружия: когда
кончик подходит к оси up, движок переворачивает кость (left = up x forward
теряет длину), и брелок дёргается на пол-оборота
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Dict, Optional, Sequence, Tuple

import numpy as np

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

WORLD_DOWN = np.array([0.0, 0.0, -1.0])


def hang_rotation(rest_down: Sequence[float], downs: Optional[np.ndarray] = None) -> np.ndarray:
    """Оси первой кости брелка: столбцы left, up, forward (= низ покоя)"""
    rest = np.asarray(rest_down, float)
    rest = rest / np.linalg.norm(rest)
    helper = np.array([1.0, 0.0, 0.0]) if abs(rest[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    a = np.cross(rest, helper)
    a /= np.linalg.norm(a)
    b = np.cross(rest, a)
    t = np.linspace(0.0, math.pi, 360, endpoint=False)
    ups = np.cos(t)[:, None] * a + np.sin(t)[:, None] * b
    if downs is not None and len(downs):
        d = np.asarray(downs, float)
        d = d / np.linalg.norm(d, axis=1)[:, None]
        up = ups[int(np.argmin(np.max(np.abs(d @ ups.T), axis=0)))]
    else:
        up = ups[0]
    left = np.cross(up, rest)
    return np.column_stack([left, up, rest])


def fp_downs(weapon_key: str, tf2_root: str, misc_vpk: str
             ) -> Optional[Dict[str, Tuple[np.ndarray, np.ndarray]]]:
    """Имя кости (в нижнем регистре) -> (низ покоя, низ во всех кадрах) в осях
    этой кости по анимациям от первого лица класса-владельца. Кость своя у
    каждой: лечебная пушка держится на weapon_bone_L, и в руках она повёрнута
    не так, как weapon_bone. None - анимаций нет (шапка, чужой предмет)"""
    try:
        return _fp_downs(weapon_key, tf2_root, misc_vpk)
    except Exception as e:  # noqa: BLE001 - без анимаций брелок висит по низу модели
        # Неудача не кэшируется: Crowbar могут поставить, пока приложение открыто
        logger.warning(f"[брелки] анимации для {weapon_key} не прочитаны: {e}")
        return None


@lru_cache(maxsize=8)
def _fp_downs(weapon_key: str, tf2_root: str, misc_vpk: str
              ) -> Optional[Dict[str, Tuple[np.ndarray, np.ndarray]]]:
    from src.data import viewmodel_anims
    from src.services import model_decompile_service as mds
    from src.services import smd_pose
    from src.services import weapon_anim_catalog as cat

    cls = viewmodel_anims.class_of(weapon_key)
    mdl = viewmodel_anims.animations_mdl(cls) if cls else None
    if not mdl:
        return None
    anims = mds.ensure_decompiled(f"__anims_{cls}", misc_vpk, [mdl])
    catalog = cat.load(anims.directory) if anims else None
    actions = catalog.actions_for(cat.profile_for(weapon_key, tf2_root, cls)) if catalog else {}
    rest: Dict[str, np.ndarray] = {}
    every: Dict[str, list] = {}
    for action, seq in actions.items():
        if not seq.exists:
            continue
        nodes = smd_pose.parse_node_table(seq.smd_path)
        parents = {b: p for b, (_n, p) in nodes.items()}
        for i, frame in enumerate(smd_pose.parse_frames(seq.smd_path)):
            for b, m in smd_pose.world_matrices(parents, frame).items():
                name = nodes[b][0].lower()
                down = np.array([-m[8], -m[9], -m[10]])     # R^T * (0,0,-1), строка Z
                every.setdefault(name, []).append(down)
                if i == 0 and action.name == "IDLE":
                    rest.setdefault(name, down)
    if not every:
        return None
    return {name: (rest.get(name, d[0]), np.array(d)) for name, d in every.items()}
