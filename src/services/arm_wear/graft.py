"""Срастить с родной рукой то, что осталось от вещи с кожей

Рука персонажа толще модели рук, и копия его кожи подходила к родной кисти
ступенькой. Её край садится на кисть, а дальше вещь своей формы. Мелочь,
что лежала на снятой коже, вроде скоб, опускается вместе с ней
"""

from __future__ import annotations

from dataclasses import replace
from typing import List, NamedTuple, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Body, Links, blend_links
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.surface import BELL, along, around, border, halve, islands, nearest, samples, unit

_REACH = 2.5                # до родной кожи дальше - край кончается не у неё
_WRIST = 5.0                # от кисти до края, который с ней встречается
_TAPER = 4.0                # на такой длине копия сходит на кисть
_FADE = 6.0                 # а на такой перенимает её цвет
_LIFT = 0.03
_EVEN = 1.0                 # у края треугольники не крупнее
_PASSES = 4
_SHADE = 0.6                # у самого края рисунок - тень от перчатки персонажа
_SMALL = 5.0
_ON_SKIN = 1.0
_AROUND = 4
_FINE = 0.3


class Ground(NamedTuple):
    """Родная кожа: точки по всей поверхности и её треугольники"""
    point: np.ndarray
    way: np.ndarray
    uv: np.ndarray
    tri: np.ndarray
    tri_way: np.ndarray
    corner: np.ndarray          # углы треугольников подряд
    links: List[Links]          # и их кости


def ground(bodies: Sequence[Body], native: Sequence[np.ndarray]) -> Ground:
    tri, way, uv = (np.concatenate([getattr(b, name).reshape(len(b.material), 3, -1)[free]
                                    for b, free in zip(bodies, native)]) for name in ("position", "normal", "uv"))
    links = [own for b, free in zip(bodies, native) for own, bare in zip(b.links, np.repeat(free, 3)) if bare]
    return Ground(*samples(tri, way, uv), tri, way, tri.reshape(-1, 3), links)


