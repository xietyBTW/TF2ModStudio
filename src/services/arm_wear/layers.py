"""Что снаружи: вещь или рука

Рукав пальто инженера уходит в перчатку, а манжета солдата надета поверх
рукава. Сами руки этого не скажут, ткань садится на них чуть иначе, поэтому
порядок берётся с персонажа. Решение одно на связную деталь руки: по точкам
край перчатки выходил рваным
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from typing import List, Mapping, Tuple

import numpy as np

from src.services.arm_wear.bend import Bend
from src.services.arm_wear.surface import along, halve, nearest, samples, unit

_ABOVE = 3.0                # слой персонажа дальше от ткани её не прячет
_BELOW = 0.05
#: Рукав шпиона на модели рук короче, чем на персонаже. Если слой висит над
#: рукой выше этого, то на ней его нет и прятать ткань нечему
_SAME = 0.15
_NEAR = 2.0                 # ткань дальше от детали про неё ничего не говорит
_MOSTLY = 0.3               # деталь снаружи, если персонаж прячет под ней такую долю ткани
_VOTES = 2000               # точек ткани хватает, чтобы посчитать долю
_WHOLE = 0.9
_FINE = 0.8                 # у края перчатки ткань мельчится до такого ребра
_DEEP = 1.2                 # спрятанное дальше от края не видно и на сгибе
_MARGIN = 0.1               # на столько спрятанная ткань ниже руки


@dataclass
class Cloth:
    """Ткань на руке, углы треугольников подряд"""
    worn: np.ndarray            # место на персонаже
    away: np.ndarray            # направление от кости наружу там же
    position: np.ndarray        # место на модели рук
    normal: np.ndarray
    uv: np.ndarray
    weight: np.ndarray          # (3T, костей рук)
    material: np.ndarray        # (T,)
    island: np.ndarray          # (T,) связный кусок ткани

    def split(self, cut: np.ndarray) -> "Cloth":
        a, b, parent = halve(cut)
        worn, away, position, normal, uv, weight = (
            (x[a] + x[b]) / 2 for x in (self.worn, self.away, self.position, self.normal, self.uv, self.weight))
        return Cloth(worn, unit(away), position, unit(normal), uv, weight, self.material[parent], self.island[parent])

    def only(self, keep: np.ndarray) -> "Cloth":
        corner = np.repeat(keep, 3)
        return Cloth(*(getattr(self, f.name)[keep if f.name in ("material", "island") else corner]
                       for f in fields(self)))

    def join(self, other: "Cloth") -> "Cloth":
        return Cloth(*(np.concatenate([getattr(self, f.name), getattr(other, f.name)]) for f in fields(self)))


class Layers:
    """Руки персонажа: углы треугольников, нормали и где углы лежат на модели
    рук. Одни на класс. `alike` - детали, где руки уже как у персонажа: ткань там
    лежит верно сама (см. sleeve)"""

    def __init__(self, position: np.ndarray, normal: np.ndarray, seat: np.ndarray, bend: Bend,
                 alike: Mapping[Tuple[str, int], bool]) -> None:
        self._alike = {bend.parts.index(p): inner for p, inner in alike.items()}
        self._tri = position.reshape(-1, 3, 3), normal.reshape(-1, 3, 3)
        self._height = bend.near(seat).height.reshape(-1, 3)
        self._bend = bend

    def hide(self, cloth: Cloth) -> Tuple[Cloth, List[Tuple[str, int]], List[int]]:
        """Уводит ткань под детали руки, что лежат снаружи. Второе - эти детали,
        третье - куски ткани, что не надеты на рукав, который уже как у персонажа"""
        part, island, below = self._known(cloth)
        outer, passes = self._outer(part, island, below)
        outer = np.setdiff1d(outer, list(self._alike))
        over = [self._bend.parts[i] for i in outer]
        sleeve = np.isin(part, [p for p, inner in self._alike.items() if not inner])
        inner = [i for i in np.unique(cloth.island)
                 if not (own := sleeve & (island == i)).any() or below[own].mean() > _MOSTLY]
        if not len(outer):
            return cloth, over, inner

        def under(point: np.ndarray) -> np.ndarray:
            return np.isin(self._bend.near(point).part, outer) & np.repeat(np.isin(cloth.island, passes), 3)

        for _ in range(3):
            start = np.arange(len(cloth.position))
            end = start - start % 3 + (start + 1) % 3
            a, b = cloth.position[start], cloth.position[end]
            hidden = under(a)
            cut = (hidden != hidden[end]) | (under((a + b) / 2) != hidden)
            cloth = cloth.split((cut & (np.linalg.norm(b - a, axis=1) > _FINE)).reshape(-1, 3))
        near = self._bend.near(cloth.position)
        hidden = under(cloth.position)
        deep = hidden.copy()
        if hidden.any() and not hidden.all():
            deep[hidden] = nearest(cloth.position[hidden], cloth.position[~hidden], 1)[1][:, 0] > _DEEP
        cloth.position = cloth.position - near.normal * (np.maximum(near.height + _MARGIN, 0.0) * hidden)[:, None]
        return cloth.only(~deep.reshape(-1, 3).all(1)), over, inner

    def _known(self, cloth: Cloth) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """По точкам наружной ткани: (деталь руки рядом, кусок ткани, прячет ли её персонаж)"""
        tri = [a.reshape(-1, 3, 3) for a in (cloth.worn, cloth.away, cloth.position)]
        island = np.repeat(cloth.island[:, None, None], 3, 1).astype(float)
        worn, away, position, island = samples(*tri, island)
        worn, away, position, island = (a[::len(worn) // _VOTES + 1] for a in (
            worn, unit(away), position, island[:, 0].round().astype(int)))
        # Изнанка манжеты всегда в руке, о слоях говорит только наружная ткань
        facing = np.repeat(unit(tri[1].sum(1))[:, None], 3, 1)
        top = np.isinf(along(worn, away, tri[0], facing, -_BELOW, _ABOVE).height)
        near = self._bend.near(position[top])
        hit = along(worn[top], away[top], *self._tri, -_BELOW, _ABOVE)
        same = (self._height[hit.triangle] * hit.where).sum(1) < _SAME
        known = near.gap < _NEAR
        return near.part[known], island[top][known], (np.isfinite(hit.height) & same)[known]

    def _outer(self, part: np.ndarray, island: np.ndarray, under: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(детали руки, что на персонаже поверх этой ткани, куски ткани, что
        уходят под них)"""
        # Кольцо тонет в грубом пальце персонажа, но надето поверх. Под деталь
        # уходит то, что начинается за ней или спрятано целиком
        found = np.unique(island)
        passes = [i for i in found if len(np.unique(part[island == i])) > 1]
        votes = np.isin(island, passes)
        passes += [i for i in found if i not in passes and under[island == i].mean() > _WHOLE]
        part, under = part[votes], under[votes]
        count, hidden = (np.bincount(part, a, len(self._bend.parts)) for a in (None, under))
        return np.flatnonzero(self._bend.upper & (hidden > _MOSTLY * np.maximum(count, 1))), np.array(passes)
