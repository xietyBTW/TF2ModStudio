"""Рукав от своего края до конца модели рук

На персонаже край рукава уходит под туловище, в подмышку или под короткий
рукав самого класса. Модель рук там продолжается, и за краем вещи оставалась
полоса родной руки
"""

from __future__ import annotations

from dataclasses import fields, replace
from typing import Mapping

import numpy as np

from src.services.arm_wear.garment import Garment
from src.services.arm_wear.layers import Cloth
from src.services.arm_wear.limb import Limb
from src.services.arm_wear.surface import along, border, islands, nearest, rims, samples, unit

_BEYOND = 0.7               # за краем смотрим, что на персонаже дальше
_REACH = 3.0                # тело дальше от края его не прячет
_SUNK = 0.6                 # на столько край вещи бывает утоплен в самого персонажа
_ELBOW = 1.0                # кромка ближе к локтю - перчатка или налокотник
_SHIRT = 7.0                # столько от локтя до рукава футболки у скаута и пулемётчика
_NEXT = (0.4, 1.2)          # есть ли рукав дальше: складка кончается сразу за краем
_LEVEL = 1.0                # и не выше и не ниже края
_ASIDE = 0.4                # от края в сторону: крутой край задевал свою же ткань
_TURN = 12                  # долей круга вокруг руки
_AROUND = 5                 # столько занимает рукав, застёжка меньше
_STRETCH = 1.5              # до конца руки не дальше стольких длин куска, иначе это ремень
_WRAPS = 10                 # а отрезанный от туловища - почти весь круг
_PLATE = 0.22               # у наплечника срез короткий, он почти весь на руке
_TRIM = 3.0                 # отдельная деталь, что зашла на конец руки не дальше
_OUT = 0.7                  # насколько нормаль полосы смотрит от руки
_DEEP = 2.5                 # отсюда ниже края берётся рисунок полосы
_SMOOTH = 4
_SEAM = 0.3
_SPARE = 0.02
_DONE = 1e-3
_BLUR = 1.5