def rim(position: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """Точки вдоль открытых краёв у треугольников `rows`"""
    edge = border(position)
    start, end = position[edge[rows[edge[:, 0] // 3]]].transpose(1, 0, 2)
    count = max(int(np.ceil(np.linalg.norm(end - start, axis=1).max(initial=0) / _FINE)), 1)
    part = np.linspace(0.0, 1.0, count + 1)[None, :, None]
    return (start[:, None] * (1 - part) + end[:, None] * part).reshape(-1, 3)


def shade(point: np.ndarray, edge: np.ndarray) -> np.ndarray:
    """1 у края `edge`, дальше ничего"""
    return _ease(1.0 - nearest(point, edge, 1)[1][:, 0] / _SHADE) if len(edge) else np.zeros(len(point))


def meeting(piece: Piece, rows: np.ndarray, skin: Ground, hands: np.ndarray) -> np.ndarray:
    """Где край треугольников `rows` встречается с родной кожей. `hands` - места кистей"""
    edge = rim(piece.position, rows)
    if not len(edge):
        return edge
    return edge[(nearest(edge, skin.point, 1)[1][:, 0] < _REACH) & (nearest(edge, hands, 1)[1][:, 0] < _WRIST)]


def refine(piece: Piece, edge: np.ndarray) -> Tuple[Piece, np.ndarray]:
    """(вещь мельче у края `edge`, из какого треугольника каждый новый):
    крупные треугольники не ложатся на круглое запястье"""
    parent = np.arange(len(piece.material))
    for _ in range(_PASSES):
        start = piece.position
        end = np.roll(start.reshape(-1, 3, 3), -1, 1).reshape(-1, 3)
        cut = ((np.linalg.norm(end - start, axis=1) > _EVEN)
               & (nearest((start + end) / 2, edge, 1)[1][:, 0] < _TAPER)).reshape(-1, 3)
        if not cut.any():
            break
        a, b, old = halve(cut)
        links = [piece.links[i] if i == j else blend_links([(piece.links[i], 1.0), (piece.links[j], 1.0)])
                 for i, j in zip(a.tolist(), b.tolist())]
        piece = replace(piece, position=(start[a] + start[b]) / 2, normal=unit(piece.normal[a] + piece.normal[b]),
                        uv=(piece.uv[a] + piece.uv[b]) / 2, links=links, material=piece.material[old],
                        grown=piece.grown[old],
                        under=piece.under[old])
        parent = parent[old]
    return piece, parent


def weld(piece: Piece, rows: np.ndarray, skin: Ground, edge: np.ndarray) -> Tuple[Piece, np.ndarray]:
    """(вещь, (T, 3) насколько угол рядом с родной кожей): край `edge`
    треугольников `rows` садится на неё"""
    near_hand = np.zeros((len(rows), 3))
    if not len(edge):
        return piece, near_hand
    corner = np.flatnonzero(np.repeat(rows, 3))
    point, way = piece.position[corner], piece.normal[corner]
    spot = nearest(edge, skin.point, 1)[0][:, 0]
    joined = skin.point[spot] + skin.way[spot] * _LIFT
    near, gap = nearest(point, edge, _AROUND)
    share = 1.0 / (gap + 0.05) ** 2
    share /= share.sum(1, keepdims=True)
    closest = gap.min(1)
    pull = _ease(1.0 - closest / _TAPER)[:, None]
    move = np.einsum("nk,nkc->nc", share, (joined - edge)[near])
    # Где кожа есть и под копией, та сходит на неё сама, а не вслед за краем
    height = along(point, -way, skin.tri, -skin.tri_way, _ON_SKIN, _REACH, nearest_layer=True).height
    under = np.isfinite(height)
    move[under] = way[under] * (_LIFT - height[under, None])
    # Граница родной кожи под копией рваная, и без этого запястье шло буграми
    even = np.empty_like(move)
    for part, close, gap2 in around(point, BELL * _EVEN):
        weight = np.exp(-gap2 / _EVEN ** 2)
        even[part] = weight @ move[close] / weight.sum(1, keepdims=True)
    move = even + (move - even) * _ease(1.0 - closest / _EVEN)[:, None]
    # По шву нормали у одной точки разные, и он расходился бы щелью
    _own, same, count = np.unique(point.round(3), axis=0, return_inverse=True, return_counts=True)
    move = np.stack([np.bincount(same.ravel(), move[:, k]) for k in range(3)], 1)[same.ravel()] / count[same.ravel(), None]
    piece = replace(piece, position=piece.position.copy(), normal=piece.normal.copy(), links=list(piece.links),
                    joined=joined)
    piece.position[corner] += move * pull
    piece.normal[corner] = unit(way * (1 - pull) + unit(np.einsum("nk,nkc->nc", share, skin.way[spot][near])) * pull)
    # Край гнётся с кистью, иначе в согнутом запястье он отходит от неё
    native = nearest(piece.position[corner], skin.corner, 1)[0][:, 0]
    for c, n, part in zip(corner.tolist(), native.tolist(), pull[:, 0].tolist()):
        if part > 0:
            piece.links[c] = blend_links([(piece.links[c], 1.0 - part), (skin.links[n], part)])
    near_hand[rows] = _ease(1.0 - closest / _FADE).reshape(-1, 3)
    return piece, near_hand


def settle(piece: Piece, drawn: np.ndarray, bodies: Sequence[Body]) -> Tuple[Piece, np.ndarray]:
    """(вещь, какие треугольники остаются): мелочь на снятой коже `drawn`
    опускается на родную руку, а за её концом пропадает"""
    position, stays = piece.position.copy(), np.ones(len(drawn), bool)
    bare, corner = np.repeat(drawn, 3), np.flatnonzero(np.repeat(~drawn, 3))
    if not len(corner) or not bare.any():
        return piece, stays
    skin, way = samples(position[bare].reshape(-1, 3, 3), piece.normal[bare].reshape(-1, 3, 3))
    arm = np.concatenate([b.position.reshape(-1, 3, 3) for b in bodies])
    arm_way = np.concatenate([b.normal.reshape(-1, 3, 3) for b in bodies])
    island = islands(position[corner])
    for i in np.unique(island):
        own = corner[island == i]
        if np.linalg.norm(np.ptp(position[own], axis=0)) > _SMALL:
            continue
        spot, gap = nearest(position[own], skin, 1)
        if gap.max() > _ON_SKIN:
            continue
        inward = -unit(way[spot[:, 0]])
        hit = along(skin[spot[:, 0]], inward, arm, -arm_way, _ON_SKIN, _SMALL, nearest_layer=True).height
        known = np.isfinite(hit)
        if known.mean() < 0.5:
            stays[own // 3] = False
        else:
            position[own] += (inward[known] * hit[known, None]).mean(0)
    return replace(piece, position=position), stays


def _ease(part: np.ndarray) -> np.ndarray:
    part = np.clip(part, 0.0, 1.0)
    return part * part * (3.0 - 2.0 * part)
