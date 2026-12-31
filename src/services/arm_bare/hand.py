"""Голая кисть под скелет и форму класса

Образец - левая рука инженера: в игре это единственная кисть, голая до локтя, с
ногтями, складками и своей картинкой. На руки класса она садится в два шага:
сначала каждая кость со своими вершинами встаёт на место кости класса, по длине
и толщине фаланги, потом поверхность доходит до перчатки, под которой была рука
"""

from __future__ import annotations

from dataclasses import replace
from typing import Dict, Mapping, NamedTuple, Tuple

import numpy as np

from src.services.arm_bare.mesh import Mesh, normals, other_side
from src.services.arm_wear.bend import FINGERS
from src.services.arm_wear.ink import pieces
from src.services.arm_wear.surface import nearest, samples, unit

_REACH = 0.3                # дальше стольких длин ладони перчатки не бывает
_BLUR = (0.45, 0.35, 0.28, 0.22, 0.18)     # по шагам, в длинах ладони
_SKIN = 0.06                # толщина перчатки
_LOOSE = (-0.35, 0.0)       # между этими местами от запястья, в длинах ладони, рука перестаёт идти по перчатке
_KNUCKLES = (0.5, 1.1)      # здесь перчатка сидит плотно, по ней видно размер руки
_TABLE = 64                 # строк таблицы каждого с каждым в куске


class Rest(NamedTuple):
    """Кости одной руки в покое, имена строчные"""
    world: Mapping[str, np.ndarray]
    side: str                       # "l" или "r"

    def at(self, bone: str) -> np.ndarray:
        return self.world[f"{bone}_{self.side}"][:3, 3]

    def along(self, bone: str) -> np.ndarray:
        """Куда смотрит кость: у левой руки против своей оси Y, у правой по ней"""
        way = self.world[f"{bone}_{self.side}"][:3, 1]
        return way / np.linalg.norm(way) * (-1 if self.side == "l" else 1)

    def past_wrist(self, points: np.ndarray) -> np.ndarray:
        """На сколько точка дальше запястья в сторону локтя"""
        return (self.at("bip_hand") - points) @ self.along("bip_lowerarm")

    def mirrored(self) -> "Rest":
        """Те же кости у другой руки. Оси у пары костей смотрят навстречу,
        поэтому отражаются обе стороны матрицы"""
        flip = np.diag([-1.0, 1.0, 1.0, 1.0])
        turn = np.diag([-1.0, -1.0, -1.0, 1.0])
        return Rest({other_side(b): flip @ m @ turn for b, m in self.world.items()}, other_side(f"_{self.side}")[-1])

    @property
    def palm(self) -> float:
        return float(np.linalg.norm(self.at("bip_middle_0") - self.at("bip_hand")))


def rest(joints, side: str) -> Rest:
    return Rest({j.name.lower(): j.world for j in joints.values()}, side)


def sides(joints: Mapping[int, Joint]) -> Dict[int, str]:
    """{кость: её рука}. Служебные кости рукава - по родителю"""
    out = {}
    for bone in joints:
        at = bone
        while at in joints and joints[at].name.lower()[-2:] not in ("_l", "_r"):
            at = joints[at].parent
        out[bone] = joints[at].name.lower()[-1] if at in joints else ""
    return out


def fit(donor: Mesh, own: Rest, to: Rest, glove: Mesh, skin: float = _SKIN) -> Mesh:
    """`glove` - кисть класса, какая она в игре: голая рука лежит под ней"""
    weight = donor.weight / donor.weight.sum(1, keepdims=True)
    moved = np.zeros_like(donor.position)
    for column, bone in enumerate(donor.bones):
        m = _wrist(donor, own, glove, to) if "arm" in bone else _carry(bone, donor, own, glove, to)
        moved += weight[:, column:column + 1] * (donor.position @ m[:3, :3].T + m[:3, 3])
    point, facing = samples(glove.position[glove.tri], glove.normal[glove.tri])
    facing = unit(facing)
    kin = _kin(donor)
    # У запястья перчатка бывает и с раструбом, и уже руки: у шпиона она сжата заранее
    tight = np.interp(own.past_wrist(donor.position) / own.palm, _LOOSE, (1.0, 0.0))
    for blur in _BLUR:
        moved = _settle(moved, donor.tri, point - facing * skin, facing, kin, tight, blur * to.palm, _REACH * to.palm)
    return replace(donor, position=moved, normal=normals(moved, donor.tri))


