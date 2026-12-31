"""Вены как на живой руке: от костяшек по тылу кисти, двумя стволами по краям предплечья и
через сгиб локтя. Это одна сеть, она толще к локтю, а уже дальше уходит вглубь

Углы здесь в градусах от большого пальца к тылу кисти, у обеих рук одинаково: сгиб локтя
35, тыл запястья около 90, ладонь около -90. Места вдоль руки - см. Spot
"""

from __future__ import annotations

from typing import List, NamedTuple, Sequence, Tuple

import numpy as np

from src.services.arm_bare.looks.spot import Spot, step, unrolled
from src.services.arm_wear.surface import nearest

_FINE = 0.04                            # шаг точек линии
_POINTS = 80_000                        # стольких точек кожи хватает, чтобы вести по ней линию
_SNAP = 1.2                             # дальше от кожи точка остаётся, где была: там рука чем-то закрыта
_THIN, _JOIN = 0.07, 0.8               # тоньше этого конец вены свободный, а толстый входит в другую не дальше этого
_EDGE = 1.8                             # во столько раз вена с мягким краем шире своей толщины
_LIT = 0.15                             # на столько сбоку от вены светлая кромка
_CELL, _CELLS = 0.2, (320, 72, 72)     # клетка и сколько их вдоль руки и поперёк
_NEAR = 0.6                             # до костяшки не дальше этого
#: Стволы: (место вдоль руки, угол). Первый идёт со стороны большого пальца, второй - мизинца
_THUMB = (0.0, 50), (2.2, 32), (4.5, 36), (7.0, 54), (9.5, 72), (12.0, 84), (16.0, 92)
_LITTLE = (0.0, 165), (2.5, 194), (5.0, 232), (7.5, 278), (9.6, 316), (11.5, 330), (15.0, 325)
_MIDDLE = (0.5, -72), (3.0, -64), (5.5, -46), (7.6, -14)


class Line(NamedTuple):
    path: np.ndarray                    # (K, 3), см. unrolled
    wide: np.ndarray                    # (K,) половина толщины


def drawn(spot: Spot) -> np.ndarray:
    """(2, N) сами вены и светлая кромка рядом с ними, от 0 до 1"""
    out = np.zeros((2, len(spot.along)), np.float32)
    for left, kind in ((True, 40), (False, 41)):
        mine = np.flatnonzero(spot.left == left)
        if len(mine):
            place = unrolled(spot.along[mine], spot.turn[mine], spot.far[mine])
            arm = _Arm(place, spot.knuckle[mine], 1 if spot.true_left[mine[0]] else -1)
            out[:, mine] = _laid(place, _net(arm, spot.dice(kind)))
    return out


