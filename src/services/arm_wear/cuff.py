"""Манжета, что уходит в перчатку

На персонаже она кончается под перчаткой, а у модели рук перчатка сидит чуть
иначе. Край то доходил до неё, то нет, и в щели белел родной рукав медика
"""

from __future__ import annotations

from dataclasses import replace
from typing import Mapping, Optional, Sequence

import numpy as np

from src.services.arm_wear.arms import Body, Joint
from src.services.arm_wear.layers import Cloth
from src.services.arm_wear.limb import Limb
from src.services.arm_wear.surface import below, border, rims, samples, unit

_BINS = 24                  # долей круга вокруг руки
_MEETS = 0.6                # край не дальше от кромки перчатки метит в неё
_INTO = 0.5                 # на столько манжета заходит внутрь
_TO_HAND = 0.5              # край смотрит к кисти, а не вбок


class Cuff:
    """Один на класс. `limbs` - {сторона: рука}"""

    def __init__(self, bodies: Sequence[Body], joints: Mapping[int, Joint], limbs: Mapping[str, Limb]) -> None:
        self._limbs = limbs
        self._rims = {side: rim for side, limb in limbs.items()
                      if (rim := _glove(bodies, below(joints, [f"bip_lowerarm_{side}"]), limb)) is not None}

    def reach(self, cloth: Cloth, side: np.ndarray) -> Cloth:
        """Ткань, чьи манжеты дотянуты под перчатку. `side` - на какой руке угол"""
        edge = border(cloth.position)
        position = cloth.position.copy()
        spot = np.unique(position.round(3), axis=0, return_inverse=True)[1].reshape(-1)
        for name, rim in self._rims.items():
            limb = self._limbs[name]
            own = edge[(side[edge] == name).all(1)]
            if not len(own):
                continue
            to_hand = -_faces(cloth.position, own) @ limb.way
            gap = limb.along(cloth.position) - rim[_bin(limb, cloth.position)]
            loop = rims(cloth.position[own])
            for i in np.unique(loop):
                corner = own[loop == i].reshape(-1)
                if (to_hand[loop == i].mean() > _TO_HAND and abs(np.median(gap[corner])) < _MEETS
                        and _wraps(limb.angle(cloth.position[corner]))):
                    move = np.zeros(spot.max() + 1)
                    np.maximum.at(move, spot[corner], gap[corner] + _INTO)
                    position -= limb.way * move[spot][:, None]
        return replace(cloth, position=position)


def _wraps(angle: np.ndarray) -> bool:
    """Кромка охватывает руку, а не лежит на ней заплаткой"""
    angle = np.sort(angle)
    return np.diff(angle, append=angle[0] + 2 * np.pi).max() < np.pi / 2


def _bin(limb: Limb, point: np.ndarray) -> np.ndarray:
    return np.floor(limb.angle(point) / (2 * np.pi) * _BINS).astype(int) % _BINS


def _faces(position: np.ndarray, edge: np.ndarray) -> np.ndarray:
    """Куда от своего треугольника смотрят края"""
    a, b = position[edge[:, 0]], position[edge[:, 1]]
    out = (a + b) / 2 - position.reshape(-1, 3, 3)[edge[:, 0] // 3].mean(1)
    run = unit(b - a)
    return unit(out - run * (out * run).sum(1, keepdims=True))


def _glove(bodies: Sequence[Body], bones, limb: Limb) -> Optional[np.ndarray]:
    """Докуда вдоль руки доходит перчатка по каждому направлению. None - её нет,
    или это голая кожа до самого плеча"""
    cloud = []
    for body in bodies:
        mine = np.array([max(own, key=lambda p: p[1])[0] in bones for own in body.links]).reshape(-1, 3).all(1)
        mine &= np.array(["hand" in name.lower() for name in body.material], bool)
        if mine.any():
            tri = body.position.reshape(-1, 3, 3)[mine]
            cloud.append(samples(tri, tri)[0])
    if not cloud:
        return None
    point = np.concatenate(cloud)
    out = np.full(_BINS, -np.inf)
    np.maximum.at(out, _bin(limb, point), limb.along(point))
    return out if np.isfinite(out).all() and out.max() < 0 else None