class Tail:
    """Один на класс. `limbs` - {сторона: рука}, `arm` - углы персонажа на руках,
    `bare` - у модели рук нет рукава футболки, как у персонажа"""

    def __init__(self, player: Garment, arm: np.ndarray, limbs: Mapping[str, Limb], bare: bool) -> None:
        self._limbs = limbs
        place = {b.name.lower(): b.world[:3, 3] for b in player.bones}
        self._up = {side: unit((place[f"bip_upperarm_{side}"] - place[f"bip_lowerarm_{side}"])[None])[0]
                    for side in limbs}
        self._body = player.position.reshape(-1, 3, 3), player.normal.reshape(-1, 3, 3)
        self._arm = tuple(a[arm[::3]] for a in self._body)
        self._shirt = _SHIRT if bare else np.inf

    def shreds(self, cloth: Cloth, side: np.ndarray, torn: np.ndarray) -> np.ndarray:
        """Треугольники лоскутов: от накидки или проймы жилета на плечо попадает
        только край, и без туловища он висит обрывком. `side` и `torn` как в `grow`"""
        out = np.zeros(len(cloth.material), bool)
        part = np.repeat(cloth.island, 3)
        cut = np.flatnonzero(np.bincount(part, torn) > _PLATE * np.bincount(part))
        for name, limb in self._limbs.items():
            mine = side == name
            low = np.full(cloth.island.max(initial=0) + 1, np.inf)
            np.minimum.at(low, part, np.where(mine, limb.along(cloth.position), np.inf))
            own = np.isin(cloth.island, cut) & mine.reshape(-1, 3).all(1) & (low[cloth.island] > 0)
            out |= own & ~_sleeves(cloth, mine, limb, _WRAPS)
        return out

    def trims(self, cloth: Cloth, side: np.ndarray) -> np.ndarray:
        """Треугольники каймы, которой вещь переходит в одежду самого персонажа:
        от неё на руку попадает уголок другого цвета. `side` как в `grow`"""
        detail = islands(np.column_stack([cloth.worn, cloth.uv]))[::3]
        part = replace(cloth, island=detail)
        out = np.zeros(len(detail), bool)
        for name, limb in self._limbs.items():
            at = np.where(side == name, limb.along(cloth.position), -np.inf).reshape(-1, 3)
            low = np.full(detail.max(initial=0) + 1, np.inf)
            np.minimum.at(low, detail, at.min(1))
            ends = np.isin(detail, detail[at.max(1) > limb.end - _DONE])
            ring = _sleeves(part, side == name, limb, _WRAPS)
            out |= ends & (low[detail] > limb.end - _TRIM) & ~ring
        return out & np.isin(cloth.island, cloth.island[~out])

    def grow(self, cloth: Cloth, side: np.ndarray, torn: np.ndarray) -> Cloth:
        """Ткань за краями рукава. `side` - на какой руке угол, `torn` - край,
        где рукав отрезан от туловища"""
        edge = border(cloth.position)
        cut, hidden = torn[edge].all(1), self._hidden(cloth, edge, side)
        out = []
        for name, limb in self._limbs.items():
            rows = np.flatnonzero((side[edge] == name).all(1))
            if not len(rows):
                continue
            at = limb.along(cloth.position)[edge[rows]]
            done = (at > limb.end - _DONE).all(1)
            up = _last(cloth, edge[rows], limb, _sleeves(cloth, side == name, limb))
            on = done | cut[rows] | (at.mean(1) > self._shirt)
            place = cloth.position[edge[rows]]
            rim = rims(place)
            far = np.bincount(rim, up * at.mean(1)) > _ELBOW * np.bincount(rim, up)
            size = up * np.linalg.norm(place[:, 1] - place[:, 0], axis=1)
            # Нетронутая кромка решает вся сразу: рукав, продолженный только из
            # подмышки, рвал родной
            whole = np.bincount(rim, size * (on | hidden[rows])) > 0.5 * np.bincount(rim, size)
            on = whole[rim] | _agreed(place.mean(1), on, size)
            rows = rows[on & far[rim] & up & ~done]
            rows = rows[~_straps(cloth, edge[rows], side == name, limb)]
            if len(rows):
                out.append(_strip(cloth, edge[rows], limb))
        if not out:
            return cloth.only(np.zeros(len(cloth.material), bool))
        return Cloth(*(np.concatenate([getattr(c, f.name) for c in out]) for f in fields(Cloth)))

    def _hidden(self, cloth: Cloth, edge: np.ndarray, side: np.ndarray) -> np.ndarray:
        """Края, за которыми руки персонажа не видно: она под одеждой или кончилась"""
        up = np.array([self._up.get(name, np.zeros(3)) for name in side[edge[:, 0]]]).reshape(-1, 3)
        point = cloth.worn[edge].mean(1) + up * _BEYOND
        way = unit(cloth.away[edge].sum(1))
        worn = cloth.worn.reshape(-1, 3, 3)
        own = worn, np.repeat(unit(cloth.away.reshape(-1, 3, 3).sum(1))[:, None], 3, 1)
        over = [np.isfinite(along(point, way, *over, -_SUNK, _REACH).height) for over in (self._body, own)]
        return over[0] | over[1] | np.isinf(along(point, way, *self._arm, _REACH, _SUNK).height)


