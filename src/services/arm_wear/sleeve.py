"""Рукав, который на персонаже шире и длиннее, чем на модели рук

Пиджак шпиона на теле расклешён и доходит до ладони, а от первого лица он узкий
и на юнит короче. Манжеты вещей рассчитаны на широкий рукав и рядом с узким
висели в воздухе обручем. Размер у вещи игровой, поэтому подгоняется рукав
"""

from __future__ import annotations

from functools import cached_property
from typing import Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Alike, Body
from src.services.arm_wear.limb import Limb, Line
from src.services.arm_wear.surface import Hits, along, islands, unit

#: Материалы моделей рук с таким рукавом
SHORT = ("spy_hands_red",)
_TURNS = np.arange(48) * 2 * np.pi / 48
_STEP = 0.05
_FAR = 8.0                  # луч начинается снаружи любого рукава
_MIDDLE = (0.35, 0.6)       # доли предплечья, где снаружи только пиджак
_BEYOND = (0.2, 0.5)        # сразу за его краем видна манжета рубашки
_FULL = 0.45                # отсюда и до края рукав уже как на персонаже
_FINE = 1.2                 # грани мельче, чем у персонажа: углы у двух рукавов в разных местах
_RIM = 0.1                  # на самом крае луч проходит мимо
_SPARE = 0.12               # манжета вещи прорывала край там, где у рукавов не сошлись углы граней
_EDGE = 1.0


