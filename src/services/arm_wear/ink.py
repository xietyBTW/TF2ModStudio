"""Рисунок на коже: снять с картинки вещи и положить на кожу рук

Рисунок - это картинка вещи, делённая на её же чистую кожу. Умноженный на кожу
рук, он ложится как тату: пустые места не меняют ничего, и края у него нет
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, Tuple

import numpy as np
from PIL import Image

from src.services.arm_wear.surface import eased

_CELLS = (4, 10, 22)                # клеток кожи на ширину картинки, от крупных к мелким
_ROUNDS = 5
_FLAT, _SURE = 0.07, 0.18           # слабее - тень на коже, сильнее - уже рисунок
_GLOW = 0.45                        # светлее кожи рисунок не больше чем на столько
BESIDE = ((0, 1), (0, -1), (1, 0), (-1, 0))
_MARGIN = 3                         # пикселей за краем: иначе у шва подмешивается пустое
_BEYOND = 6
_ROUGH = 256                        # на такой картинке видно, есть ли рисунок
_PLAIN = 0.45                       # такой он хоть где-то, а складки и тени слабее
_PORES = 8
_LARGEST = 2048
_DENSE = 1.2                        # точек на пиксель
_OUTSIDE = 0.5                      # край продолжается не дальше стольких длин треугольника
_PIECE = 1 << 16                    # строк в куске: столько помещается в кэш процессора
_pool = ThreadPoolExecutor(max_workers=max(1, min(8, os.cpu_count() or 1)), thread_name_prefix="ink")


def pieces(make: Callable[..., np.ndarray], *rows: np.ndarray, size: int = _PIECE) -> np.ndarray:
    """`make(*rows)` по кускам в `size` строк в нескольких потоках: numpy отпускает GIL.
    Каждая строка ответа зависит только от своей строки"""
    if len(rows[0]) <= size:
        return make(*rows)
    cuts = [slice(at, at + size) for at in range(0, len(rows[0]), size)]
    return np.concatenate(list(_pool.map(lambda cut: make(*(a[cut] for a in rows)), cuts)))


def sample(picture: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Цвета в точках развёртки (V снизу вверх)"""
    high, wide = picture.shape[:2]
    return picture[((1.0 - uv[..., 1]) % 1.0 * high).astype(int) % high, (uv[..., 0] % 1.0 * wide).astype(int) % wide]


