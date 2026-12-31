"""Где на руке каждый пиксель картинки: стили кожи рисуют по этому месту, а не по
развёртке, и на её швах рисунок не рвётся

Меры у классов общие: предплечье - 10 единиц
"""

from __future__ import annotations

from copy import copy
from functools import cached_property
from typing import Dict, List, NamedTuple, Optional, Sequence, TypeVar

import numpy as np
from PIL import Image

from src.services.arm_bare import arm, hand
from src.services.arm_wear import ink
from src.services.arm_wear.bend import FINGERS
from src.services.arm_wear.surface import eased, wrapped

FORE = 10.0
GIRTH = 2.5                             # обычный радиус предплечья, по нему размечены узоры вокруг руки
_FACE = np.radians(35)                  # на столько наружу от сгиба локтя рука повёрнута к игроку
_NEAR = 0.6                             # до костяшки не дальше этого
_GRID = 32                              # узлов шума на сторону, дальше он повторяется
_SEED, _KINDS = 11, 100               # шумов у одного узора меньше, чем _KINDS
_T = TypeVar("_T")
_POINT, _ALONG, _COS, _SIN, _FAR, _LEFT, _KNUCKLE = slice(0, 3), 3, 4, 5, 6, 7, 8


def marks(at: hand.Rest, axis: arm.Line, position: np.ndarray, place: np.ndarray, angle: np.ndarray) -> np.ndarray:
    """(N, 9) место каждой точки руки, `place` и `angle` - см. arm.Line.ring"""
    unit = FORE / axis.fore
    far = np.linalg.norm(position - axis.frame(place)[0], axis=1)
    # Обход считается обратно углу: только так надпись не читается задом наперёд
    turn = (_FACE if at.side == "l" else -_FACE) - angle
    along = np.where(place < 1, place * axis.fore, axis.fore + (place - 1) * axis.upper)
    return np.column_stack([position * unit, along * unit, np.cos(turn), np.sin(turn), far * unit,
                            np.full(len(place), at.side == "l", float), _to_knuckle(at, position) * unit])


def _to_knuckle(at: hand.Rest, position: np.ndarray) -> np.ndarray:
    names = [f"bip_{finger}_0" for finger in FINGERS[1:]]
    if any(f"{name}_{at.side}" not in at.world for name in names):
        return np.full(len(position), 99.0)
    row = np.array([at.at(name) for name in names])
    out = np.cross(row.mean(0) - at.at("bip_hand"), row[-1] - row[0])
    out *= (1 if at.side == "l" else -1) / np.linalg.norm(out)
    size = np.linalg.norm(row[-1] - row[0]) / 3
    return np.linalg.norm(position[:, None] - (row + out * size * 0.6), axis=2).min(1)


def unrolled(along: np.ndarray, turn: np.ndarray, far: np.ndarray) -> np.ndarray:
    """Место на выпрямленной руке. По нему считаются расстояния: пальцы стоят рядом, как и на самом деле"""
    return np.stack([along, far * np.cos(turn), far * np.sin(turn)], -1).astype(np.float32)


class Bent(NamedTuple):
    """Шум, что сдвигает другой шум: края у того становятся рваными"""
    size: float
    kind: int
    much: float