class _Arm:
    """Кожа одной руки: где на ней точка, заданная местом и углом. `way` - куда вокруг руки растёт угол"""

    def __init__(self, place: np.ndarray, knuckle: np.ndarray, way: int) -> None:
        self._way = way
        self._skin = place[::max(len(place) // _POINTS, 1)]
        slot = np.round(self._skin[:, 0]).astype(int)
        far = np.linalg.norm(self._skin[:, 1:], axis=1)
        self._slots = np.unique(slot)
        self._far = [float(np.median(far[slot == n])) for n in self._slots]
        self.row = self._knuckles(place[knuckle < _NEAR])

    @staticmethod
    def _knuckles(near: np.ndarray) -> np.ndarray:
        """(2, 3) крайние костяшки, первая у указательного пальца. Пусто, когда кисти нет"""
        if len(near) < 4:
            return np.zeros((0, 3))
        middle = near.mean(0)
        way = np.linalg.svd((near - middle)[::max(len(near) // 2000, 1)], full_matrices=False)[2][0]
        way = way if way[1] > 0 else -way
        off = (near - middle) @ way
        return middle + np.array([off.max() - 0.4, off.min() + 0.4])[:, None] * way

    def at(self, points: np.ndarray) -> np.ndarray:
        """(K, 3) по (место, угол)"""
        return unrolled(points[:, 0], self._way * np.radians(points[:, 1]), np.interp(points[:, 0], self._slots, self._far))

    def hand(self, down: float, across: float) -> np.ndarray:
        """Точка на тыле кисти: `down` от костяшек 0 до запястья 1, `across` от указательного пальца 0 до мизинца 1"""
        ends = self.at(np.array([_THUMB[0], _LITTLE[0]], float))
        knuckle, wrist = (a + (b - a) * across for a, b in (self.row, ends))
        return knuckle + (wrist - knuckle) * down

    def line(self, nodes: np.ndarray, start: float, end: float, dice: np.random.Generator) -> Line:
        """Плавная линия по коже через точки, половина толщины от `start` до `end`"""
        knots = np.append(0, np.linalg.norm(np.diff(nodes, axis=0), axis=1).cumsum())
        at = np.linspace(0, knots[-1], max(int(knots[-1] / _FINE), 2))
        path = _through(at, knots, nodes)
        # Живая вена чуть петляет, но концы стоят на месте: там она входит в другую
        side = np.cross(np.gradient(path, axis=0), path * (0, 1, 1))
        side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
        wave = sum(much * np.sin(at * 2 * np.pi / size + dice.uniform(0, 6)) for size, much in ((3.1, 0.10), (1.3, 0.045)))
        path = path + side * (wave * np.minimum(1, np.minimum(at, at[-1] - at)))[:, None]
        rows, gaps = nearest(path, self._skin, 1)
        path = np.where(gaps < _SNAP, self._skin[rows[:, 0]], path)
        thick = 1 + 0.16 * np.sin(at * 1.9 + dice.uniform(0, 6))
        return Line(_smooth(path).astype(np.float32), np.linspace(start, end, len(at)) * thick)


def _net(arm: _Arm, dice: np.random.Generator) -> List[Line]:
    thumb, little, middle = (_shifted(nodes, dice) for nodes in (_THUMB, _LITTLE, _MIDDLE))
    out: List[Line] = []

    def fore(nodes: Sequence, start: float, end: float, *before: np.ndarray) -> None:
        points = np.vstack([*before, arm.at(_dense(np.array(nodes, float)))])
        # Ствол петляет, поэтому входить надо в него самого, а не туда, где он задуман
        for n, wide in ((0, start), (-1, end)):
            if out and wide > _THIN:
                every = np.concatenate([line.path for line in out])
                rows, gaps = nearest(points[n][None], every, 1)
                points[n] = every[rows[0, 0]] if gaps[0, 0] < _JOIN else points[n]
        out.append(arm.line(points, start, end, dice))

    def on(trunk: np.ndarray, x: float, more: float = 0.0) -> Tuple[float, float]:
        dense = _dense(trunk)
        return x, float(np.interp(x, *dense.T)) + more

    starts: Tuple[list, list] = ([], [])
    if len(arm.row):
        starts = _hand(arm, dice, out)
    fore(thumb, 0.11, 0.17, *starts[0])
    fore(little, 0.10, 0.16, *starts[1])

    # К сгибу второй ствол приходит с другой стороны, на круг больше
    kind, turn = dice.random(), -360
    if kind < 0.35:                     # серединная вена делится надвое, и сгиб обходят обе
        fork = tuple(middle[-1])
        fore(middle, 0.05, 0.12)
        fore([fork, (8.7, 26), on(thumb, 10.4)], 0.11, 0.12)
        fore([fork, (9.0, -16), on(little, 11.2, turn)], 0.11, 0.13)
    else:                               # одна наискосок через сгиб
        low = dice.uniform(6.6, 7.8)
        cross = [on(thumb, low), (low + 1.3, 38), (low + 2.6, 8), on(little, low + 4.0, turn)]
        fore(cross, 0.13, 0.15)
        if kind < 0.85:
            fore([*middle[:-1], (7.4, -30), (low + 2.6, 8)], 0.05, 0.11)
    # Притоки тоньше и входят в ствол под острым углом, по пути к локтю
    small = [
        [on(thumb, 6.6), on(thumb, 5.2, 24), on(thumb, 3.6, 44), on(thumb, 1.6, 58)],
        [on(thumb, 4.4), on(thumb, 3.2, -20), on(thumb, 1.9, -36), on(thumb, 0.7, -44)],
        [on(middle, 5.2), on(middle, 4.0, -18), on(middle, 2.6, -32), on(middle, 1.2, -38)],
        [on(little, 6.4), on(little, 5.0, 26), on(little, 3.6, 46), on(little, 2.4, 56)]]
    if kind >= 0.85:
        del small[2]
    for n in dice.permutation(len(small))[:dice.integers(2, 4)]:
        fore(small[n], 0.10, 0.025)
    return out


def _hand(arm: _Arm, dice: np.random.Generator, out: List[Line]) -> Tuple[list, list]:
    """Вены тыла кисти и откуда начинаются оба ствола"""
    def moved(down: float, across: float) -> np.ndarray:
        return arm.hand(down + dice.uniform(-0.05, 0.05), across + dice.uniform(-0.05, 0.05))

    # Из трёх промежутков между костяшками вены сходятся попарно, какая пара - бывает по-разному
    gaps = [arm.hand(0.06, across) for across in (0.17, 0.5, 0.83)]
    near, far = moved(0.62, 0.16), moved(0.55, 0.74)
    pair = dice.random() < 0.5
    ways = [(gaps[0], moved(0.34, 0.14), near), (gaps[1], moved(0.32, 0.36 if pair else 0.6), near if pair else far),
            (gaps[2], moved(0.32, 0.78), far)]
    for way in ways:
        out.append(arm.line(np.array(way), 0.05, 0.10, dice))
    out.append(arm.line(np.array([near, moved(0.66, 0.45), far]), 0.08, 0.08, dice))
    return [near], [far]


def _shifted(nodes: Sequence, dice: np.random.Generator) -> np.ndarray:
    out = np.array(nodes, float)
    out[:, 1] += dice.uniform(-8, 8) + dice.uniform(-7, 7, len(out))
    return out


def _dense(nodes: np.ndarray) -> np.ndarray:
    """Точек столько, чтобы ход вокруг руки не срезал её"""
    knots = np.arange(len(nodes))
    return _through(np.linspace(0, knots[-1], 5 * knots[-1] + 1), knots, nodes)


def _through(at: np.ndarray, knots: np.ndarray, values: np.ndarray) -> np.ndarray:
    """(K, n) плавно через точки `values`, что стоят на местах `knots`"""
    first = (np.searchsorted(knots, at, "right") - 1).clip(0, len(knots) - 2)
    long = (knots[first + 1] - knots[first])[:, None]
    way = (at[:, None] - knots[first][:, None]) / long
    slope = np.gradient(values, knots, axis=0)
    a, b, da, db = values[first], values[first + 1], slope[first] * long, slope[first + 1] * long
    return a + way * da + way ** 2 * (3 * (b - a) - 2 * da - db) + way ** 3 * (2 * (a - b) + da + db)


def _smooth(path: np.ndarray, half: int = 5) -> np.ndarray:
    wide = np.pad(path, ((half, half), (0, 0)), "edge")
    return np.stack([np.convolve(row, np.full(2 * half + 1, 1 / (2 * half + 1)), "valid") for row in wide.T], -1)


def _laid(place: np.ndarray, lines: Sequence[Line]) -> np.ndarray:
    """(2, N), см. drawn"""
    out = np.zeros((2, len(place)), np.float32)
    cell = _cell(place)
    steps = np.stack(np.meshgrid(*[np.arange(-2, 3)] * 3), -1).reshape(-1, 3) * _CELL
    for path, wide in lines:
        # Клетка знает ближайшую точку вены, а пиксель уточняет по её направлению: искать от каждого вдесятеро дольше
        cells = np.unique(_cell((path[:, None] + steps).reshape(-1, 3)))
        middles = (np.stack(np.unravel_index(cells, _CELLS), -1) - np.array(_CELLS) // 2 + 0.5) * _CELL
        closest = np.full(np.prod(_CELLS), -1, np.int32)
        closest[cells] = nearest(middles, path, 1)[0][:, 0]
        row = closest[cell]
        at = np.flatnonzero(row >= 0)
        row = row[at]
        way = np.gradient(path, axis=0)
        long = np.linalg.norm(way, axis=1)
        way /= np.maximum(long, 1e-9)[:, None]
        long = np.append(0, np.linalg.norm(np.diff(path, axis=0), axis=1).cumsum()).astype(np.float32)
        turn = _LIT / np.maximum(np.linalg.norm(path[:, 1:], axis=1), 0.3)
        c, s = np.cos(turn), np.sin(turn)
        beside = np.column_stack([path[:, 0], path[:, 1] * c - path[:, 2] * s, path[:, 1] * s + path[:, 2] * c])
        for into, line in zip(out, (path, beside.astype(np.float32))):
            off = place[at] - line[row]
            part = (off * way[row]).sum(1).clip(-long[row], long[-1] - long[row])
            gap = np.linalg.norm(off - part[:, None] * way[row], axis=1)
            into[at] = np.maximum(into[at], 1 - step(gap, 0.0, _EDGE * wide[row]))
    return out


def _cell(place: np.ndarray) -> np.ndarray:
    return np.ravel_multi_index(tuple((np.floor(place / _CELL).astype(np.int32) + np.array(_CELLS, np.int32) // 2).T), _CELLS, "clip")