def smooth(picture: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """То же, но между пикселями цвет переходит плавно"""
    return pieces(lambda part: _smooth(picture, part), uv)


def _smooth(picture: np.ndarray, uv: np.ndarray) -> np.ndarray:
    high, wide = picture.shape[:2]
    x, y = uv[..., 0] * wide - 0.5, (1.0 - uv[..., 1]) * high - 0.5
    left, top = np.floor(x), np.floor(y)
    fx, fy = ((x - left).astype(np.float32)[..., None], (y - top).astype(np.float32)[..., None])
    left, top = left.astype(int) % wide, top.astype(int) % high
    right, low = (left + 1) % wide, (top + 1) % high
    return ((picture[top, left] * (1 - fx) + picture[top, right] * fx) * (1 - fy)
            + (picture[low, left] * (1 - fx) + picture[low, right] * fx) * fy)


class Layout:
    """Какой треугольник на каждом пикселе картинки вещи. `own` и `item` -
    (T, 3, 2) одни и те же треугольники у рук и у вещи"""

    def __init__(self, own: np.ndarray, item: np.ndarray) -> None:
        self._own, self._item = own, item
        self._ready: Dict[Tuple[int, int], Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}

    def size(self, item: Tuple[int, int], hand: Tuple[int, int]) -> Tuple[int, int]:
        """Подробность рук не теряется, но и мелкая картинка вещи зря не растёт"""
        fine = np.sqrt(_area(self._own).sum() * hand[0] * hand[1]
                       / max(_area(self._item).sum() * item[0] * item[1], 1e-9))
        grow = 1
        while fine > 1.4 * grow and max(item) * grow * 2 <= _LARGEST:
            grow *= 2
        return item[0] * grow, item[1] * grow

    def spread(self, values: np.ndarray, size: Tuple[int, int], empty) -> np.ndarray:
        """(H, W, C) значения (T, 3, C) углов, плавно по треугольникам. Где их нет - `empty`"""
        out = np.empty((size[1] * size[0], values.shape[2]), np.float32)
        out[:] = empty
        out[self._pixels(size)[0]] = self.on(values, size)
        return out.reshape(size[1], size[0], -1)

    def on(self, values: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
        """(N, C) то же, но только по пикселям `worn`"""
        _at, face, where = self._pixels(size)
        return pieces(lambda face, where: np.einsum("nk,nkc->nc", where, values[face]).astype(np.float32), face, where)

    def worn(self, size: Tuple[int, int]) -> np.ndarray:
        out = np.zeros(size[0] * size[1], bool)
        out[self._pixels(size)[0]] = True
        return out.reshape(size[1], size[0])

    def carried(self, hand: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
        """Кожа рук `hand` на развёртке вещи"""
        at, face, where = self._pixels(size)
        skin = pieces(lambda face, where: _smooth(hand, np.einsum("nk,nkc->nc", where, self._own[face])), face, where)
        out = np.empty((size[1] * size[0], hand.shape[2]), np.float32)
        out[:] = pieces(lambda channel: np.median(channel, 1), skin.T, size=1)
        out[at] = skin
        return out.reshape(size[1], size[0], -1)

    def _pixels(self, size: Tuple[int, int]) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(номера пикселей, их треугольники, доли углов)"""
        if size not in self._ready:
            every = _widened(_faces(self._item, size)).ravel()
            at = np.flatnonzero(every >= 0)
            face = every[at]
            self._ready[size] = at, face, pieces(lambda at, face: self._shares(at, self._item[face], size), at, face)
        return self._ready[size]

    @staticmethod
    def _shares(at: np.ndarray, item: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
        wide, high = size
        point = np.stack([(at % wide + 0.5) / wide, 1.0 - (at // wide + 0.5) / high], 1)
        a, b, away = item[:, 1] - item[:, 0], item[:, 2] - item[:, 0], point - item[:, 0]
        away -= np.round(away - (a + b) / 3)            # развёртка бывает и за краем картинки
        whole = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
        whole = np.where(np.abs(whole) < 1e-12, np.inf, whole)
        u = ((away[:, 0] * b[:, 1] - away[:, 1] * b[:, 0]) / whole).clip(-_OUTSIDE, 1 + _OUTSIDE)
        v = ((a[:, 0] * away[:, 1] - a[:, 1] * away[:, 0]) / whole).clip(-_OUTSIDE, 1 + _OUTSIDE)
        return np.stack([1.0 - u - v, u, v], 1).astype(np.float32)


def covered(uv: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    """Какие пиксели картинки под треугольниками"""
    return _faces(uv, size) >= 0


def tattooed(hand: np.ndarray, layout: Layout, marks: np.ndarray) -> np.ndarray:
    """Картинка для развёртки вещи: кожа рук `hand` с её рисунком"""
    size = layout.size(marks.shape[1::-1], hand.shape[1::-1])
    look = layout.carried(hand, size)
    look[..., :3] *= resized(marks, size, Image.BILINEAR) if size != marks.shape[1::-1] else marks
    return look


def skin_color(picture: np.ndarray, sure: np.ndarray) -> np.ndarray:
    """Логарифм цвета кожи без рисунка, плавно по всей картинке. `sure` - где точно она"""
    return _blur(np.log(np.maximum(picture[..., :3], 6.0)).astype(np.float32), sure.astype(np.float32))


def softened(picture: np.ndarray) -> np.ndarray:
    """Без мелочи вроде пор: у стыка цвет берётся по углам треугольников"""
    high, wide = picture.shape[:2]
    small = max(wide // _PORES, 1), max(high // _PORES, 1)
    return resized(resized(picture, small, Image.BOX), (wide, high), Image.BILINEAR)


def lift(picture: np.ndarray, layout: Layout, sheet: np.ndarray, fade: np.ndarray) -> np.ndarray:
    """Рисунок без кожи под ним, 1 - чистое место. `sheet` - (S, 3, 2) вся кожа
    вещи на картинке, `fade` - (T, 3), насколько у углов `layout` рисунок гаснет"""
    size = picture.shape[1::-1]
    worn = covered(sheet, size)
    # У края куска подмешан цвет соседнего
    worn &= around(~worn[..., None])[..., 0] == 0
    look = np.log(np.maximum(picture, 6.0)).astype(np.float32)
    hue = np.stack([look[..., 0] - look[..., 1], look[..., 1] - look[..., 2]], -1)
    light = look.mean(-1)
    usual, bright = np.median(hue[worn], 0), np.percentile(light[worn], 60)
    sure = np.exp(-((hue - usual) ** 2).sum(-1) / 0.12 ** 2 - np.minimum(light - bright, 0.0) ** 2 / 0.45 ** 2) * worn
    for _ in range(_ROUNDS):
        marks = look - _blur(look, np.maximum(sure, 1e-4 * worn).astype(np.float32))
        strong = np.abs(marks).max(-1)
        sure = np.exp(-(strong / 0.10) ** 2) * worn
    part = eased((strong - _FLAT) / (_SURE - _FLAT)) * worn
    # За краем родная кожа ещё есть: рисунок доходит туда, где кончается она
    marks = bled(np.minimum(marks, _GLOW) * part[..., None], worn, _BEYOND)
    return np.exp(marks * (1.0 - layout.spread(fade[..., None], size, 0.0).clip(0, 1)))


def share(picture: np.ndarray, uv: np.ndarray, fade: np.ndarray, sheet: np.ndarray) -> float:
    """Какая доля кожи под треугольниками `uv` разрисована"""
    step = max(picture.shape[1] // _ROUGH, 1)
    picture = picture[::step, ::step, :3]
    layout = Layout(uv, uv)
    marks = np.log(lift(picture, layout, sheet, fade))[layout.worn(picture.shape[1::-1])]
    return float((np.abs(marks).max(-1) > _PLAIN).mean())


def _blur(look: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """Средняя кожа вокруг. Где рядом её нет, берётся по клеткам покрупнее"""
    high, wide = weight.shape
    out, usual = None, np.average(look.reshape(-1, look.shape[2]), 0, weight.ravel() + 1e-9).astype(np.float32)
    for cells in _CELLS:
        grid = cells, max(round(cells * high / wide), 1)
        total = around(resized(look * weight[..., None], grid, Image.BOX))
        share = around(resized(weight[..., None], grid, Image.BOX))
        near = resized((total + usual * 1e-3) / (share + 1e-3), (wide, high), Image.BICUBIC)
        known = np.clip(resized(share, (wide, high), Image.BILINEAR) / 1.35, 0.0, 1.0)
        out = near if out is None else near * known + out * (1.0 - known)
    return out


def resized(planes: np.ndarray, size: Tuple[int, int], how) -> np.ndarray:
    return np.stack([np.asarray(Image.fromarray(planes[..., k]).resize(size, how))
                     for k in range(planes.shape[2])], -1)


def around(cells: np.ndarray) -> np.ndarray:
    """Сумма каждой клетки с восемью соседними"""
    high, wide = cells.shape[:2]
    wider = np.pad(cells, ((1, 1), (1, 1), (0, 0)), "edge")
    return sum(wider[i:i + high, j:j + wide] for i in range(3) for j in range(3))


def _area(uv: np.ndarray) -> np.ndarray:
    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    return np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2


def _faces(uv: np.ndarray, size: Tuple[int, int]) -> np.ndarray:
    """(H, W) какой треугольник на пикселе, -1 - никакой"""
    wide, high = size
    out = np.full(wide * high, -1, np.int32)
    longest = (np.abs(uv - np.roll(uv, 1, 1)) * size).max((1, 2))
    steps = np.ceil(longest * _DENSE).clip(1, _LARGEST).astype(int)

    def places(count: int) -> Tuple[np.ndarray, np.ndarray]:
        rows = np.flatnonzero(steps == count)
        u, v = np.mgrid[:count + 1, :count + 1].reshape(2, -1)
        where = np.stack([count - u - v, u, v])[:, u + v <= count] / count
        x, y = (uv[rows].transpose(2, 0, 1) @ where)
        return rows, _cell(1.0 - y, high) * wide + _cell(x, wide)

    # Кладутся по порядку: на общем пикселе остаётся последний
    for rows, at in _pool.map(places, np.unique(steps)):
        out[at] = rows[:, None]
    return out.reshape(high, wide)


def _cell(place: np.ndarray, count: int) -> np.ndarray:
    """Пиксель из `count`, картинка повторяется"""
    cell = ((place - np.floor(place)) * count).astype(np.int32)
    # Чуть меньше нуля округляется до целой картинки
    return np.where(cell == count, 0, cell)


def bled(picture: np.ndarray, known: np.ndarray, margin: int) -> np.ndarray:
    """Картинка, где цвет мест `known` заходит за их край на `margin` пикселей"""
    near = _widened(np.where(known, np.arange(known.size, dtype=np.int32).reshape(known.shape), np.int32(-1)), margin)
    return np.where(near[..., None] < 0, picture, picture.reshape(-1, picture.shape[-1])[near])


def _widened(face: np.ndarray, margin: int = _MARGIN) -> np.ndarray:
    high, wide = face.shape
    known = near = face >= 0
    for axis in (0, 1) * margin:
        near = near | np.roll(near, 1, axis) | np.roll(near, -1, axis)
    y, x = np.nonzero(near & ~known)
    at, out = y * wide + x, face.flatten()
    beside = [(y - dy) % high * wide + (x - dx) % wide for dy, dx in BESIDE]
    for place in beside * margin:
        out[at] = np.where(out[at] < 0, out[place], out[at])
    return out.reshape(high, wide)
