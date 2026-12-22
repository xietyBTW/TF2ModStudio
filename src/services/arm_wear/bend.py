"""Какими костями рук гнётся ткань

Сколько в вершине руки и сколько кисти, решает сама вещь, как в игре: раструб
манжеты висит над ладонью, а едет за предплечьем. Но костей скрутки (bip_wrist,
Sleeve_Control) косметика не знает, а локоть у модели рук гнётся по-своему,
поэтому внутри участка веса берутся у руки под тканью
"""

from __future__ import annotations

from typing import List, NamedTuple, Sequence

import numpy as np

from src.services.arm_wear.arms import Body, Links, dense, sparse
from src.services.arm_wear.surface import along, below, islands, nearest, samples, sections

FINGERS = ("thumb", "index", "middle", "ring", "pinky")
_COVER = 2.5                # слой руки над точкой не дальше этого прячет её


class Near(NamedTuple):
    height: np.ndarray          # над рукой вдоль её нормали
    gap: np.ndarray
    normal: np.ndarray
    part: np.ndarray            # номер в `Bend.parts`


class Bend:
    """Поверхность рук с весами. Одна на класс"""

    def __init__(self, bodies: Sequence[Body]) -> None:
        joints = bodies[0].joints
        self.order = list(joints)
        self._fingers = np.isin(self.order, list(below(joints, [f"bip_{f}_0_{s}" for f in FINGERS for s in "lr"])))
        section = sections(joints)
        self._sections = np.array([[section.get(b) == name for b in self.order]
                                   for name in sorted(set(section.values()))])
        position, normal, weight = (np.concatenate(a).reshape(-1, 3, a[0].shape[1]) for a in zip(
            *((b.position, b.normal, dense(b.links, self.order)) for b in bodies)))
        limb = (weight * (self._sections.any(0) & ~self._fingers)).any((1, 2))
        limb &= ~np.concatenate([b.prop() for b in bodies])
        position, normal, weight = position[limb], normal[limb], weight[limb]
        #: Детали рук: (файл, номер в нём)
        self.parts, part = np.unique([(i, p) for i, b in enumerate(bodies) for p in b.part],
                                     axis=0, return_inverse=True)
        self.parts = [(bodies[i].path, int(p)) for i, p in self.parts]
        part = part.reshape(-1)[limb]
        point, facing, weights, own = samples(position, normal, weight,
                                              np.repeat(part[:, None, None], 3, 1).astype(float))
        own = own[:, 0].round().astype(int)
        # Кожа под родным рукавом крутится сама по себе, ткань едет за рукавом.
        # Полоска этой кожи видна и у его края: кости, спрятанные почти целиком,
        # не в счёт
        above = along(point, facing, position, normal, -0.05, _COVER)
        top = np.isinf(above.height)
        other = ~top & (part[above.triangle] != own)
        covers, covered = (np.bincount(a[other], minlength=len(self.parts)) for a in (part[above.triangle], own))
        #: Лежит поверх других: раструб перчатки, рукав над кистью
        self.upper = covers > covered
        inner = weights[top].sum(0) < 0.5 * weights.sum(0)
        top &= weights[:, inner].sum(1) < 0.5
        self._point, self._normal, self._weight = point[top], facing[top], weights[top]
        self._part = own[top]

    def near(self, position: np.ndarray) -> Near:
        """Наружный слой руки рядом с точками"""
        point, back = np.unique(position.round(4), axis=0, return_inverse=True)
        row, gap = (a[back.reshape(-1), 0] for a in nearest(point, self._point, 1))
        normal = self._normal[row]
        return Near(((position - self._point[row]) * normal).sum(1), gap, normal, self._part[row])

    def follow(self, position: np.ndarray, own: np.ndarray) -> List[Links]:
        """Веса ткани, посаженной на руки. `own` - её собственные, по столбцам `order`"""
        point, back = np.unique(position.round(3), axis=0, return_inverse=True)
        back = back.reshape(-1)
        share = np.zeros((len(point), len(self._sections)))
        np.add.at(share, back, own @ self._sections.T)
        share /= np.maximum(share.sum(1, keepdims=True), 1e-9)
        fresh = np.zeros((len(point), len(self.order)))
        for part, limb in enumerate(self._sections & ~self._fingers):
            todo = np.flatnonzero(share[:, part] > 1e-3)
            cloud = np.flatnonzero(self._weight[:, limb].sum(1) > 0.5)
            if len(todo) and len(cloud):
                fresh[todo] += share[todo, part, None] * self._inside(point[todo], cloud, limb)
        # Палец перчатки гнётся своими весами: у руки рядом соседний палец
        bent = own[:, self._fingers].sum(1)[:, None]
        fresh = fresh[back] * (1.0 - bent) + own * self._fingers
        for piece in _solid(position, own):
            fresh[piece] = fresh[piece].mean(0)
        return sparse(np.where(fresh.any(1)[:, None], fresh, own), self.order)

    def _inside(self, point: np.ndarray, cloud: np.ndarray, limb: np.ndarray) -> np.ndarray:
        """Веса руки рядом с точкой только по костям `limb`"""
        rows, gap = nearest(point, self._point[cloud], 4)
        weight = np.where(limb, self._weight[cloud], 0.0)
        out = np.einsum("nk,nkj->nj", 1.0 / np.maximum(gap, 0.05), weight[rows])
        return out / out.sum(1, keepdims=True)


def _solid(position: np.ndarray, weight: np.ndarray) -> List[np.ndarray]:
    """Связные куски, целиком сидящие на одной кости (пряжка, часы): углы каждого"""
    owner = islands(position)
    bone = np.where(weight.max(1) > 0.999, weight.argmax(1), -1)
    order = np.argsort(owner, kind="stable")
    pieces = np.split(order, np.flatnonzero(np.diff(owner[order])) + 1)
    return [rows for rows in pieces if bone[rows[0]] >= 0 and (bone[rows] == bone[rows[0]]).all()]
