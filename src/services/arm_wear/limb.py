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
_CORE = 1.0                 # ткань так близко к оси предплечья проходит сквозь руку
_REACH = 1.5                # длин плеча от локтя: дальше уже другая рука


class Line(NamedTuple):
    start: np.ndarray           # точка оси у локтя
    way: np.ndarray


class Limb:
    """Рука от конца модели до запястья. `cloud` - точки её поверхности"""

    def __init__(self, cloud: np.ndarray, joints: Mapping[str, Joint], side: str) -> None:
        shoulder, self._elbow, wrist = (joints[f"bip_{part}_{side}"].world[:3, 3]
                                        for part in ("upperarm", "lowerarm", "hand"))
        self._up, self.front = unit(np.array([shoulder - self._elbow, wrist - self._elbow]))
        self._reach = _REACH * np.linalg.norm(shoulder - self._elbow)
        self.wrist = np.linalg.norm(wrist - self._elbow)
        self.length = self.wrist - _SLICE
        cloud = self._near(cloud)
        self.fore = _line(cloud, self._elbow, self.front, self.length)
        # Прямая рука продолжает предплечье, а не идёт по кости плеча
        self.upper = _line(cloud, self._elbow, -self.front, np.inf)
        self.end = self._width = np.inf
        if self.upper:
            at = (cloud - self._elbow) @ self.upper.way
            self.end = at.max()
            self._width = np.linalg.norm(_across(cloud[at > self.end - _RING], self.upper), axis=1).max()

    def steps(self, body: np.ndarray) -> Dict[str, np.ndarray]:
        """{"lowerarm", "upperarm": 4x4} - чем довернуть руку персонажа `body`"""
        body = self._near(body)
        out = {}
        for part, mine, way, far in (("lowerarm", self.fore, self.front, self.length),
                                     ("upperarm", self.upper, self._up, self.end)):
            theirs = _line(body, self._elbow, way, far)
            if mine and theirs:
                out[part] = np.eye(4)
                out[part][:3, :3] = _lead(theirs.way, mine.way)
                out[part][:3, 3] = mine.start - out[part][:3, :3] @ theirs.start
        return out

    @property
    def way(self) -> np.ndarray:
        """К плечу"""
        return self.upper.way

    def along(self, position: np.ndarray) -> np.ndarray:
        """Сколько от локтя до точек вдоль плеча"""
        return (position - self._elbow) @ self.way

    def down(self, position: np.ndarray) -> np.ndarray:
        """Сколько от локтя до точек вдоль предплечья"""
        return (position - self._elbow) @ self.front

    def across(self, position: np.ndarray) -> np.ndarray:
        """От оси плеча до точек поперёк неё"""
        return _across(position, self.upper)

    def angle(self, position: np.ndarray) -> np.ndarray:
        """Где точки вокруг оси плеча"""
        side = unit(np.cross(self.way, np.eye(3)[np.argmin(np.abs(self.way))])[None])[0]
        across = self.across(position)
        return np.arctan2(across @ np.cross(self.way, side), across @ side)

    def at_end(self, position: np.ndarray) -> np.ndarray:
        """Точки, сдвинутые вдоль руки на её конец"""
        # Пройма рубашки шире руки вдвое, у самой камеры она торчала бы крылом
        across = self.across(position)
        wide = np.maximum(np.linalg.norm(across, axis=1) / self._width, 1.0)
        return (position - (self.along(position) - self.end)[:, None] * self.way
                - across * (1.0 - 1.0 / wide)[:, None])

    def cut(self, position: np.ndarray, own: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(места, какие точки не тронуты): рукав не длиннее модели рук. `own` -
        точки этой руки"""
        moved = own & (self.along(position) > self.end)
        return np.where(moved[:, None], self.at_end(position), position), ~moved

    def plugs(self, tri: np.ndarray) -> np.ndarray:
        """Донышки: треугольники, что закрывают манжету поперёк предплечья"""
        fore = self.fore or Line(self._elbow, self.front)
        point = tri.reshape(-1, 3)
        at = self.down(point).reshape(-1, 3)
        wide = np.linalg.norm(_across(point, fore), axis=1).reshape(-1, 3)
        face = unit(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
        return ((at > 0.0) & (at < self.length)).all(1) & (wide.min(1) < _CORE) & (np.abs(face @ fore.way) > 0.5)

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