class Spot:
    """`worn` - (H, W) где рука на картинке, `own` - (N, 9) место её пикселей, см. marks.
    Поля - по пикселю руки

    `seed` - номер узора. У нулевого всё стоит, как задумано, у остальных места, шум и
    подробности свои, а рисунки левой и правой руки бывают и наоборот"""

    def __init__(self, own: np.ndarray, worn: np.ndarray, seed: int = 0) -> None:
        self.along = own[:, _ALONG]                     # от запястья к локтю
        self.turn = np.arctan2(own[:, _SIN], own[:, _COS])      # 0 - к игроку
        self.far = own[:, _FAR]                         # от оси руки
        self.true_left = own[:, _LEFT] > 0.5
        self.knuckle = own[:, _KNUCKLE]                 # до ближней костяшки
        self.worn = worn
        # Шум гладкий, вчетверо меньшей картинки ему хватает
        high, wide = worn.shape
        count = worn.reshape(high // 2, 2, wide // 2, 2).sum((1, 3))
        point = np.zeros((*worn.shape, 3), np.float32)
        point[worn] = own[:, _POINT]
        point = point[::2, ::2] + point[::2, 1::2] + point[1::2, ::2] + point[1::2, 1::2]
        self._few = count > 0
        self._point = (point[self._few] / count[self._few][:, None]).astype(np.float32)
        self._begin(seed)

    def _begin(self, seed: int) -> None:
        self.seed = seed
        self.left = self.true_left != self.pick((False, True), 0)
        self._ready: Dict[tuple, np.ndarray] = {}

    @cached_property
    def fingers(self) -> float:
        """Где вдоль руки костяшки, меньше нуля"""
        near = self.knuckle < _NEAR
        return float(self.along[near].mean()) if near.any() else -4.0

    @cached_property
    def behind(self) -> np.ndarray:
        """Угол от тыльной стороны кисти"""
        out = self.turn.copy()
        for side in (False, True):
            mine = self.true_left == side
            ends = self.turn[mine & (self.knuckle < _NEAR)]
            out[mine] -= np.arctan2(np.sin(ends).sum(), np.cos(ends).sum()) if len(ends) else np.pi
        return wrapped(out)

    def again(self, seed: int) -> "Spot":
        """Те же руки под другой узор"""
        out = copy(self)
        out._begin(seed)
        return out

    def dice(self, kind: int) -> np.random.Generator:
        return np.random.default_rng((self.seed, kind))

    def pick(self, options: Sequence[_T], kind: int) -> _T:
        """Один из вариантов, у нулевого узора первый"""
        return options[self.dice(kind).integers(len(options))] if self.seed else options[0]

    def near(self, places: Sequence[tuple], much: tuple, kind: int, together: bool = False) -> List[tuple]:
        """Места, сдвинутые не дальше `much`, `together` - все одинаково"""
        if not self.seed:
            return list(places)
        by = self.dice(kind).uniform(-1, 1, (1 if together else len(places), len(much))) * much
        return [tuple(row) for row in (np.array(places, float) + by).tolist()]

    def noise(self, size: float, kind: int, bent: Optional[Bent] = None) -> np.ndarray:
        """(N,) плавный шум от 0 до 1, пятна размера `size`"""
        key = size, kind, bent
        if key not in self._ready:
            at = self._point
            if bent:
                at = at + bent.much * _noise(at / bent.size, self.seed * _KINDS + bent.kind)[:, None]
            small = np.full((*self._few.shape, 1), 0.5, np.float32)
            small[self._few, 0] = _noise(at / size, self.seed * _KINDS + kind)
            self._ready[key] = ink.resized(small, self.worn.shape[::-1], Image.BILINEAR)[..., 0][self.worn]
        return self._ready[key]


def step(value: np.ndarray, low: float, high: float) -> np.ndarray:
    return eased((value - low) / (high - low))


def _noise(at: np.ndarray, kind: int) -> np.ndarray:
    grid = np.random.default_rng(_SEED + kind).random(_GRID ** 3, np.float32)
    return ink.pieces(lambda part: _between(grid, part), at)


def _between(grid: np.ndarray, at: np.ndarray) -> np.ndarray:
    cell = np.floor(at)
    way = eased((at - cell).astype(np.float32))
    near = cell.astype(np.int64) % _GRID
    far = (near + 1) % _GRID
    out = np.zeros(len(at), np.float32)
    for x, by_x in ((near[:, 0], 1 - way[:, 0]), (far[:, 0], way[:, 0])):
        for y, by_y in ((near[:, 1], 1 - way[:, 1]), (far[:, 1], way[:, 1])):
            row = (x * _GRID + y) * _GRID
            out += by_x * by_y * (grid[row + near[:, 2]] * (1 - way[:, 2]) + grid[row + far[:, 2]] * way[:, 2])
    return out