def _sleeves(cloth: Cloth, mine: np.ndarray, limb: Limb, around: int = _AROUND) -> np.ndarray:
    """Треугольники кусков ткани, что охватывают руку, а не застёжек и нашивок.
    `mine` - углы этой руки"""
    corner = np.flatnonzero(mine & (limb.along(cloth.position) > 0))
    island = cloth.island[corner // 3]
    turn = np.floor(limb.angle(cloth.position[corner]) / (2 * np.pi) * _TURN).astype(int) % _TURN
    seen = np.unique(np.column_stack([island, turn]), axis=0)[:, 0]
    found, count = np.unique(seen, return_counts=True)
    return np.isin(cloth.island, found[count >= around])


def _straps(cloth: Cloth, edge: np.ndarray, mine: np.ndarray, limb: Limb) -> np.ndarray:
    """Края ремней: продолженный до плеча ремень с пряжкой заменял собой родной рукав"""
    count, part = cloth.island.max(initial=0) + 1, np.repeat(cloth.island, 3)
    at = limb.along(cloth.position)
    low, high, last = (np.full(count, v) for v in (np.inf, -np.inf, -np.inf))
    np.minimum.at(low, part[mine], at[mine])
    np.maximum.at(high, part[mine], at[mine])
    own = cloth.island[edge[:, 0] // 3]
    np.maximum.at(last, own, at[edge].mean(1))
    return (limb.end - last > _STRETCH * (np.minimum(high, limb.end) - low))[own]


def _last(cloth: Cloth, edge: np.ndarray, limb: Limb, sleeve: np.ndarray) -> np.ndarray:
    """Края рукава, за которыми к плечу его больше нет"""
    tri = [a.reshape(-1, 3, 3)[sleeve] for a in (cloth.position, cloth.normal)]
    more = np.ones(len(edge), bool)
    middle = cloth.position[edge].mean(1)
    run = unit(cloth.position[edge[:, 1]] - cloth.position[edge[:, 0]])
    aside = middle - cloth.position.reshape(-1, 3, 3)[edge[:, 0] // 3].mean(1)
    middle += unit(aside - run * (aside * run).sum(1, keepdims=True)) * _ASIDE
    for step in _NEXT:
        point = middle + limb.way * step
        more &= np.isfinite(along(point, unit(limb.across(point)), *tri, _LEVEL, _LEVEL).height)
    return sleeve[edge[:, 0] // 3] & ~more


def _agreed(middle: np.ndarray, goes: np.ndarray, size: np.ndarray) -> np.ndarray:
    """Решение, общее с соседями: иначе рукав продолжался бы полосами"""
    pull = np.exp(-(np.linalg.norm(middle[:, None] - middle, axis=2) / _BLUR) ** 2) * size
    return pull @ goes > 0.5 * pull.sum(1)


def _strip(cloth: Cloth, edge: np.ndarray, limb: Limb) -> Cloth:
    """Полоса ткани от краёв до конца руки"""
    a, b = edge.T
    corner = np.column_stack([b, a, a, b, a, b]).reshape(-1)
    far = np.tile([False, False, True, False, True, True], len(edge))
    position = np.where(far[:, None], limb.at_end(cloth.position[corner]), cloth.position[corner])
    # Рисунок ткани отражается от края: дальше на текстуре уже другая деталь.
    # Длинный кусок его растягивает, иначе отразилась бы и эмблема
    gap = np.linalg.norm(position - cloth.position[corner], axis=1)
    down = np.minimum(gap, np.minimum(limb.along(cloth.position[corner]), _DEEP))
    uv = np.where(far[:, None], _below(cloth, corner, down, limb.way), cloth.uv[corner])
    tri = np.repeat(a // 3, 2)
    # У подворота рукава нормаль смотрит вдоль руки
    normal = cloth.normal[corner]
    out_way = unit(limb.across(position))
    normal = unit(normal + out_way * np.maximum(_OUT - (normal * out_way).sum(1), 0.0)[:, None])
    out = Cloth(cloth.worn[corner], cloth.away[corner], position, normal, uv,
                cloth.weight[corner], cloth.material[tri], cloth.island[tri])
    side = position.reshape(-1, 3, 3)
    return out.only(np.linalg.norm(np.cross(side[:, 1] - side[:, 0], side[:, 2] - side[:, 0]), axis=1) > 1e-4)


def _below(cloth: Cloth, corner: np.ndarray, down: np.ndarray, way: np.ndarray) -> np.ndarray:
    """Развёртка той же детали ткани на `down` ниже углов. Не по самому
    крайнему треугольнику: у подмышки они тонкие и лежат на тёмной границе"""
    detail = islands(np.column_stack([cloth.worn, cloth.uv]))
    side = [np.linalg.norm(np.diff(a.reshape(-1, 3, a.shape[1]), axis=1), axis=2).sum(1).repeat(3)
            for a in (cloth.position, cloth.uv)]
    point = cloth.position[corner] - way * down[:, None]
    out = np.empty((len(corner), 2))
    for part in np.unique(detail[corner]):
        place, _normal, uv = samples(*(a[detail == part].reshape(-1, 3, a.shape[1])
                                       for a in (cloth.position, cloth.normal, cloth.uv)))
        mine = detail[corner] == part
        # За швом ткань рядом на руке, но далеко на развёртке
        scale = _SEAM * side[0][detail == part].sum() / max(side[1][detail == part].sum(), 1e-9)
        rows, gaps = nearest(np.column_stack([point[mine], cloth.uv[corner[mine]] * scale]),
                             np.column_stack([place, uv * scale]), _SMOOTH)
        pull = 1.0 / (gaps + _SPARE)
        out[mine] = (uv[rows] * pull[:, :, None]).sum(1) / pull.sum(1, keepdims=True)
    return out


def attached(tail: Cloth, cloth: Cloth) -> np.ndarray:
    """Какие треугольники `tail` держатся за край, что остался на виду"""
    known = {tuple(p) for p in cloth.position.round(3)}
    near = np.array([tuple(p) in known for p in tail.position.round(3)], bool)
    return near.reshape(-1, 3).any(1)