class Shell:
    """Деталь рукава, если смотреть на неё со всех сторон. `axis` - ось
    предплечья от локтя, `own` - её углы"""

    def __init__(self, axis: Line, position: np.ndarray, normal: np.ndarray, own: np.ndarray) -> None:
        self.own = own
        self._axis = axis
        side = unit(np.cross(axis.way, np.eye(3)[np.argmin(np.abs(axis.way))])[None])[0]
        self._round = np.array([side, np.cross(axis.way, side)])
        self._tri, self._normal = (a[own].reshape(-1, 3, 3) for a in (position, normal))

    def place(self, point: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(сколько от локтя, где вокруг оси)"""
        away = point - self._axis.start
        across = away @ self._round.T
        return away @ self._axis.way, np.arctan2(across[:, 1], across[:, 0])

    def out(self, turn: np.ndarray) -> np.ndarray:
        return np.column_stack([np.cos(turn), np.sin(turn)]) @ self._round

    def end(self, turn: np.ndarray) -> np.ndarray:
        """Докуда она доходит с этой стороны"""
        return np.interp(turn, _TURNS, self._ends, period=2 * np.pi)

    def radius(self, at: np.ndarray, turn: np.ndarray) -> np.ndarray:
        return _FAR - self.look(np.minimum(at, self.end(turn) - _RIM), turn).height

    def look(self, at: np.ndarray, turn: np.ndarray) -> Hits:
        out = self.out(turn)
        return along(self._axis.start + at[:, None] * self._axis.way + _FAR * out, -out,
                     self._tri, -self._normal, 0.0, _FAR)

    @cached_property
    def _ends(self) -> np.ndarray:
        top = ((self._tri.reshape(-1, 3) - self._axis.start) @ self._axis.way).max()
        at, turn = np.meshgrid(np.arange(top / 2, top, _STEP), _TURNS)
        ends = np.where(np.isfinite(self.look(at.ravel(), turn.ravel()).height).reshape(at.shape), at, 0.0).max(1)
        return (np.roll(ends, 1) + ends + np.roll(ends, -1)) / 3


def widen(bodies: Sequence[Body], limb: Limb, player: Sequence[np.ndarray]) -> None:
    """Тянет рукав рук до формы рукава персонажа. `player` - места, нормали и
    развёртка углов персонажа, уже посаженного на руки. Что стало как у него,
    записано в Body.alike"""
    if limb.fore is None:
        return
    jacket, shirt = _details(limb, *player)
    for body in bodies:
        if not any(name.lower() in SHORT for name in body.material):
            continue
        body.refine(lambda a, b: _coarse(limb, a, b))
        mine, cuff = _details(limb, body.position, body.normal, body.uv)
        place = body.position.copy()
        share, spare = np.zeros((2, len(body.position)))
        for own, theirs, whole in ((mine, jacket, False), (cuff, shirt, True)):
            if own.own.any() and theirs.own.any():
                place[own.own], share[own.own], spare[own.own] = _drawn(body.position[own.own], own, theirs, whole, limb.fore.way)
        # Рубашка пришита к подкладке: общие точки едут за ней
        spot = np.unique(body.position.round(3), axis=0, return_inverse=True)[1].reshape(-1)
        first = np.full(spot.max() + 1, -1)
        for own in (mine.own, cuff.own):
            first[spot[own]] = np.flatnonzero(own)
        for corner in np.flatnonzero(first[spot] >= 0):
            body.move(corner, place[first[spot[corner]]], body.links[corner])
        alike, rim = (share.reshape(-1, 3) == 1.0).all(1), (spare.reshape(-1, 3) > 0.0).any(1)
        for own, how in ((mine.own[::3] & ~rim, Alike(False, 0.0)), (mine.own[::3] & rim, Alike(False, _SPARE)),
                         (cuff.own[::3], Alike(True, _SPARE))):
            number = int(body.part.max()) + 1
            body.part = np.where(alike & own, number, body.part)
            body.alike[number] = how


def _coarse(limb: Limb, start: np.ndarray, end: np.ndarray) -> np.ndarray:
    """Крупные рёбра предплечья"""
    at = [(a - limb.fore.start) @ limb.fore.way for a in (start, end)]
    near = [np.linalg.norm(a - limb.fore.start, axis=1) < 2 * limb.length for a in (start, end)]
    return (near[0] & near[1] & (np.minimum(*at) > 0) & (np.maximum(*at) < limb.length + 1.0)
            & (np.linalg.norm(end - start, axis=1) > _FINE))


def _drawn(point: np.ndarray, own: Shell, theirs: Shell, whole: bool,
           way: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(куда уходят углы детали, насколько они там уже как у персонажа, на сколько
    толще). `whole` - едет вся сразу, а не от локтя к краю"""
    at, turn = own.place(point)
    end = own.end(turn)
    share = np.ones(len(at)) if whole else np.clip(at / (_FULL * end), 0.0, 1.0)
    share = share * share * (3.0 - 2.0 * share)
    longer = share * (theirs.end(turn) - end)
    with np.errstate(invalid="ignore"):
        wider = theirs.radius(at + longer, turn) - own.radius(at, turn)
    spare = np.zeros(len(at)) if whole else _SPARE * np.clip(1.0 - (end - at) / _EDGE, 0.0, 1.0)
    wider = share * np.where(np.isfinite(wider), wider, 0.0) + spare
    return point + longer[:, None] * way + wider[:, None] * own.out(turn), share, spare


def _details(limb: Limb, position: np.ndarray, normal: np.ndarray, uv: np.ndarray) -> Tuple[Shell, Shell]:
    """(пиджак, манжета рубашки)"""
    detail = islands(np.column_stack([position, uv]))
    arm = Shell(limb.fore, position, normal, np.ones(len(detail), bool))

    def seen(at: np.ndarray, turn: np.ndarray, besides: int = -1) -> int:
        hit = arm.look(at, turn)
        found = detail[3 * hit.triangle[np.isfinite(hit.height)]]
        return np.bincount(found[found != besides]).argmax() if (found != besides).any() else -1

    at, turn = (a.ravel() for a in np.meshgrid(np.arange(*_MIDDLE, 0.05) * limb.length, _TURNS))
    number = seen(at, turn)
    jacket = Shell(limb.fore, position, normal, detail == number)
    at, turn = (a.ravel() for a in np.meshgrid(np.arange(*_BEYOND, _STEP), _TURNS))
    return jacket, Shell(limb.fore, position, normal, detail == seen(at + jacket.end(turn), turn, number))
