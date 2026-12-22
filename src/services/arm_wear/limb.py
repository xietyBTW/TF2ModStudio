"""Ось руки: рукав идёт вдоль модели рук, а форма и размер остаются своими

Персонаж стоит с согнутым локтем, а модель рук у него почти прямая, у скаута
совсем. Рукав, согнутый как у персонажа, выглядит рядом с ней надутым
"""

from __future__ import annotations

from typing import Dict, Mapping, NamedTuple, Optional, Tuple

import numpy as np

from src.services.arm_wear.arms import Joint
from src.services.arm_wear.surface import unit

_SLICE = 1.0
_RING = 2.0                 # по стольким последним юнитам меряется ширина конца руки
_REACH = 1.5                # длин плеча от локтя: дальше уже другая рука
#: Настолько рукав дотягивается до конца руки, край подальше - не плечо
_STRETCH = 8.0


class Line(NamedTuple):
    start: np.ndarray           # точка оси у локтя
    way: np.ndarray


class Limb:
    """Рука от конца модели до запястья. `cloud` - точки её поверхности"""

    def __init__(self, cloud: np.ndarray, joints: Mapping[str, Joint], side: str) -> None:
        shoulder, self._elbow, wrist = (joints[f"bip_{part}_{side}"].world[:3, 3]
                                        for part in ("upperarm", "lowerarm", "hand"))
        self._up, self._front = unit(np.array([shoulder - self._elbow, wrist - self._elbow]))
        self._reach = _REACH * np.linalg.norm(shoulder - self._elbow)
        self._length = np.linalg.norm(wrist - self._elbow) - _SLICE
        cloud = self._near(cloud)
        self._fore = _line(cloud, self._elbow, self._front, self._length)
        # Прямая рука продолжает предплечье, а не идёт по кости плеча
        self._upper = _line(cloud, self._elbow, -self._front, np.inf)
        self._end = self._width = np.inf
        if self._upper:
            at = (cloud - self._elbow) @ self._upper.way
            self._end = at.max()
            self._width = np.linalg.norm(_across(cloud[at > self._end - _RING], self._upper), axis=1).max()

    def steps(self, body: np.ndarray) -> Dict[str, np.ndarray]:
        """{"lowerarm", "upperarm": 4x4} - чем довернуть руку персонажа `body`"""
        body = self._near(body)
        out = {}
        for part, mine, way, far in (("lowerarm", self._fore, self._front, self._length),
                                     ("upperarm", self._upper, self._up, self._end)):
            theirs = _line(body, self._elbow, way, far)
            if mine and theirs:
                out[part] = np.eye(4)
                out[part][:3, :3] = _lead(theirs.way, mine.way)
                out[part][:3, 3] = mine.start - out[part][:3, :3] @ theirs.start
        return out

    def cut(self, position: np.ndarray, own: np.ndarray, torn: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(места, какие точки не тронуты): рукав кончается ровно там же, где модель рук.
        `own` - точки этой руки, `torn` - край, где рукав отрезан от туловища"""
        if self._upper is None:
            return position, np.ones(len(position), bool)
        over = (position - self._elbow) @ self._upper.way - self._end
        moved = own & ((over > 0) | (torn & (over > -_STRETCH)))
        # Пройма рубашки шире руки вдвое, у самой камеры она торчала бы крылом
        across = _across(position, self._upper)
        wide = np.maximum(np.linalg.norm(across, axis=1) / self._width, 1.0)
        shift = over[:, None] * self._upper.way + across * (1.0 - 1.0 / wide)[:, None]
        return position - shift * moved[:, None], ~moved

    def _near(self, cloud: np.ndarray) -> np.ndarray:
        return cloud[np.linalg.norm(cloud - self._elbow, axis=1) < self._reach]


def _across(point: np.ndarray, line: Line) -> np.ndarray:
    """От оси до точки поперёк неё"""
    away = point - line.start
    return away - (away @ line.way)[:, None] * line.way


def _line(cloud: np.ndarray, start: np.ndarray, way: np.ndarray, far: float) -> Optional[Line]:
    """Ось куска руки по серединам его срезов"""
    at = (cloud - start) @ way
    middles = []
    for low in np.arange(_SLICE, min(far, at.max(initial=0.0)) - _SLICE / 2, _SLICE):
        ring = cloud[(at >= low) & (at < low + _SLICE)]
        if len(ring) >= 8:
            across = _across(ring, Line(start, way))
            middles.append(start + way * (low + _SLICE / 2) + (across.min(0) + across.max(0)) / 2)
    if len(middles) < 3:
        return None
    centre = np.mean(middles, axis=0)
    line = np.linalg.svd(middles - centre)[2][0]
    line = line * np.sign(line @ way)
    return Line(centre + line * ((start - centre) @ line), line)


def _lead(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Наименьший поворот одного направления в другое"""
    x, y, z = np.cross(source, target)
    turn = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + turn + turn @ turn / (1.0 + source @ target)
