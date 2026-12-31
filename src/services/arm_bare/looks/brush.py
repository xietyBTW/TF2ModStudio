"""Нарисованное кистью на голой коже: кровь, синяки, грязь, шрамы, вены, волосы

На каждом пикселе копится, сколько его касались, и цвет берётся от накопленного, поэтому
нарисованное рядом сливается. Пока рисуют, то же самое считает страница
(viewer_skin_brush.js): перья, цвета и шум у неё отсюда, а числа внутри формул общие,
их сверяет tests/test_arm_bare_brush.py
"""

from __future__ import annotations

from typing import Callable, Dict, Iterator, NamedTuple, Sequence, Tuple

import numpy as np

from src.services.arm_bare.looks.layers import WHOLE, hairs
from src.services.arm_bare.looks.spot import Spot, step, unrolled
from src.services.arm_wear import ink
from src.services.arm_wear.skin_art import Stroke

LINES = "veins", "scars"                # один мазок - одна линия
#: Каким взять шум на пикселе. Последние два - близко ли костяшка и волос, чем он ярче,
#: тем раньше появится
GRAIN = "big", "mid", "fine", "torn", "knuckle", "hair"
_BIG, _MID, _FINE, _TORN, _KNUCKLE, _HAIR = range(len(GRAIN))
#: Накопленное: сколько (у линий край), какое оно (у линий середина), масло ли и сколько
#: осталось от своей расстановки слоя после ластика
_MUCH, _KIND, _OIL, _KEPT = range(4)
_CELL, _SIDE = 0.5, 128                 # клетка пикселей и сколько их может быть вдоль каждой оси
_RENEW = 0.12                           # на столько касание меняет давность того, что уже есть


class Pen(NamedTuple):
    """Мягкая кисть. Край в радиусах от середины касания"""
    add: float                  # сколько кладёт одно касание
    low: float                  # где касание начинает слабеть
    high: float                 # и где кончается
    bend: float                 # насколько край рваный
    least: float                # больше чем least + most * сила ** curve не накопится
    most: float
    curve: float

    def top(self, power: float) -> float:
        return self.least + self.most * power ** self.curve


PENS: Dict[str, Pen] = {
    "bruises": Pen(0.17, -0.3, 1.45, 0.5, 0.2, 2.4, 1.5), "blood": Pen(0.2, 0.1, 1.25, 0.5, 0.5, 0.75, 1.3),
    "dirt": Pen(0.14, 0.45, 1.15, 0.5, 0.0, 1.25, 0.5), "hair": Pen(0.25, 0.3, 1.15, 0.5, 0.1, 0.9, 1.0),
    "erase": Pen(0.7, 0.6, 1.05, 0.0, 0.0, 1.0, 1.0)}
#: Синяк: сколько накоплено и во сколько раз кожа там другая, по давности
MUCH = 0.0, 0.18, 0.45, 0.85, 1.4, 2.6
AGES = (
    ((1, 1, 1), (1, 0.93, 0.91), (0.99, 0.79, 0.77), (0.92, 0.58, 0.59), (0.76, 0.41, 0.48), (0.50, 0.25, 0.35)),
    ((1, 1, 1), (0.99, 0.98, 0.86), (0.94, 0.88, 0.68), (0.80, 0.60, 0.66), (0.58, 0.44, 0.70), (0.33, 0.27, 0.46)),
    ((1, 1, 1), (0.99, 1, 0.86), (0.92, 0.95, 0.66), (0.77, 0.82, 0.56), (0.61, 0.68, 0.52), (0.45, 0.50, 0.44)),
    ((1, 1, 1), (1, 0.99, 0.88), (1, 0.95, 0.72), (0.97, 0.88, 0.56), (0.89, 0.77, 0.46), (0.76, 0.61, 0.38)))
#: Кровь по давности
REDS = (150, 14, 14), (112, 26, 22), (86, 30, 22), (66, 32, 24)
#: Плечо у самой длинной руки: волосы рисуют и там
_LONG = 28.0


def grain(spot: Spot) -> np.ndarray:
    """(N, 6) uint8, см. GRAIN"""
    torn = 0.5 + 1.6 * (0.62 * spot.noise(0.33, 90) + 0.38 * spot.noise(0.16, 91) - 0.5)
    planes = (spot.noise(0.5, 92), spot.noise(0.21, 93), spot.noise(0.08, 94), torn, step(-spot.knuckle, -1.0, -0.35),
              hairs(spot, 97, lambda x, _y: np.interp(x, (spot.fingers * 0.35, 0, 2), (0.0, 0.3, 1.0)), _LONG))
    return (np.stack(planes, 1).clip(0, 1) * 255).round().astype(np.uint8)


