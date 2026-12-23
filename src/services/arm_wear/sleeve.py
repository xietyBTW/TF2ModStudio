"""Рукав, который на персонаже шире, чем на модели рук

Пиджак шпиона на теле расклешён и доходит до ладони, а от первого лица он узкий
и на юнит короче. Манжеты вещей рассчитаны на широкий рукав и рядом с узким
висели в воздухе обручем. У подрывника рукав кончается у локтя, и из-под узкого
торчали край вещи и рубашка. Размер у вещи игровой, поэтому подгоняется рукав
"""

from __future__ import annotations

from functools import cached_property
from typing import NamedTuple, Optional, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Alike, Body
from src.services.arm_wear.limb import Limb, Line
from src.services.arm_wear.surface import Hits, along, islands, unit


class Cut(NamedTuple):
    """Покрой рукава"""
    middle: Tuple[float, float]         # доли предплечья, где снаружи только он
    start: float                        # отсюда, считая от локтя, он тянется к форме персонажа
    stop: float                         # доля предплечья, дальше которой его нет
    full: float                         # с этой доли длины и до края он уже такой же
    shirt: bool                         # сразу за краем манжета рубашки, она тянется с ним


#: {материал модели рук: покрой}
CUTS = {"spy_hands_red": Cut((0.35, 0.6), 0.0, 1.0, 0.45, True),
        "demoman_red": Cut((-0.1, 0.05), -4.0, 0.25, -0.15, False)}
_TURNS = np.arange(48) * 2 * np.pi / 48
_STEP = 0.05
_FAR = 8.0                  # луч начинается снаружи любого рукава
_BEYOND = (0.2, 0.5)        # сразу за его краем видна манжета рубашки
_FINE = 1.2                 # грани мельче, чем у персонажа: углы у двух рукавов в разных местах
_PASSES = 4                 # у подрывника рукав от плеча до локтя из 18 треугольников
_SLANT = 4.0                # на столько косой край рукава с одной стороны короче, чем с другой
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
        at, turn = np.meshgrid(np.arange(min(top / 2, top - _SLANT), top, _STEP), _TURNS)
        ends = np.where(np.isfinite(self.look(at.ravel(), turn.ravel()).height).reshape(at.shape), at, 0.0).max(1)
        return (np.roll(ends, 1) + ends + np.roll(ends, -1)) / 3


def widen(bodies: Sequence[Body], limb: Limb, player: Sequence[np.ndarray]) -> None:
    """Тянет рукав рук до формы рукава персонажа. `player` - места, нормали и
    развёртка углов персонажа, уже посаженного на руки. Что стало как у него,
    записано в Body.alike"""
    if limb.fore is None:
        return
    for body in bodies:
        if (cut := cut_of(body)) is None:
            continue
        jacket, shirt = _details(limb, cut, *player)
        body.refine(lambda a, b: _coarse(limb, cut, a, b), _PASSES)
        mine, cuff = _details(limb, cut, body.position, body.normal, body.uv)
        place = body.position.copy()
        share, spare = np.zeros((2, len(body.position)))
        for own, theirs, part in ((mine, jacket, cut), (cuff, shirt, None)):
            if own.own.any() and theirs.own.any():
                place[own.own], share[own.own], spare[own.own] = _drawn(
                    body.position[own.own], own, theirs, part, limb.fore.way)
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
            if (own := own & alike).any():
                number = int(body.part.max()) + 1
                body.part = np.where(own, number, body.part)
                body.alike[number] = how


def cut_of(body: Body) -> Optional[Cut]:
    return next((CUTS[name.lower()] for name in body.material if name.lower() in CUTS), None)


def _coarse(limb: Limb, cut: Cut, start: np.ndarray, end: np.ndarray) -> np.ndarray:
    """Крупные рёбра там, где рукав меняет форму"""
    at = [(a - limb.fore.start) @ limb.fore.way for a in (start, end)]
    near = [np.linalg.norm(a - limb.fore.start, axis=1) < 2 * limb.length for a in (start, end)]
    return (near[0] & near[1] & (np.maximum(*at) > cut.start) & (np.minimum(*at) < cut.stop * limb.length + 1.0)
            & (np.maximum(*at) < limb.length + 1.0)
            & (np.linalg.norm(end - start, axis=1) > _FINE))


def _drawn(point: np.ndarray, own: Shell, theirs: Shell, cut: Optional[Cut],
           way: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(куда уходят углы детали, насколько они там уже как у персонажа, на сколько
    толще). Без `cut` деталь едет вся сразу, а не от локтя к краю"""
    at, turn = own.place(point)
    end = own.end(turn)
    share = np.clip((at - cut.start) / (cut.full * end - cut.start), 0.0, 1.0) if cut else np.ones(len(at))
    share = share * share * (3.0 - 2.0 * share)
    longer = share * (theirs.end(turn) - end)
    with np.errstate(invalid="ignore"):
        wider = theirs.radius(at + longer, turn) - own.radius(at, turn)
    spare = _SPARE * np.clip(1.0 - (end - at) / _EDGE, 0.0, 1.0) if cut else np.zeros(len(at))
    wider = share * np.where(np.isfinite(wider), wider, 0.0) + spare
    return point + longer[:, None] * way + wider[:, None] * own.out(turn), share, spare


def _details(limb: Limb, cut: Cut, position: np.ndarray, normal: np.ndarray, uv: np.ndarray) -> Tuple[Shell, Shell]:
    """(рукав, манжета рубашки)"""
    detail = islands(np.column_stack([position, uv]))
    arm = Shell(limb.fore, position, normal, np.ones(len(detail), bool))

    def seen(at: np.ndarray, turn: np.ndarray, besides: int = -1) -> int:
        hit = arm.look(at, turn)
        found = detail[3 * hit.triangle[np.isfinite(hit.height)]]
        return np.bincount(found[found != besides]).argmax() if (found != besides).any() else -1

    at, turn = (a.ravel() for a in np.meshgrid(np.arange(*cut.middle, 0.05) * limb.length, _TURNS))
    number = seen(at, turn)
    jacket = Shell(limb.fore, position, normal, detail == number)
    at, turn = (a.ravel() for a in np.meshgrid(np.arange(*_BEYOND, _STEP), _TURNS))
    cuff = seen(at + jacket.end(turn), turn, number) if cut.shirt else -1
    return jacket, Shell(limb.fore, position, normal, detail == cuff)
