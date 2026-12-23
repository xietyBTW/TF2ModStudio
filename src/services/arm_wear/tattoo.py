"""Рисунок вещи на родной коже рук: родные треугольники получают её развёртку"""

from __future__ import annotations

from typing import List, Tuple

import numpy as np

from src.services.arm_wear import graft
from src.services.arm_wear.arms import Body
from src.services.arm_wear.skin import Skin
from src.services.arm_wear.surface import along, unit

_FAR = 6.0
_JUMP = 0.05                        # углы треугольника так далеко на развёртке - между ними шов
_STEP = 0.1                         # мельче у шва не режем


def put(body: Body, free: np.ndarray, tri: np.ndarray, normal: np.ndarray, uv: np.ndarray, edge: np.ndarray,
        sheet: np.ndarray, mesh: str, prefix: str) -> Tuple[List[Skin], np.ndarray]:
    """Даёт родной коже под вещью её развёртку. `edge` - открытый край вещи,
    `sheet` - вся её кожа на картинке.
    Вторым - какая кожа осталась чистой"""
    free = _split_seams(body, free, tri, normal, uv)
    rows = np.flatnonzero(free)
    item, found = _under(body, rows, tri, normal, uv)
    rows, item = rows[found], item[found]
    names, own = np.array(body.material)[rows], body.uv.reshape(-1, 3, 2)[rows].copy()
    near = graft.shade(body.position.reshape(-1, 3, 3)[rows].reshape(-1, 3), edge).reshape(-1, 3)
    out = []
    for hand in dict.fromkeys(names.tolist()):
        mine = names == hand
        out.append(Skin(f"{prefix}_{len(out)}", mesh, hand, own[mine], item[mine], near[mine], sheet=sheet))
        for t, place in zip(rows[mine].tolist(), item[mine]):
            body.material[t] = out[-1].name
            for c in range(3):
                body.wrap(3 * t + c, place[c])
    free[rows] = False
    return out, free


def _split_seams(body: Body, free: np.ndarray, tri: np.ndarray, normal: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Мельчит родную кожу вдоль шва развёртки вещи: рисунок через него шёл бы
    с пропуском. Возвращает `free` для новых треугольников"""
    marked = [name for name in body.material]
    body.material = [f"{int(ok)}{name}" for ok, name in zip(free, marked)]

    def wanted(start: np.ndarray, end: np.ndarray) -> np.ndarray:
        rows = np.array([name[0] == "1" for name in body.material])
        place = np.full((len(start), 2), np.nan)
        corner = np.repeat(rows, 3)
        spot = along(start[corner], body.normal[corner], tri, normal, _FAR, _FAR, nearest_layer=True)
        place[corner] = np.where(np.isfinite(spot.height)[:, None],
                                 np.einsum("ns,nsk->nk", spot.where, uv[spot.triangle]), np.nan)
        ends = np.roll(place.reshape(-1, 3, 2), -1, 1).reshape(-1, 2)
        length = np.linalg.norm(end - start, axis=1)
        with np.errstate(invalid="ignore"):
            return (np.abs(ends - place).max(1) > _JUMP) & (length > _STEP)

    body.refine(wanted)
    free = np.array([name[0] == "1" for name in body.material])
    body.material = [name[1:] for name in body.material]
    return free


def _under(body: Body, rows: np.ndarray, tri: np.ndarray, normal: np.ndarray,
           uv: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """(R, 3, 2) развёртка вещи над треугольниками `rows` и есть ли она там"""
    corner = (3 * rows[:, None] + np.arange(3)).ravel()
    point, way = body.position[corner].reshape(-1, 3, 3), body.normal[corner].reshape(-1, 3, 3)
    middle = along(point.mean(1), unit(way.mean(1)), tri, normal, _FAR, _FAR, nearest_layer=True)
    # Углы на плоскости одного куска, а где шва рядом нет - точно по своему месту
    item = np.einsum("tcs,tsk->tck", _shares(point, tri[middle.triangle]), uv[middle.triangle])
    spot = along(point.reshape(-1, 3), way.reshape(-1, 3), tri, normal, _FAR, _FAR, nearest_layer=True)
    exact = np.einsum("ns,nsk->nk", spot.where, uv[spot.triangle]).reshape(-1, 3, 2)
    near = np.isfinite(spot.height).reshape(-1, 3) & (np.abs(exact - item).max(2) < _JUMP)
    return np.where(near[..., None], exact, item), np.isfinite(middle.height)


def _shares(point: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """(T, C, 3) доли углов треугольника у точек его плоскости, и за его краем"""
    a, b = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    away = point - tri[:, :1]
    aa, ab, bb = (a * a).sum(1), (a * b).sum(1), (b * b).sum(1)
    pa, pb = np.einsum("tck,tk->tc", away, a), np.einsum("tck,tk->tc", away, b)
    whole = np.maximum(aa * bb - ab * ab, 1e-12)[:, None]
    u, v = (pa * bb[:, None] - pb * ab[:, None]) / whole, (pb * aa[:, None] - pa * ab[:, None]) / whole
    return np.stack([1.0 - u - v, u, v], 2)
