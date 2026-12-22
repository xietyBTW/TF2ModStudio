"""Посадка косметики на руки: перенос меша на скелет рук

Путь тот же, что в игре: косметика садится на персонажа по именам костей. А с
персонажа на модель рук вершина едет за своей костью. Стоят они почти в одной
позе покоя, но оси костей и сами суставы у рук свои (у пиро сдвинуты на 5
юнитов), поэтому положение берётся у сустава рук, а разворот считается после
того, как оси приведены к одному порядку. Руки ещё и толще персонажа: на
столько же раздвигается ткань
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import permutations, product
from typing import List, Mapping, Optional, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Body, Links, dense
from src.services.arm_wear.bend import FINGERS, Bend
from src.services.arm_wear.garment import Garment
from src.services.arm_wear.layers import Cloth, Layers
from src.services.arm_wear.surface import SHOULDERS, along, below, from_axis, islands, nearest, skinned

#: Меньшую долю веса на руке держит туловище: такой кусок остаётся у шапки
_ON_ARM = 0.5
_BULGE = 1.0                # толще персонажа руки не больше чем на столько
_SMOOTH = 12                # по скольким точкам персонажа раздвигать ткань
_BLUR = 1.0


@dataclass
class Piece:
    """Косметика на скелете рук, углы треугольников подряд"""
    position: np.ndarray
    normal: np.ndarray
    uv: np.ndarray
    links: List[Links]                     # кости рук
    material: np.ndarray                   # номер материала Garment
    over: List[Tuple[str, int]]            # детали рук поверх вещи: (файл, Body.part)


def _axis_orders() -> np.ndarray:
    out = []
    for order in permutations(range(3)):
        for signs in product((1.0, -1.0), repeat=3):
            m = np.zeros((3, 3))
            m[range(3), order] = signs
            if np.linalg.det(m) > 0:
                out.append(m)
    return np.array(out)


_ORDERS = _axis_orders()


def _carry(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    """4x4: из места кости персонажа в место той же кости рук"""
    relative = target[:3, :3].T @ source[:3, :3]
    same_axes = _ORDERS[int(np.argmax((_ORDERS * relative).sum((1, 2))))]
    turn = target[:3, :3] @ same_axes @ source[:3, :3].T
    out = np.eye(4)
    out[:3, :3] = turn
    out[:3, 3] = target[:3, 3] - turn @ source[:3, 3]
    return out


def _turn(source: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Поворот, что лучше всего ведёт точки `source` в `target` (Кабш)"""
    u, _s, vt = np.linalg.svd((source - source.mean(0)).T @ (target - target.mean(0)))
    flip = np.diag([1.0, 1.0, np.sign(np.linalg.det(vt.T @ u.T))])
    return vt.T @ flip @ u.T


