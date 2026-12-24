"""Меш голой руки: вершины без повторов, веса по именам костей"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Body, dense
from src.services.arm_wear.garment import Garment
from src.services.arm_wear.surface import unit


@dataclass(frozen=True)
class Mesh:
    position: np.ndarray            # (V, 3)
    normal: np.ndarray              # (V, 3)
    tri: np.ndarray                 # (T, 3)
    uv: np.ndarray                  # (T, 3, 2): на шве развёртки у вершины их несколько
    bones: Tuple[str, ...]
    weight: np.ndarray              # (V, B)

    def only(self, keep: np.ndarray) -> "Mesh":
        """Часть треугольников, вершины без дела убраны"""
        used, tri = np.unique(self.tri[keep], return_inverse=True)
        return replace(self, position=self.position[used], normal=self.normal[used], weight=self.weight[used],
                       tri=tri.reshape(-1, 3), uv=self.uv[keep])

    def renamed(self, name: Callable[[str], str]) -> "Mesh":
        """Веса на других костях, у одинаковых имён вместе"""
        fresh = [name(b) for b in self.bones]
        bones = tuple(dict.fromkeys(fresh))
        return replace(self, bones=bones, weight=np.stack(
            [self.weight[:, [n == b for n in fresh]].sum(1) for b in bones], 1))

    def mirrored(self) -> "Mesh":
        """Та же рука с другой стороны"""
        flip = np.array([-1.0, 1.0, 1.0])
        return replace(self, position=self.position * flip, normal=self.normal * flip,
                       tri=self.tri[:, ::-1], uv=self.uv[:, ::-1],
                       bones=tuple(other_side(b) for b in self.bones))


def other_side(bone: str) -> str:
    return bone[:-1] + {"l": "r", "r": "l"}[bone[-1]] if bone[-2:] in ("_l", "_r") else bone


def take(body: Body, rows: np.ndarray) -> Mesh:
    """Треугольники `rows` модели рук"""
    corner = np.repeat(rows, 3)
    order = list(body.joints)
    return _welded(body.position[corner], body.normal[corner], body.uv[corner],
                   dense([own for own, stays in zip(body.links, corner) if stays], order),
                   [body.joints[b].name.lower() for b in order])


def worn(garment: Garment, material: str) -> Mesh:
    """Часть игровой модели из одного материала"""
    corner = np.repeat(garment.material == garment.materials.index(material), 3)
    weight = np.zeros((corner.sum(), len(garment.bones)))
    for bone, own in zip(garment.bone[corner].T, garment.weight[corner].T):
        np.add.at(weight, (np.arange(len(weight)), bone), own)
    return _welded(garment.position[corner], garment.normal[corner], garment.uv[corner], weight,
                   [b.name.lower() for b in garment.bones])


def _welded(position: np.ndarray, normal: np.ndarray, uv: np.ndarray, weight: np.ndarray,
            names: Sequence[str]) -> Mesh:
    spot, first, back = np.unique(position.round(4), axis=0, return_index=True, return_inverse=True)
    used = weight.any(0)
    tri = back.reshape(-1, 3)
    whole = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 2] != tri[:, 0])
    return Mesh(spot, normal[first], tri[whole], uv.reshape(-1, 3, 2)[whole],
                tuple(n for n, u in zip(names, used) if u), weight[first][:, used])


def normals(position: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Гладкие нормали: у вершины среднее по углам её треугольников"""
    at = position[tri]
    out = np.zeros_like(position)
    way = unit(np.cross(at[:, 1] - at[:, 0], at[:, 2] - at[:, 0]))
    for k in range(3):
        a, b = unit(at[:, (k + 1) % 3] - at[:, k]), unit(at[:, (k + 2) % 3] - at[:, k])
        np.add.at(out, tri[:, k], way * np.arccos((a * b).sum(1).clip(-1, 1))[:, None])
    return unit(out)


def loops(tri: np.ndarray) -> Sequence[np.ndarray]:
    """Открытые края по порядку обхода, длинный первым"""
    edge = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    known = set(map(tuple, edge.tolist()))
    after = {a: b for a, b in edge.tolist() if (b, a) not in known}
    out = []
    while after:
        start, at = next(iter(after.items()))
        del after[start]
        ring = [start]
        while at in after:
            ring.append(at)
            at = after.pop(at)
        out.append(np.array(ring))
    return sorted(out, key=len, reverse=True)
