"""Где на вещи кожа персонажа и что с ней делать

Кожа узнаётся по цвету, но не по треугольникам, а целыми кусками развёртки:
тату внутри куска цвета кожи не имеют, а рыжая кромка перчатки имеет
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from src.services.arm_wear import graft, ink
from src.services.arm_wear.arms import Body
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.garment import Garment
from src.services.arm_wear.surface import along, islands, nearest, unit

_COLOR = np.array([0.47, 0.26])     # ln R/G и ln G/B кожи, у всех классов почти одни
NEAR = 0.22
_LIGHT = (0.62, 1.5)                # темнее кожи перчатка, светлее бинт
_MOSTLY = 0.5                       # столько кожи в куске развёртки, чтобы он весь был кожей
_HOLES = 0.03                       # а столько - вырезы в перчатке
_OVER = 0.8                         # столько куска лежит на родной коже: хватит одного рисунка
_SOME_INK = 0.003
_RISE = 0.8                         # копия бывает и глубже руки
_FAR = 6.0
_SPOTS = np.array([(4, 1, 1), (1, 4, 1), (1, 1, 4), (2, 2, 0.5), (0.5, 2, 2), (2, 0.5, 2), (1, 1, 1)])
_SPOTS = _SPOTS / _SPOTS.sum(1, keepdims=True)

#: {материал: картинка числами} или None, если её в игре нет
Pictures = Callable[[str], Optional[np.ndarray]]


@dataclass
class Charts:
    """Отметки на треугольниках вещи"""
    drawn: np.ndarray           # копия голой руки: снимается
    inked: np.ndarray           # и на ней есть рисунок
    kept: np.ndarray            # кожа поверх родного рукава: остаётся
    holed: np.ndarray           # перчатка с вырезами
    colors: np.ndarray          # (T, S, 3) цвета внутри треугольников

    def split(self, parent: np.ndarray) -> "Charts":
        return Charts(*(getattr(self, name)[parent] for name in self.__dataclass_fields__))

    def tone(self, rows: np.ndarray, native: "Native") -> Tuple[float, ...]:
        """Цвет кожи на треугольниках `rows`, () - её там нет"""
        seen = self.colors[rows]
        seen = seen[_like(seen, native.tone)]
        return tuple(np.median(seen, 0)) if len(seen) else ()


class Native:
    """Голая кожа моделей рук. `bare` - где она у каждой, `material` - главный её материал"""

    def __init__(self, bodies: Sequence[Body], hand: Pictures) -> None:
        self.bare, self.tone = _native(bodies, hand)
        names = np.concatenate([np.array(b.material)[bare] for b, bare in zip(bodies, self.bare)])
        self.found = len(names) > 0
        if not self.found:
            return
        every, count = np.unique(names, return_counts=True)
        self.material = str(every[count.argmax()])
        own = [bare & (np.array(b.material) == self.material) for b, bare in zip(bodies, self.bare)]
        self._points = graft.ground(bodies, own)
        self.uv = np.concatenate([b.uv.reshape(-1, 3, 2)[bare] for b, bare in zip(bodies, own)])

    def places(self, position: np.ndarray) -> np.ndarray:
        """(T, 3, 2) ближайшие к углам места на картинке главного материала"""
        return self._points.uv[nearest(position, self._points.point, 1)[0][:, 0]].reshape(-1, 3, 2)


def sort(cloth: Garment, piece: Piece, bodies: Sequence[Body], native: Native, item: Pictures) -> Charts:
    tri, uv = piece.position.reshape(-1, 3, 3), piece.uv.reshape(-1, 3, 2)
    colors = np.zeros((len(tri), len(_SPOTS), 3))
    for k in np.unique(piece.material):
        picture = item(cloth.materials[k])
        if picture is not None:
            colors[piece.material == k] = _spots(picture, uv[piece.material == k])
    dots = _like(colors, native.tone).mean(1)
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    over = _over(piece, bodies, native.bare)
    chart = islands(np.column_stack([piece.position, piece.uv]))[::3]
    drawn, kept, holed = (np.zeros(len(tri), bool) for _ in range(3))
    for c in np.unique(chart):
        rows = chart == c
        whole = area[rows].sum()
        if area[rows] @ (dots[rows] > 0.5) < _MOSTLY * whole:
            holed[rows] = area[rows] @ dots[rows] > _HOLES * whole
            continue
        known = rows & np.isfinite(over)
        flat = known.any() and area[known] @ over[known] >= _OVER * area[known].sum()
        (drawn if flat else kept)[rows] = True
    return Charts(drawn, _inked(cloth, piece, drawn, chart, item), kept, holed, colors)


def _inked(cloth: Garment, piece: Piece, drawn: np.ndarray, chart: np.ndarray, item: Pictures) -> np.ndarray:
    """Где на коже `drawn` есть рисунок. Чистой копии хватает родной руки"""
    out = np.zeros(len(drawn), bool)
    if not drawn.any():
        return out
    edge, uv = graft.rim(piece.position, drawn), piece.uv.reshape(-1, 3, 2)
    near = graft.shade(piece.position, edge).reshape(-1, 3)
    for k in np.unique(piece.material[drawn]):
        sheet, picture = drawn & (piece.material == k), item(cloth.materials[k])
        for c in np.unique(chart[sheet]):
            rows = sheet & (chart == c)
            out[rows] = ink.share(picture, uv[rows], near[rows], uv[sheet]) > _SOME_INK
    return out


def _light(color: np.ndarray) -> np.ndarray:
    return color @ np.array([0.3, 0.59, 0.11])


def _spots(picture: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """(T, S, 3) цвета внутри треугольников"""
    return ink.sample(picture, np.einsum("sk,tkc->tsc", _SPOTS, uv))[..., :3]


def _like(colors: np.ndarray, tone: np.ndarray) -> np.ndarray:
    """Какие точки цвета кожи `tone`"""
    light = _light(colors) / _light(tone)
    return (np.abs(hue(colors) - hue(tone)) < NEAR).all(-1) & (light > _LIGHT[0]) & (light < _LIGHT[1])


def _native(bodies: Sequence[Body], hand: Pictures) -> Tuple[List[np.ndarray], np.ndarray]:
    """(где у моделей рук голая кожа, её цвет)"""
    colors = []
    for body in bodies:
        own = np.zeros((len(body.material), len(_SPOTS), 3))
        names = np.array(body.material)
        for name in np.unique(names):
            picture = hand(name)
            if picture is not None:
                own[names == name] = _spots(picture, body.uv.reshape(-1, 3, 2)[names == name])
        colors.append(own)
    every = np.concatenate(colors)
    warm = (np.abs(hue(every) - _COLOR) < NEAR * 1.4).all(-1).mean(1) > 0.5
    if not warm.any():
        return [np.zeros(len(own), bool) for own in colors], np.ones(3)
    light = _light(every).mean(1)
    # Кожа перчаток темнее: тон берётся по светлой половине
    tone = np.median(every[warm & (light >= np.median(light[warm]))].reshape(-1, 3), 0)
    return [_like(own, tone).mean(1) > 0.5 for own in colors], tone


def _over(piece: Piece, bodies: Sequence[Body], native: Sequence[np.ndarray]) -> np.ndarray:
    """1 - под треугольником вещи родная кожа, 0 - другое, inf - ничего"""
    middle = piece.position.reshape(-1, 3, 3).mean(1)
    inward = -unit(piece.normal.reshape(-1, 3, 3).mean(1))
    hit = along(middle, inward, np.concatenate([b.position.reshape(-1, 3, 3) for b in bodies]),
                -np.concatenate([b.normal.reshape(-1, 3, 3) for b in bodies]), _RISE, _FAR, nearest_layer=True)
    return np.where(np.isfinite(hit.height), np.concatenate(native)[hit.triangle], np.inf)


def hue(color: np.ndarray) -> np.ndarray:
    color = np.log(np.maximum(color, 4.0))
    return np.stack([color[..., 0] - color[..., 1], color[..., 1] - color[..., 2]], -1)
