"""Рукав на руке с часами: не дальше родного

На персонаже манжета длиннее, чем на модели рук. Часы сидят сразу за родной и
под такой манжетой пропадали целиком
"""

from __future__ import annotations

from dataclasses import replace
from typing import List, Mapping, Sequence

import numpy as np

from src.services.arm_wear.arms import Body, Joint
from src.services.arm_wear.layers import Cloth
from src.services.arm_wear.limb import Limb
from src.services.arm_wear.surface import below

#: Кость родного рукава. Рука под ним стоит на месте, пока он ездит
SLIDES = "sleeve_control"
_PALM = 4.0                 # кусок, что заходит на кисть дальше, - перчатка или кольцо
_THICKER = 0.35             # манжета вещи толще родной и вровень с ней задевала бы корпус часов
_CUFF = 2.0                 # манжета едет вверх целиком, ткань над ней собирается к локтю


class Sleeve:
    """Рукав руки `side`. Создаётся, пока он ещё родной"""

    def __init__(self, bodies: Sequence[Body], joints: Mapping[int, Joint], limb: Limb, side: str) -> None:
        self._limb, self._side = limb, side
        self._bones = below(joints, [f"bip_upperarm_{side}"])
        self._end = max((float(limb.down(body.position)[rows].max()) for body in bodies
                         if (rows := self._native(body)).any()), default=np.inf) - _THICKER

    def trim(self, bodies: Sequence[Body]) -> None:
        """Рукав рук, вытянутый под форму персонажа (sleeve), снова кончается у часов"""
        for body in bodies:
            rows = np.flatnonzero(self._native(body))
            for corner, place in zip(rows, self._pulled(body.position[rows])):
                body.move(corner, place, body.links[corner])

    def clear(self, cloth: Cloth, side: np.ndarray) -> Cloth:
        """Вещь, что не закрывает часы. `side` - на какой руке угол"""
        rows = self._on_arm(cloth.position, cloth.island, side == self._side)
        position = cloth.position.copy()
        position[rows] = self._pulled(position[rows])
        return replace(cloth, position=position)

    def _native(self, body: Body) -> np.ndarray:
        mine = np.array([max(own, key=lambda p: p[1])[0] in self._bones for own in body.links], bool)
        return self._on_arm(body.position, body.part, mine & np.repeat(~body.prop(), 3))

    def _on_arm(self, position: np.ndarray, piece: np.ndarray, mine: np.ndarray) -> np.ndarray:
        """Углы кусков, что лежат на предплечье, но не на ладони"""
        down = self._limb.down(position)
        found: List[int] = [i for i in np.unique(piece[mine.reshape(-1, 3).any(1)])
                            if 0.0 < down[np.repeat(piece == i, 3)].max() < self._limb.wrist + _PALM]
        return np.repeat(np.isin(piece, found), 3)

    def _pulled(self, position: np.ndarray) -> np.ndarray:
        down = self._limb.down(position)
        far = down.max(initial=0.0)
        if far <= self._end:
            return position
        move = np.interp(down, [0.0, far - _CUFF], [0.0, far - self._end])
        return position - move[:, None] * self._limb.front
