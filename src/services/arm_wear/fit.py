"""Посадка косметики на руки: перенос меша на скелет рук

Путь тот же, что в игре: косметика садится на персонажа по именам костей. А с
персонажа на модель рук вершина едет за своей костью. Стоят они почти в одной
позе покоя, но оси костей и сами суставы у рук свои (у пиро сдвинуты на 5
юнитов), поэтому положение берётся у сустава рук, а разворот считается после
того, как оси приведены к одному порядку. Размер вещи не меняется, даже если
рука толще персонажа: лишнее прячет `tuck`
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import permutations, product
from typing import List, Mapping, Optional, Sequence, Tuple

import numpy as np

from src.services.arm_wear import sleeve
from src.services.arm_wear.arms import Body, Links, dense
from src.services.arm_wear.bend import FINGERS, Bend
from src.services.arm_wear.cuff import Cuff
from src.services.arm_wear.garment import Garment
from src.services.arm_wear.layers import Cloth, Layers
from src.services.arm_wear.limb import Limb
from src.services.arm_wear.tail import Tail, attached
from src.services.arm_wear.surface import (
    SHOULDERS, along, below, from_axis, islands, nearest, samples, sections, skinned, unit)
from src.services.arm_wear.watch import Sleeve

#: Меньшую долю веса на руке держит туловище: такой кусок остаётся у шапки
_ON_ARM = 0.5
_BULGE = 1.0                # толще персонажа руки не больше чем на столько
_SMOOTH = 12                # по скольким точкам персонажа считать толщину
_BLUR = 1.0
#: Руки без рукава до самого плеча, на персонаже он есть
_BARE = ("scout_hands", "hvyweapon_hands")


@dataclass
class Piece:
    """Косметика на скелете рук, углы треугольников подряд"""
    position: np.ndarray
    normal: np.ndarray
    uv: np.ndarray
    links: List[Links]                     # кости рук
    material: np.ndarray                   # номер материала Garment
    over: List[Tuple[str, int]]            # детали рук поверх вещи: (файл, Body.part)
    limbs: Mapping[str, Limb] = field(default_factory=dict)     # {сторона: рука}
    grown: Optional[np.ndarray] = None     # какие треугольники - продолжение рукава (tail)
    joined: Optional[np.ndarray] = None    # точки, где кожа вещи срослась с родной (graft)
    under: Optional[np.ndarray] = None     # какие треугольники не надеты на рукав из Body.alike

    def __post_init__(self) -> None:
        if self.under is None:
            self.under = np.zeros(len(self.material), bool)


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
    """Как пространство персонажа ложится на модель рук. Один на класс. `watch` -
    на какой руке часы"""

    def __init__(self, player: Garment, bodies: Sequence[Body], watch: str = "") -> None:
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
        self._limbs = {side: limb for side in "lr" if (limb := self._hold_limb(player, arm, side))}
        self._watch = Sleeve(bodies, self.joints, self._limbs[watch], watch) if watch in self._limbs else None
        if any(map(sleeve.cut_of, bodies)):
            corner, weight = self.on_arm(player.bone, player.weight)
            seat = self._move(player.position[corner], player.normal[corner], player.bone[corner], weight)
            for limb in self._limbs.values():
                sleeve.widen(bodies, limb, (*seat, player.uv[corner]))
        if self._watch:
            self._watch.trim(bodies)
        self._cuff = Cuff(bodies, self.joints, self._limbs)
        self._bend = Bend(bodies)
        self._layers = self._player_layers(player)
        self._tail = Tail(player, self.on_arm(player.bone, player.weight)[0], self._limbs,
                          any(name.lower() in _BARE for b in bodies for name in b.material))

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

    def _hold_limb(self, player: Garment, arm: Mapping[str, int], side: str) -> Optional[Limb]:
        if not all(f"bip_{part}_{side}" in arm for part in ("upperarm", "lowerarm", "hand")):
            return None
        limb = Limb(samples(*self._surface())[0], {name: self.joints[b] for name, b in arm.items()}, side)
        corner, weight = self.on_arm(player.bone, player.weight)
        body = self._move(player.position[corner], player.normal[corner], player.bone[corner], weight)
        beyond = {part: below(self.joints, [f"bip_{part}_{side}"]) for part in ("upperarm", "lowerarm", "hand")}
        for part, step in limb.steps(samples(*(a.reshape(-1, 3, 3) for a in body))[0]).items():
            bones = beyond[part] - beyond["lowerarm" if part == "upperarm" else "hand"]
            rows = np.isin(self.target, list(bones))
            self.carry[rows] = step @ self.carry[rows]
        return limb if limb.upper else None

    def _surface(self) -> Tuple[np.ndarray, np.ndarray]:
        """Треугольники рук и их нормали, без ракеты и прочего в кулаке"""
        return tuple(np.concatenate([a.reshape(-1, 3, 3)[~b.prop()] for a, b in zip(corners, self.bodies)])
                     for corners in ([b.position for b in self.bodies], [b.normal for b in self.bodies]))

    def _player_layers(self, player: Garment) -> Layers:
        corner, weight = self.on_arm(player.bone, player.weight)
        position, normal = player.position[corner], player.normal[corner]
        seat, seat_normal = self._move(position, normal, player.bone[corner], weight)
        alike = {(b.path, part): how.inner for b in self.bodies for part, how in b.alike.items()}
        return Layers(position, normal, seat + self._bulge(seat, seat_normal), self._bend, alike)

    def _bulge(self, point: np.ndarray, normal: np.ndarray) -> np.ndarray:
        """На сколько руки толще персонажа вокруг каждой его точки. Без этого не
        понять, какого слоя персонажа у модели рук нет"""
        _u, first = np.unique(point.round(3), axis=0, return_index=True)
        height = along(point[first], normal[first], *self._surface(), _BULGE, _BULGE, nearest_layer=True).height
        known = np.isfinite(height)
        if not known.any():
            return np.zeros_like(point)
        push = normal[first][known] * height[known, None]
        rows, gaps = nearest(point, point[first][known], _SMOOTH)
        pull = np.exp(-((gaps - gaps.min(1, keepdims=True)) / _BLUR) ** 2)
        return (push[rows] * pull[:, :, None]).sum(1) / pull.sum(1, keepdims=True)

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
        away = unit(from_axis(worn, self._home[bone[np.arange(len(bone)), weight.argmax(1)]], self._bones))
        position, normal = self._move(worn, normal, bone, weight)
        own = dense([[(t, w) for t, w in zip(self.target[b], share) if w > 0] for b, share in zip(bone, weight)],
                    self._bend.order)
        side = self._side(own)
        position, whole = self._cut(position, side)
        cloth = Cloth(worn, away, position, normal, garment.uv[corner], own, garment.material[corner[::3]],
                      islands(worn)[::3])
        torn = _torn(garment.position, corner)
        trim = self._tail.trims(cloth, side)
        rest = np.repeat(~trim, 3)
        whole &= ~trim & ~self._tail.shreds(cloth, side, torn)
        torn[rest] |= _torn(worn, rest)
        if not whole.any():
            return None
        kept = np.repeat(whole, 3)
        cloth = self._cuff.reach(cloth.only(whole), side[kept])
        if self._watch:
            cloth = self._watch.clear(cloth, side[kept])
        tail = self._tail.grow(cloth, side[kept], torn[kept])
        cloth, over, under = self._layers.hide(cloth)
        if not len(cloth.position):
            return None
        own = len(cloth.material)
        cloth = cloth.join(tail.only(attached(tail, cloth)))
        return Piece(cloth.position, cloth.normal, cloth.uv, self._bend.follow(cloth.position, cloth.weight),
                     cloth.material, over, self._limbs, np.arange(len(cloth.material)) >= own,
                     under=np.isin(cloth.island, under))

    def _side(self, own: np.ndarray) -> np.ndarray:
        """На какой руке угол, пусто - на кисти"""
        section = sections(self.joints)
        out = np.full(len(own), "", "U1")
        for side in self._limbs:
            bones = np.array([section.get(b) == f"arm_{side}" for b in self._bend.order])
            out[own[:, bones].sum(1) > 0.5] = side
        return out

    def _cut(self, position: np.ndarray, side: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(места, какие треугольники остались) рукава, обрезанного по концу модели рук"""
        stays = np.ones(len(position), bool)
        for name, limb in self._limbs.items():
            position, rest = limb.cut(position, side == name)
            stays &= rest
        return position, stays.reshape(-1, 3).any(1)


def _torn(position: np.ndarray, corner: np.ndarray) -> np.ndarray:
    """Углы на срезе: по ним рукав продолжался на туловище"""
    spot = np.unique(position.round(3), axis=0, return_inverse=True)[1].reshape(-1)
    return np.isin(spot[corner], spot[~corner])


def _climb(bones, start: int, known: Mapping[str, int]) -> int:
    """Ближайшая кость с именем из `known`: сама или предок, -1 - такой нет"""
    while start >= 0 and bones[start].name.lower() not in known:
        start = bones[start].parent
    return start
