"""Отделяет от вещи кожу персонажа (см. charts, tattoo, graft)"""

from __future__ import annotations

from dataclasses import replace
from pathlib import PurePosixPath
from typing import List, Sequence, Tuple

import numpy as np

from src.services.arm_wear import charts, graft, tattoo
from src.services.arm_wear.arms import Body
from src.services.arm_wear.charts import Charts, Native, Pictures
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.garment import Garment
from src.services.arm_wear.skin import Skin

#: Начала имён моделей, где есть кожа. Список собран глазами: рыжая кожа
#: перчаток по цвету такая же
_HOLDS = ("dec22_motley_sleeves", "hwn2019_soviet_strongmann", "hwn_heavy_misc1", "sbox2014_heavy_gunshow",
          "sum24_pathfinder", "sum19_dynamite_abs", "sum22_hawaiian_hangover", "sum24_desk_engineer",
          "sum23_bushman")


def holds(model: str) -> bool:
    return PurePosixPath(model).stem.lower().startswith(_HOLDS)


def part(cloth: Garment, piece: Piece, bodies: Sequence[Body], prefix: str,
         item: Pictures, hand: Pictures) -> Tuple[Piece, List[Skin]]:
    """(вещь без снятой кожи, материалы кожи). Родные треугольники под рисунком
    получают его материал, у копии номера идут после `cloth.materials`"""
    native = Native(bodies, hand)
    if not native.found:
        return piece, []
    marks = charts.sort(cloth, piece, bodies, native, item)
    ground = graft.ground(bodies, native.bare)
    joint = graft.meeting(piece, marks.kept, ground, _hands(bodies[0]))
    if len(joint):
        piece, parent = graft.refine(piece, joint)
        marks = marks.split(parent)
    skins = _print(cloth, piece, bodies, native, marks, prefix)
    piece, stays = graft.settle(piece, marks.drawn, bodies)
    piece, near = graft.weld(piece, marks.kept, ground, joint)
    material, copies = _copies(cloth, piece, native, marks, near, prefix, len(skins))
    return _only(replace(piece, material=material), ~marks.drawn & stays), skins + copies


def _print(cloth: Garment, piece: Piece, bodies: Sequence[Body], native: Native, marks: Charts,
           prefix: str) -> List[Skin]:
    """Рисунки на родной коже"""
    tri, normal = piece.position.reshape(-1, 3, 3), piece.normal.reshape(-1, 3, 3)
    uv, edge = piece.uv.reshape(-1, 3, 2), graft.rim(piece.position, marks.drawn)
    out: List[Skin] = []
    for k in np.unique(piece.material[marks.inked]):
        mesh = piece.material == k
        # Продолжение рукава растянуто, рисунок с него шёл бы полосами
        rows = marks.inked & mesh & ~piece.grown
        for i, body in enumerate(bodies):
            made, native.bare[i] = tattoo.put(body, native.bare[i], tri[rows], normal[rows], uv[rows], edge,
                                              uv[marks.drawn & mesh], cloth.materials[k], f"{prefix}{len(out)}")
            out += made
    return out


def _copies(cloth: Garment, piece: Piece, native: Native, marks: Charts, near: np.ndarray, prefix: str,
            start: int) -> Tuple[np.ndarray, List[Skin]]:
    """(материал каждого треугольника, материалы кожи, что осталась у вещи)"""
    material, out = piece.material.copy(), []
    for glove, copy in ((False, marks.kept), (True, marks.holed)):
        for k in np.unique(piece.material[copy]):
            rows = copy & (piece.material == k)
            tone = marks.tone(rows, native)
            if not tone:
                continue
            number = start + len(out)
            material[rows] = len(cloth.materials) + number
            out.append(Skin(f"{prefix}{number}", cloth.materials[k], native.material,
                            native.places(piece.position[np.repeat(rows, 3)]), piece.uv.reshape(-1, 3, 2)[rows],
                            near[rows], tone, native.uv, glove))
    return material, out


def _only(piece: Piece, rows: np.ndarray) -> Piece:
    corner = np.repeat(rows, 3)
    return replace(piece, position=piece.position[corner], normal=piece.normal[corner], uv=piece.uv[corner],
                   links=[own for own, stays in zip(piece.links, corner) if stays],
                   material=piece.material[rows], grown=piece.grown[rows],
                   under=piece.under[rows])


def _hands(body: Body) -> np.ndarray:
    return np.array([j.world[:3, 3] for j in body.joints.values() if j.name.lower() in ("bip_hand_l", "bip_hand_r")])