class Skin:
    """Как пространство персонажа ложится на модель рук. Один на класс"""

    def __init__(self, player: Garment, bodies: Sequence[Body]) -> None:
        self.bodies = list(bodies)
        self.joints = bodies[0].joints
        self._player = {b.name.lower(): i for i, b in enumerate(player.bones)}
        arm = {self.joints[b].name.lower(): b for b in below(self.joints, SHOULDERS)}
        count = len(player.bones)
        self.target = np.full(count, -1)            # кость персонажа -> кость рук
        self.carry = np.tile(np.eye(4), (count, 1, 1))
        self.worlds = np.array([b.world for b in player.bones])
        self._bones = dict(enumerate(player.bones))
        self._home = np.zeros(count, int)           # кость персонажа, что есть и у рук
        for i in range(count):
            at = _climb(player.bones, i, arm)
            if at >= 0:
                self._home[i] = at
                self.target[i] = arm[player.bones[at].name.lower()]
                self.carry[i] = _carry(player.bones[at].world, self.joints[self.target[i]].world)
        for side in "lr":
            self._hold_palm(player, arm, side)
        self._bulge(player)
        self._bend = Bend(bodies)
        self._layers = self._player_layers(player)

    def _hold_palm(self, player: Garment, arm: Mapping[str, int], side: str) -> None:
        """Ладонь садится по основаниям пальцев: сустав кисти у солдата сдвинут на
        3 юнита вдоль предплечья, а сама ладонь на месте"""
        names = [n for f in FINGERS if (n := f"bip_{f}_0_{side}") in arm and n in self._player]
        if len(names) < 3:
            return
        source = np.array([self.worlds[self._player[n]][:3, 3] for n in names])
        target = np.array([self.joints[arm[n]].world[:3, 3] for n in names])
        turn = _turn(source, target)
        palm = np.eye(4)
        palm[:3, :3] = turn
        palm[:3, 3] = target.mean(0) - turn @ source.mean(0)
        self.carry[self.target == arm[f"bip_hand_{side}"]] = palm

    def _bulge(self, player: Garment) -> None:
        """На сколько руки толще персонажа в каждой точке его рук"""
        corner, weight = self.on_arm(player.bone, player.weight)
        point, normal = self._move(player.position[corner], player.normal[corner],
                                   player.bone[corner], weight)
        _u, first = np.unique(point.round(3), axis=0, return_index=True)
        point, normal = point[first], normal[first]
        tri, tri_normal = (np.concatenate([a.reshape(-1, 3, 3)[~b.prop()] for a, b in zip(corners, self.bodies)])
                           for corners in ([b.position for b in self.bodies], [b.normal for b in self.bodies]))
        height = along(point, normal, tri, tri_normal, _BULGE, _BULGE, nearest_layer=True).height
        known = np.isfinite(height)
        self._skin = point[known]
        self._push = normal[known] * height[known, None]

    def _player_layers(self, player: Garment) -> Layers:
        corner, weight = self.on_arm(player.bone, player.weight)
        position, normal = player.position[corner], player.normal[corner]
        seat, _normal = self._move(position, normal, player.bone[corner], weight)
        return Layers(position, normal, seat + self._swell(seat), self._bend)

    def on_arm(self, bone: np.ndarray, weight: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(углы треугольников, что целиком на руке, их веса без туловища)"""
        weight = weight * (self.target[bone] >= 0)
        share = weight.sum(1)
        corner = np.repeat((share.reshape(-1, 3) >= _ON_ARM).all(1), 3)
        return corner, weight[corner] / share[corner, None]

    def _move(self, position, normal, bone, weight):
        return skinned(self.carry, position, normal, bone, weight)

    def seat(self, garment: Garment) -> Optional[Piece]:
        """Часть косметики, что лежит на руках. None - на руках ничего нет"""
        count = len(garment.bones)
        own = np.zeros(count, int)
        merge = np.tile(np.eye(4), (count, 1, 1))
        for i in range(count):
            at = _climb(garment.bones, i, self._player)
            if at < 0:
                own[i] = -1
                continue
            own[i] = self._player[garment.bones[at].name.lower()]
            merge[i] = self.worlds[own[i]] @ np.linalg.inv(garment.bones[at].world)
        lost = own[garment.bone] < 0
        bone = np.where(lost, 0, own[garment.bone])
        corner, weight = self.on_arm(bone, np.where(lost, 0.0, garment.weight))
        if not corner.any():
            return None
        bone = bone[corner]
        worn, normal = skinned(merge, garment.position[corner], garment.normal[corner],
                               garment.bone[corner], weight)
        away = from_axis(worn, self._home[bone[np.arange(len(bone)), weight.argmax(1)]], self._bones)
        position, normal = self._move(worn, normal, bone, weight)
        own = dense([[(t, w) for t, w in zip(self.target[b], share) if w > 0] for b, share in zip(bone, weight)],
                    self._bend.order)
        position = position + self._swell(position)
        cloth, over = self._layers.hide(Cloth(worn, away, position, normal, garment.uv[corner], own,
                                              garment.material[corner[::3]], islands(worn)[::3]))
        if not len(cloth.position):
            return None
        return Piece(cloth.position, cloth.normal, cloth.uv, self._bend.follow(cloth.position, cloth.weight),
                     cloth.material, over)

    def _swell(self, position: np.ndarray) -> np.ndarray:
        if not len(self._skin):
            return np.zeros_like(position)
        rows, gaps = nearest(position, self._skin, _SMOOTH)
        pull = np.exp(-((gaps - gaps.min(1, keepdims=True)) / _BLUR) ** 2)
        return (self._push[rows] * pull[:, :, None]).sum(1) / pull.sum(1, keepdims=True)


def _climb(bones, start: int, known: Mapping[str, int]) -> int:
    """Ближайшая кость с именем из `known`: сама или предок, -1 - такой нет"""
    while start >= 0 and bones[start].name.lower() not in known:
        start = bones[start].parent
    return start