def _carry(bone: str, donor: Mesh, own: Rest, glove: Mesh, to: Rest) -> np.ndarray:
    """Перенос вершин одной кости: на сустав класса, с длиной и толщиной его фаланги"""
    part, finger, k = bone[:-2], bone.split("_")[1], bone[-3]
    if finger not in FINGERS:
        return _palm(own, to)
    if k == "2":
        long = [_phalanx(mesh, at, part)[0] for mesh, at in ((donor, own), (glove, to))]
    else:
        long = [np.linalg.norm(at.at(f"bip_{finger}_{int(k) + 1}") - at.at(part)) for at in (own, to)]
    across = [_phalanx(mesh, at, part)[1] for mesh, at in ((donor, own), (glove, to))]
    thick, size = across[1] / across[0], long[1] / long[0]
    return (to.world[f"{part}_{to.side}"] @ np.diag([thick, size, thick, 1.0])
            @ np.linalg.inv(own.world[f"{part}_{own.side}"]))


def _wrist(donor: Mesh, own: Rest, glove: Mesh, to: Rest) -> np.ndarray:
    """Начало предплечья: по его направлению, во столько же раз толще образца, во сколько ладонь"""
    thick = []
    for mesh, at in ((donor, own), (glove, to)):
        past = -at.past_wrist(mesh.position) / at.palm
        near = mesh.position[(past > _KNUCKLES[0]) & (past < _KNUCKLES[1])]
        thick.append(np.median(np.linalg.norm(np.cross(near - near.mean(0), at.along("bip_lowerarm")), axis=1)))
    turn = [at.world[f"bip_lowerarm_{at.side}"][:3, :3] for at in (own, to)]
    out = np.eye(4)
    out[:3, :3] = turn[1] @ turn[0].T * thick[1] / thick[0]
    out[:3, 3] = to.at("bip_hand") - out[:3, :3] @ own.at("bip_hand")
    return out


def _phalanx(mesh: Mesh, at: Rest, part: str) -> Tuple[float, float]:
    """(докуда доходит фаланга, её толщина)"""
    bone = f"{part}_{at.side}"
    own = mesh.position[mesh.weight.argmax(1) == mesh.bones.index(bone)] - at.at(part)
    way = at.along(part)
    along = own @ way
    return along.max(), float(np.median(np.linalg.norm(own - along[:, None] * way, axis=1)))


def _palm(own: Rest, to: Rest) -> np.ndarray:
    """Ладонь: лучшее растяжение по суставам, с которых начинаются пальцы"""
    at = [np.array([t.at("bip_hand"), *(t.at(f"bip_{f}_0") for f in FINGERS)]) for t in (own, to)]
    # Тыльная сторона суставами не задана: её толщина идёт за шириной ладони
    wide = [np.linalg.norm(a[2] - a[5]) for a in at]
    back = [unit(np.cross(a[3] - a[0], a[2] - a[5])[None])[0] * w for a, w in zip(at, wide)]
    a, b = (np.concatenate([p, p.mean(0) + n[None], p.mean(0) - n[None]]) for p, n in zip(at, back))
    m, *_rest = np.linalg.lstsq(np.concatenate([a, np.ones((len(a), 1))], 1), b, rcond=None)
    out = np.eye(4)
    out[:3] = m.T
    return out


def _kin(mesh: Mesh) -> np.ndarray:
    """(V, V) родство вершин: соседние пальцы друг друга не тянут"""
    of = [FINGERS.index(b.split("_")[1]) if b.split("_")[1] in FINGERS else len(FINGERS) for b in mesh.bones]
    group = np.zeros((len(mesh.weight), len(FINGERS) + 1))
    np.add.at(group.T, of, mesh.weight.T)
    return group @ group.T


def _settle(position: np.ndarray, tri: np.ndarray, point: np.ndarray, facing: np.ndarray, kin: np.ndarray,
            tight: np.ndarray, blur: float, reach: float) -> np.ndarray:
    """Один шаг к поверхности класса. Сдвиг у соседей общий, поэтому ногти и
    складки образца остаются"""
    normal = normals(position, tri)
    near, _gap = nearest(position, point, 12)
    way = point[near] - position[:, None]
    same = np.einsum("nkc,nc->nk", facing[near], normal)
    gap = np.linalg.norm(way, axis=2)
    cost = np.where((same > 0.4) & (gap < reach), gap + (1 - same), np.inf)
    best = cost.argmin(1)
    row = np.arange(len(position))
    found = np.isfinite(cost[row, best])
    # Вдоль поверхности не тянем: точка перчатки рядом - не та же точка руки
    lift = np.where(found, (way[row, best] * normal).sum(1), 0.0) * tight

    def pull(at: np.ndarray, kin: np.ndarray) -> np.ndarray:
        apart = ((at[:, None] - position) ** 2).sum(2) / blur ** 2
        return np.column_stack([np.exp(-apart * 4) * kin * found, (np.exp(-apart * 16) * kin).sum(1)])

    found = pieces(pull, position, kin, size=_TABLE)
    # Мелкие треугольники у ногтя не должны перевешивать всю фалангу
    share = found[:, :-1] / np.maximum(found[:, -1], 1e-9)
    return position + ((share @ (lift[:, None] * normal)) / np.maximum(share.sum(1), 1e-6)[:, None])