def facing(marks: np.ndarray) -> np.ndarray:
    """(T, 3) куда смотрит кожа на выпрямленной руке. `marks` - (T, 3, 9), см. spot.marks"""
    place = unrolled(marks[..., 3], np.arctan2(marks[..., 5], marks[..., 4]), marks[..., 6])
    out = np.cross(place[:, 1] - place[:, 0], place[:, 2] - place[:, 0])
    away = (out[:, 1:] * place[..., 1:].mean(1)).sum(1)
    left = marks[:, 0, 7] > 0.5
    # Руки зеркальны, и у одной из них треугольники обходятся в другую сторону
    for side in (left, ~left):
        out[side] *= np.sign(away[side].sum()) or 1
    return (out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)).astype(np.float32)


class Canvas:
    """Пиксели руки по клеткам: касание смотрит только на те, что рядом"""

    def __init__(self, spot: Spot, noise: np.ndarray, faces: np.ndarray) -> None:
        place = unrolled(spot.along, spot.turn, spot.far)
        key = self._key(spot.left, *(np.floor(place / _CELL).astype(np.int64) + _SIDE // 2).T)
        self._order = np.argsort(key, kind="stable")
        keys, starts = np.unique(key[self._order], return_index=True)
        self._cells = dict(zip(keys.tolist(), zip(starts.tolist(), [*starts[1:].tolist(), len(key)])))
        self._place, self._faces = place[self._order], faces[self._order]
        self._noise = noise[self._order].astype(np.float32) / 255

    def painted(self, strokes: Sequence[Stroke]) -> Dict[str, np.ndarray]:
        """{слой: (N, 4) накопленное}, см. _MUCH"""
        found: Dict[str, np.ndarray] = {}
        for stroke, (at, much) in zip(strokes, ink._pool.map(self._laid, strokes)):
            if stroke.layer not in found:
                found[stroke.layer] = np.tile(np.float32([0, 0, 0, 1]), (len(self._order), 1))
            state = found[stroke.layer]
            state[at] = _added(state[at], much, stroke)
        out = {}
        for layer, state in found.items():
            out[layer] = np.empty_like(state)
            out[layer][self._order] = state
        return out

    @staticmethod
    def _key(left, x, y, z):
        return ((left * _SIDE + x) * _SIDE + y) * _SIDE + z

    def _near(self, left: bool, low: np.ndarray, high: np.ndarray) -> np.ndarray:
        a, b = (np.floor(end / _CELL).astype(int) + _SIDE // 2 for end in (low, high))
        found = [self._cells[key] for x in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1) for z in range(a[2], b[2] + 1)
                 if (key := self._key(left, x, y, z)) in self._cells]
        return np.concatenate([np.arange(*cut) for cut in found]) if found else np.zeros(0, int)

    def _laid(self, stroke: Stroke) -> Tuple[np.ndarray, np.ndarray]:
        """(пиксели, (K, 2) сколько на них легло)"""
        path = stroke.path
        place = unrolled(*path[:, :3].T)
        slope = np.sqrt((1 - path[:, 3] ** 2).clip(0))
        faces = np.column_stack([path[:, 3], slope * np.cos(path[:, 4]), slope * np.sin(path[:, 4])]).astype(np.float32)
        out = np.zeros((len(self._order), 2), np.float32)
        if stroke.layer in LINES and not stroke.erase:
            for at, much in self._lines(stroke, path, place, faces):
                out[at] = np.maximum(out[at], much)
        else:
            pen = PENS["erase" if stroke.erase else stroke.layer]
            reach = stroke.size * (pen.high + pen.bend / 2)
            for point, face, times in zip(place, faces, path[:, 5]):
                at = self._near(stroke.left, point - reach, point + reach)
                away = np.linalg.norm(self._place[at] - point, axis=1) / stroke.size + pen.bend * (self._noise[at, _BIG] - 0.5)
                out[at, 0] += times * (1 - step(away, pen.low, pen.high)) * self._seen(at, face)
        at = np.flatnonzero(out[:, 0] + out[:, 1])
        return at, out[at]

    def _seen(self, at: np.ndarray, face: np.ndarray) -> np.ndarray:
        """Сквозь палец кисть не красит"""
        return step(self._faces[at] @ face, -0.2, 0.3)

    def _lines(self, stroke: Stroke, path: np.ndarray, place: np.ndarray, faces: np.ndarray) -> Iterator[tuple]:
        thick = widths(stroke, place)
        # У вены светлая кромка сбоку: свет падает на неё сверху
        beside = unrolled(path[:, 0], path[:, 1] + 0.15 / np.maximum(path[:, 2], 0.3), path[:, 2])
        for n in range(len(place) - 1):
            reach = 2.4 * thick[n:n + 2].max() + 0.2
            pair = place[n:n + 2]
            at = self._near(stroke.left, pair.min(0) - reach, pair.max(0) + reach)
            seen = self._seen(at, faces[n])
            away, wide = self._along(at, pair, thick[n:n + 2])
            if stroke.layer == "scars":
                away = away + 0.023 * (self._noise[at, _FINE] - 0.5)
                much = 1 - step(away, 0.8 * wide, 2.4 * wide), 1 - step(away, 0.4 * wide, wide)
            else:
                side, _wide = self._along(at, beside[n:n + 2], thick[n:n + 2])
                much = tuple(stroke.power / 100 * (1 - step(d, 0.0, 1.8 * wide)) for d in (away, side))
            yield at, np.column_stack(much) * seen[:, None]

    def _along(self, at: np.ndarray, ends: np.ndarray, thick: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(расстояние до отрезка, его толщина там)"""
        way, off = ends[1] - ends[0], self._place[at] - ends[0]
        part = ((off @ way) / max(way @ way, 1e-9)).clip(0, 1)
        return np.linalg.norm(off - part[:, None] * way, axis=1), thick[0] + (thick[1] - thick[0]) * part


def widths(stroke: Stroke, place: np.ndarray) -> np.ndarray:
    """(K,) половина толщины линии в каждой точке пути: шрам сходит на нет к концам, вена - к одному"""
    long = np.append(0, np.linalg.norm(np.diff(place, axis=0), axis=1).cumsum())
    way = long / max(long[-1], 1e-9)
    if stroke.layer == "scars":
        most = 0.02 + 0.06 * stroke.size + 0.03 * stroke.power / 100
        return most * (1 - np.abs(2 * way - 1) ** 3) ** 0.7 + 0.006
    return (0.03 + 0.11 * stroke.size) * (1 - 0.55 * way)


def _added(was: np.ndarray, much: np.ndarray, stroke: Stroke) -> np.ndarray:
    """Накопленное `was` после мазка"""
    out, power = was.copy(), stroke.power / 100
    if stroke.erase:
        pen = PENS["erase"]
        # Стирается до конца, а не до незаметного остатка
        left = ((np.exp(-pen.add * pen.top(power) * much[:, 0]) - 0.02) / 0.98).clip(0)
        for part in (_MUCH, _KIND, _KEPT) if stroke.layer in LINES else (_MUCH, _KEPT):
            out[:, part] *= left
    elif stroke.layer in LINES:
        out[:, :2] = np.maximum(was[:, :2], much)
    else:
        pen = PENS[stroke.layer]
        had, laid = was[:, _MUCH], pen.add * much[:, 0]
        now = np.maximum(had, np.minimum(pen.top(power), had + laid))
        fresh = np.maximum((now - had) / np.maximum(now, 1e-3), 1 - np.exp(-_RENEW * much[:, 0]))
        kind = (min(stroke.kind, 1) * (stroke.kind < 1.5), float(stroke.kind >= 1.5)) if stroke.layer == "dirt" else (stroke.kind, 0)
        out[:, _MUCH] = now
        out[:, [_KIND, _OIL]] += (np.float32(kind) - was[:, [_KIND, _OIL]]) * fresh[:, None]
    return out


def lay(skin: np.ndarray, layer: str, power: float, folded: np.ndarray, state: np.ndarray, noise: np.ndarray) -> None:
    """Слой на коже (N, 4) вместе с нарисованным, на месте. `folded` - своя расстановка слоя, см. layers.folded"""
    kept = power * state[:, _KEPT]
    if layer == "blood" and power:
        state = state.copy()
        state[:, _MUCH] += folded[:, 0] * np.float32(1 / WHOLE) * kept
    elif power:
        skin *= 1 + (folded * np.float32(1 / WHOLE) - 1) * kept[:, None]
    at = np.flatnonzero((state[:, _MUCH] > 0.003) | (state[:, _KIND] > 0.003) & (layer in LINES))
    skin[at] = _COLORS[layer](skin[at], state[at], noise[at].astype(np.float32) / 255)


def _times(tone: Tuple[float, ...], share: np.ndarray) -> np.ndarray:
    return 1 + (np.float32(tone) - 1) * share[:, None]


def _veined(skin: np.ndarray, state: np.ndarray, noise: np.ndarray) -> np.ndarray:
    deep, lit = state[:, _MUCH], state[:, _KIND]
    skin = skin * _times((1.10, 1.08, 1.05, 1), (lit - deep).clip(0) * 0.9)
    return skin * _times((0.72, 0.87, 0.96, 1), deep * (0.75 + 0.5 * noise[:, _MID]).clip(0, 1))


def _bruised(skin: np.ndarray, state: np.ndarray, noise: np.ndarray) -> np.ndarray:
    much = np.minimum(state[:, _MUCH] * (0.72 + 0.56 * noise[:, _MID]), 2.6)
    first = np.minimum(state[:, _KIND].astype(int), 2)
    part = (state[:, _KIND] - first)[:, None]
    stop = np.searchsorted(MUCH, much).clip(1, len(MUCH) - 1)
    stops, ages = np.float32(MUCH), np.float32(AGES)
    way = ((much - stops[stop - 1]) / (stops[stop] - stops[stop - 1]))[:, None]
    young, old = (ages[age, stop - 1] * (1 - way) + ages[age, stop] * way for age in (first, first + 1))
    return skin * np.column_stack([young * (1 - part) + old * part, np.ones(len(skin), np.float32)])


def _scarred(skin: np.ndarray, state: np.ndarray, noise: np.ndarray) -> np.ndarray:
    edge, core = state[:, _MUCH], state[:, _KIND]
    skin = skin * _times((0.76, 0.58, 0.60, 1), edge * (1 - core) * 0.8)
    return skin * _times((1.08, 1.16, 1.16, 1.6), core)


def _haired(skin: np.ndarray, state: np.ndarray, noise: np.ndarray) -> np.ndarray:
    hair, bare = noise[:, _HAIR], 1 - 0.85 * state[:, _MUCH].clip(0, 1)
    return skin * _times((0.36, 0.30, 0.28, 1), step(hair - bare, 0.0, 0.15) * (0.5 + 0.5 * hair))


def _dirty(skin: np.ndarray, state: np.ndarray, noise: np.ndarray) -> np.ndarray:
    much, soot, oil = state[:, _MUCH], state[:, _KIND], state[:, _OIL]
    rough = (1 - 0.75 * oil) * (0.75 * (noise[:, _MID] - 0.5) + 0.45 * (noise[:, _FINE] - 0.5))
    share = step(much + rough, 0.22, 0.95) * np.minimum(1, much * 3) * 0.94
    # Земля, сажа и масло, последнее ещё и блестит
    tone = [(1 - soot - oil) * a + soot * b + oil * c for a, b, c in ((0.52, 0.80, 0.80), (0.60, 0.78, 0.84), (0.67, 0.74, 0.88), (0.6, 0.7, -1.0))]
    return skin * (1 - np.stack(tone, 1) * share[:, None])


def _bloody(skin: np.ndarray, state: np.ndarray, noise: np.ndarray) -> np.ndarray:
    much, age = state[:, _MUCH], state[:, _KIND]
    ragged = 0.35 + noise[:, _TORN] + 0.4 * noise[:, _KNUCKLE] + 0.22 * (noise[:, _FINE] - 0.5)
    # Засохшая трескается
    crack = 1 - 0.5 * (age - 1.2).clip(0, 1) * step(noise[:, _FINE], 0.5, 0.8)
    share = (step(much * ragged, 0.62, 0.78) * 0.9 * crack)[:, None]
    skin = skin * _times((1.0, 0.66, 0.62, 1), np.minimum(much, 1) * 0.8)
    first = np.minimum(age.astype(int), 2)
    part = (age - first)[:, None]
    color = np.float32(REDS)[first] * (1 - part) + np.float32(REDS)[first + 1] * part
    shine = skin[:, 3:] * (2.2 - 0.6 * age[:, None])
    return skin + (np.column_stack([color, shine]) - skin) * share


_COLORS: Dict[str, Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray]] = {
    "veins": _veined, "bruises": _bruised, "scars": _scarred, "hair": _haired, "dirt": _dirty, "blood": _bloody}
