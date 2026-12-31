"""Где голую кожу видно, а где её закрывает рукав или перчатка

Рука под рукавом длиннее, чем видно, и новая наколка вставала бы под ним. Здесь рука
поделена на клетки вдоль и вокруг, и клетка открыта, если выше кожи в ней ничего нет
"""

from __future__ import annotations

from typing import Dict, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from src.services.arm_bare import arm, hand
from src.services.arm_bare.looks.spot import marks
from src.services.arm_bare.strip import sides, sides_of
from src.services.arm_wear.arms import Body
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.surface import samples

_FROM, _STEP, _LONG, _ROUND = -9.0, 0.75, 38, 18      # вдоль руки, как у наколки, и вокруг
_NEAR = 0.6                 # до костяшки не дальше этого, как в looks.spot
_ALONG, _COS, _SIN, _FAR, _KNUCKLE = 3, 4, 5, 6, 8


class Side(NamedTuple):
    open: str                       # по клетке на знак, 1 - кожу видно: сначала вокруг, потом вдоль
    back: Optional[float]           # угол тыльной стороны кисти в градусах


def room(bodies: Sequence[Body], rows: Sequence[np.ndarray], keep: Sequence[np.ndarray], pieces: Sequence[Piece],
         build: arm.Build) -> Dict[str, object]:
    """`rows` - где у рук голая кожа, `keep` - что от рук осталось под вещами `pieces`"""
    joints = bodies[0].joints
    out: Dict[str, object] = {"from": _FROM, "step": _STEP, "round": _ROUND}
    of = [sides(b) for b in bodies]
    worn = [sides_of(p.links[::3], joints) for p in pieces]
    for name, s in (("left", "l"), ("right", "r")):
        if not any((r & (own == s)).any() for r, own in zip(rows, of)):
            out[name] = Side("0" * _LONG * _ROUND, None)._asdict()
            continue
        rest = hand.rest(joints, s)
        axis = arm.line(rest)._replace(bend=build.bend)

        def high(parts: Sequence[Tuple[np.ndarray, np.ndarray]]) -> Tuple[np.ndarray, np.ndarray]:
            """(от оси руки до верха каждой клетки, места)"""
            tall = np.full((_LONG, _ROUND), -np.inf)
            parts = [part for part in parts if len(part[0])]
            if not parts:
                return tall, np.zeros((0, 9))
            point = samples(*(np.concatenate(a) for a in zip(*parts)))[0]
            found = marks(rest, axis, point, *axis.ring(point))
            along = np.floor((found[:, _ALONG] - _FROM) / _STEP).astype(int)
            turn = np.arctan2(found[:, _SIN], found[:, _COS])
            mine = (along >= 0) & (along < _LONG)
            np.maximum.at(tall, (along[mine], np.floor((turn[mine] / np.pi + 1) / 2 * _ROUND).astype(int) % _ROUND),
                          found[mine, _FAR])
            return tall, found

        skin, found = high([_faces(b, k & r & (own == s)) for b, r, k, own in zip(bodies, rows, keep, of)])
        cloth, _found = high([*(_faces(b, k & ~r & (own == s) & ~b.prop()) for b, r, k, own in zip(bodies, rows, keep, of)),
                              *(_faces(p, own == s) for p, own in zip(pieces, worn))])
        knuckle = found[found[:, _KNUCKLE] < _NEAR] if len(found) else found
        back = np.degrees(np.arctan2(knuckle[:, _SIN].sum(), knuckle[:, _COS].sum())) if len(knuckle) else None
        seen = np.isfinite(skin) & (cloth < skin)
        out[name] = Side("".join("01"[int(v)] for v in seen.ravel()), None if back is None else round(float(back), 1))._asdict()
    return out


def _faces(mesh, rows: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """(углы, нормали) треугольников `rows` у рук или вещи"""
    return mesh.position.reshape(-1, 3, 3)[rows], mesh.normal.reshape(-1, 3, 3)[rows]
