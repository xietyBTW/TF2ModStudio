"""Эскизы наколок: старая школа, узоры вокруг руки и свои (own.py)

Рисуются в клетке 4 на 4: вправо и вниз, середина в нуле. У узора вокруг руки вправо -
вдоль неё, а вниз он повторяется через `period`
"""

from __future__ import annotations

import io
from functools import lru_cache
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

from src.services.arm_bare.looks import own

Point = Tuple[float, float]
Color = Tuple[int, int, int]

SPAN = 2.2                              # от середины до края клетки
_FINE = 200                             # точек на единицу: на кожу эскиз ложится уменьшенным
_INK: Color = (28, 28, 38)
_RED, _GREEN, _BLUE, _GOLD = (170, 44, 40), (62, 112, 76), (62, 100, 152), (208, 158, 62)
_GREY, _BONE, _DARK = (134, 138, 146), (228, 216, 192), (66, 66, 76)
_WIDE = 0.11


class Pen:
    def __init__(self, high: float = 2 * SPAN) -> None:
        self.image = Image.new("RGBA", (round(2 * SPAN * _FINE), round(high * _FINE)))
        self._draw = ImageDraw.Draw(self.image)
        self._high = high

    def _at(self, points: Iterable[Point]) -> List[Point]:
        return [((x + SPAN) * _FINE, (y + self._high / 2) * _FINE) for x, y in points]

    def line(self, points: Sequence[Point], wide: float = _WIDE, color: Color = _INK) -> None:
        dots = self._at(points)
        self._draw.line(dots, (*color, 255), max(round(wide * _FINE), 1), "curve")
        for x, y in (dots[0], dots[-1]):
            self._disc(x, y, wide * _FINE / 2, color)

    def taper(self, points: Sequence[Point], start: float, end: float, color: Color = _INK) -> None:
        """Черта, которая сходит на нет"""
        dots = self._at(points)
        for (x, y), wide in zip(dots, np.linspace(start, end, len(dots))):
            self._disc(x, y, wide * _FINE / 2, color)

    def shape(self, points: Sequence[Point], color: Optional[Color], wide: float = _WIDE) -> None:
        """Пятно с обводкой. Без цвета внутри видна кожа"""
        dots = self._at(points)
        self._draw.polygon(dots, (*color, 255) if color else (0, 0, 0, 0))
        if wide:
            self.line([*points, points[0], points[1]], wide)

    def dot(self, at: Point, radius: float, color: Color = _INK) -> None:
        (x, y), = self._at([at])
        self._disc(x, y, radius * _FINE, color)

    def _disc(self, x: float, y: float, size: float, color: Color) -> None:
        self._draw.ellipse((x - size, y - size, x + size, y + size), (*color, 255))


class Sketch(NamedTuple):
    name: str                           # подпись, перевод в strings.js
    kind: str                           # classic или band
    draw: Callable[[Pen], None]
    period: float = 0.0                 # через сколько узор вокруг руки повторяется, у остальных 0


def _round(at: Point, radius: float, start: float = 0, end: float = 360, squash: float = 1.0) -> List[Point]:
    turn = np.radians(np.linspace(start, end, 60))
    return list(zip((at[0] + radius * np.cos(turn)).tolist(), (at[1] + radius * squash * np.sin(turn)).tolist()))


def _smooth(points: Sequence[Point], closed: bool = True) -> List[Point]:
    """Плавная линия через точки"""
    p = np.array([points[-1], *points, points[0], points[1]] if closed else [points[0], *points, points[-1]], float)
    t = np.linspace(0, 1, 14, endpoint=False)[:, None]
    out = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)
           for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]
    return list(map(tuple, np.concatenate(out if closed else [*out, p[-1:]]).tolist()))


def _moved(points: Iterable[Point], at: Point = (0, 0), degrees: float = 0.0, size: float = 1.0) -> List[Point]:
    c, s = np.cos(np.radians(degrees)) * size, np.sin(np.radians(degrees)) * size
    return [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in points]


def _both(half: Sequence[Point]) -> List[Point]:
    """Контур по правой половине, сверху вниз"""
    return [*half, *((-x, y) for x, y in reversed(half))]


def _star(at: Point, size: float, rays: int = 5, deep: float = 0.42) -> List[Point]:
    turn = np.radians(np.arange(2 * rays) * 180 / rays - 90)
    far = np.where(np.arange(2 * rays) % 2, deep, 1.0) * size
    return list(zip((at[0] + far * np.cos(turn)).tolist(), (at[1] + far * np.sin(turn)).tolist()))


def _anchor(p: Pen) -> None:
    p.shape(_round((0, -1.52), 0.36), None, 0.17)
    p.shape([(-0.17, -1.16), (0.17, -1.16), (0.20, 1.35), (-0.20, 1.35)], _BLUE)
    p.shape([(-0.88, -0.88), (0.88, -0.88), (0.88, -0.60), (-0.88, -0.60)], _BLUE)
    p.shape(_both([(0.0, 1.00), (0.55, 0.90), (1.02, 0.55), (0.78, 0.42), (1.52, -0.10), (1.60, 0.82), (1.36, 0.68), (0.82, 1.45), (0.0, 1.88)]), _BLUE)
    rope = _smooth([(-0.30, -1.30), (-0.75, -0.55), (0.10, -0.12), (0.62, 0.35), (-0.15, 0.72), (-0.72, 1.05), (-0.42, 1.78)], False)
    p.line(rope, 0.27)
    p.line(rope, 0.14, _GOLD)
    for x, y in rope[6::9]:
        p.line([(x - 0.06, y - 0.07), (x + 0.06, y + 0.07)], 0.05)


def _bones(p: Pen, at: Point, long: float) -> None:
    for turn in (28, 152):
        for end in (-1, 1):
            for side in (-1, 1):
                p.shape(_round(_moved([(end * long, side * 0.18)], at, turn)[0], 0.24), _BONE)
        p.shape(_moved([(-long, -0.15), (long, -0.15), (long, 0.15), (-long, 0.15)], at, turn), _BONE)
        for end in (-1, 1):
            for side in (-1, 1):
                p.dot(_moved([(end * long, side * 0.17)], at, turn)[0], 0.17, _BONE)


def _skull(p: Pen) -> None:
    _bones(p, (0, 0.72), 1.72)
    p.shape(_smooth(_both([(0.42, -1.92), (1.12, -1.42), (1.34, -0.55), (1.06, 0.22), (0.72, 0.46), (0.68, 1.12), (0.30, 1.32)])), _BONE)
    for side in (-1, 1):
        p.shape(_smooth([(side * 0.24, -0.42), (side * 0.62, -0.68), (side * 0.98, -0.38), (side * 0.80, 0.06), (side * 0.36, 0.04)]), _INK, 0.06)
        p.dot((side * 0.60, -0.28), 0.10, _RED)
    p.shape([(0, 0.10), (0.18, 0.48), (-0.18, 0.48)], _INK, 0.06)
    p.line([(-0.58, 0.86), (0.58, 0.86)], 0.08)
    for x in (-0.36, -0.12, 0.12, 0.36):
        p.line([(x, 0.64), (x, 1.14)], 0.07)
    p.line(_smooth([(0.42, -1.72), (0.22, -1.32), (0.48, -1.12), (0.34, -0.86)], False), 0.06)


def _rose(p: Pen) -> None:
    for side, turn in ((1, 28), (-1, 152), (1, 62)):
        leaf = _smooth([(0.0, 0.0), (0.55, -0.34), (1.15, 0.0), (0.55, 0.34)])
        p.shape(_moved(leaf, (0.55 * side, 0.85), turn), _GREEN)
        p.line(_moved([(0.12, 0), (0.92, 0)], (0.55 * side, 0.85), turn), 0.06)
    for turn in range(-90, 270, 72):
        p.shape(_moved(_smooth([(0.35, -0.72), (1.02, -0.80), (1.42, 0.0), (1.02, 0.80), (0.35, 0.72)]), (0, -0.20), turn), _RED)
    for turn in range(-54, 306, 90):
        p.shape(_moved(_smooth([(0.10, -0.50), (0.68, -0.52), (0.92, 0.0), (0.68, 0.52), (0.10, 0.50)]), (0, -0.20), turn), _RED, 0.09)
    p.shape(_round((0, -0.20), 0.52), _RED, 0.09)
    way = np.linspace(0, 3.4 * np.pi, 80)
    p.line([(0.42 * (1 - a / 12) * np.cos(a), -0.20 + 0.42 * (1 - a / 12) * np.sin(a)) for a in way], 0.08)


def _heart(p: Pen) -> None:
    p.shape(_smooth(_both([(0.02, -0.95), (0.62, -1.62), (1.38, -1.30), (1.52, -0.45), (1.02, 0.52), (0.42, 1.22), (0.03, 1.82)])), _RED)
    p.line(_smooth([(-1.12, -0.35), (-1.05, -0.95), (-0.68, -1.15)], False), 0.13, _BONE)
    for side in (-1, 1):
        p.shape([(side * 1.30, 0.02), (side * 2.05, 0.30), (side * 1.78, 0.62), (side * 2.05, 0.98), (side * 1.30, 0.72)], _GOLD)
    p.shape(_smooth([(-1.62, -0.30), (-0.80, -0.06), (0.0, 0.0), (0.80, -0.06), (1.62, -0.30)], False)
            + _smooth([(1.62, 0.42), (0.80, 0.66), (0.0, 0.72), (-0.80, 0.66), (-1.62, 0.42)], False), _BONE)
    m = [(0, 1), (0.02, 0), (0.5, 0.62), (0.98, 0), (1, 1)]
    for x, y in ((-1.02, 0.12), (0.56, 0.12)):
        p.line([(x + a * 0.46, y + b * 0.42) for a, b in m], 0.10)
    p.line(_round((0.0, 0.36), 0.22), 0.10)


def _swallow(p: Pen) -> None:
    p.shape(_smooth([(-0.10, 0.30), (0.55, 0.92), (1.05, 1.90), (0.55, 1.42), (0.42, 1.95), (0.05, 1.20), (-0.30, 0.72)]), _BLUE)
    p.shape(_smooth([(0.05, -0.32), (0.75, -1.02), (1.35, -1.32), (2.05, -1.35), (1.75, -0.72), (1.25, -0.22), (0.55, 0.32), (0.10, 0.32)]), _BLUE)
    p.shape(_smooth([(-0.42, -0.30), (-1.02, -0.05), (-1.62, 0.58), (-1.85, 1.35), (-1.15, 1.05), (-0.62, 0.72), (-0.12, 0.42)]), _BLUE)
    p.shape(_smooth([(-1.32, -1.42), (-0.95, -1.38), (-0.40, -0.92), (0.22, -0.15), (0.42, 0.62), (0.05, 0.72), (-0.52, 0.18),
                     (-0.98, -0.55), (-1.15, -0.98), (-1.62, -1.12)]), _BLUE)
    p.shape(_smooth([(-0.92, -0.72), (-0.62, -0.62), (-0.12, 0.05), (0.12, 0.55), (-0.35, 0.18), (-0.78, -0.32)]), _BONE, 0.05)
    p.shape(_smooth([(-1.20, -1.05), (-0.92, -0.98), (-0.72, -0.68), (-0.95, -0.62)]), _RED, 0.05)
    p.dot((-1.12, -1.20), 0.07, _BONE)
    for x, y in ((0.95, -0.92), (1.25, -0.88), (0.68, -0.68)):
        p.line([(x, y), (x + 0.32, y + 0.42)], 0.06, _BONE)
    for x, y in ((-1.10, 0.32), (-1.32, 0.62), (-0.82, 0.12)):
        p.line([(x, y), (x + 0.22, y + 0.42)], 0.06, _BONE)


def _dagger(p: Pen) -> None:
    p.shape([(-0.34, -0.55), (0.34, -0.55), (0.28, 1.05), (0.0, 1.95), (-0.28, 1.05)], _GREY)
    p.line([(0, -0.42), (0, 1.50)], 0.06)
    p.line([(-0.16, -0.38), (-0.16, 0.92)], 0.07, _BONE)
    p.shape(_smooth(_both([(0.10, -0.95), (0.62, -0.82), (1.12, -0.98), (1.18, -0.62), (0.62, -0.46), (0.12, -0.50)])), _GOLD)
    p.shape([(-0.20, -1.65), (0.20, -1.65), (0.24, -0.92), (-0.24, -0.92)], _RED)
    for y in (-1.45, -1.25, -1.05):
        p.line([(-0.20, y + 0.05), (0.20, y - 0.05)], 0.06)
    p.shape(_round((0, -1.82), 0.24), _GOLD)
    snake = _smooth([(0.62, 1.62), (0.05, 1.42), (-0.55, 1.02), (0.0, 0.62), (0.55, 0.22), (0.0, -0.16), (-0.92, -0.10), (-1.15, -0.72), (-0.82, -1.32)], False)
    for first, last in ((0, 30), (42, 58), (70, len(snake))):
        p.taper(snake[first:last], 0.22 + 0.28 * first / len(snake), 0.22 + 0.28 * last / len(snake))
        p.taper(snake[first:last], 0.06 + 0.28 * first / len(snake), 0.06 + 0.28 * last / len(snake), _GREEN)
    p.shape(_moved(_smooth([(0.0, -0.45), (0.26, -0.10), (0.16, 0.28), (-0.16, 0.28), (-0.26, -0.10)]), (-0.72, -1.52), 28), _GREEN)
    p.dot((-0.66, -1.58), 0.05)
    p.line([(-0.52, -1.90), (-0.40, -2.12)], 0.05, _RED)


def _nautical(p: Pen) -> None:
    rim = _star((0, 0.10), 1.92, 5, 0.42)
    for n in range(10):
        p.shape([(0, 0.10), rim[n], rim[(n + 1) % 10]], _RED if n % 2 else _DARK, 0.07)
    p.line([*rim, rim[0], rim[1]], 0.12)


def _web(p: Pen) -> None:
    turns = np.radians(np.arange(8) * 45 + 10)
    for a in turns:
        p.line([(0, 0), (2.0 * np.cos(a), 2.0 * np.sin(a))], 0.07)
    for far in (0.50, 0.92, 1.36, 1.80):
        for a, b in zip(turns, np.roll(turns, -1)):
            b = b if b > a else b + 2 * np.pi
            t = np.linspace(0, 1, 14)
            r = far * (1 - 0.32 * np.sin(np.pi * t) * (1 - 0.25 * np.sin(np.pi * t)))
            p.line(list(zip((r * np.cos(a + (b - a) * t)).tolist(), (r * np.sin(a + (b - a) * t)).tolist())), 0.07)
    for side in (-1, 1):
        for lift in (-0.42, -0.12, 0.18, 0.48):
            p.line(_smooth([(0.62, 0.72 + lift * 0.4), (0.62 + side * 0.42, 0.60 + lift * 0.9), (0.62 + side * 0.62, 0.86 + lift * 1.3)], False), 0.07)
    p.shape(_round((0.62, 0.92), 0.27, squash=1.2), _RED, 0.09)
    p.dot((0.62, 0.52), 0.17)


def _snake(p: Pen) -> None:
    way = np.linspace(0, 1, 260)
    turn = way * 3.6 * np.pi
    x, y = 1.18 * np.sin(turn) * (1 - 0.25 * way), 1.84 - 2.94 * way
    wide = 0.20 + 0.42 * np.sin(np.pi * way.clip(0, 1) ** 0.7) ** 0.8
    for grow, color in ((0.0, _INK), (-0.17, _GREEN)):
        for n in range(len(way)):
            p.dot((x[n], y[n]), max((wide[n] + grow) / 2, 0.02), color)
    for n in range(14, 236, 12):
        p.dot((x[n], y[n]), wide[n] * 0.16, _GOLD)
    head = (x[-1], y[-1])
    p.line([(head[0] - 0.05, head[1] - 0.45), (head[0] - 0.10, head[1] - 0.72), (head[0] - 0.28, head[1] - 0.86)], 0.06, _RED)
    p.line([(head[0] - 0.10, head[1] - 0.72), (head[0] + 0.08, head[1] - 0.88)], 0.06, _RED)
    p.shape(_moved(_smooth([(0.0, -0.52), (0.34, -0.12), (0.22, 0.30), (-0.22, 0.30), (-0.34, -0.12)]), head, -6), _GREEN)
    for side in (-1, 1):
        p.dot((head[0] + side * 0.15, head[1] - 0.10), 0.06, _GOLD)


def _repeated(draw: Callable[[Pen, float], None], period: float) -> Callable[[Pen], None]:
    def paint(p: Pen) -> None:
        for n in (-1, 0, 1):
            draw(p, n * period)
    return paint


def _edges(p: Pen, far: float) -> None:
    for x in (-far, far):
        p.line([(x, -9), (x, 9)], 0.14)


def _braid(p: Pen) -> None:
    for over in (False, True):
        for strand in (0, 1):
            for half in range(-3, 4):
                if (half % 2 == 0) != over:
                    continue
                t = np.linspace(half, half + 1, 30) * np.pi
                dots = list(zip((0.62 * np.sin(t / 1 + strand * np.pi)).tolist(), (t / (2 * np.pi) * _BRAID - 0.25 * _BRAID).tolist()))
                p.line(dots, 0.52)
                p.line(dots, 0.30, _GREEN)
    _edges(p, 1.05)


def _wire(p: Pen, y: float) -> None:
    t = np.linspace(0, 2 * np.pi, 60)
    for side in (-1, 1):
        p.line(list(zip((side * 0.13 * np.sin(t)).tolist(), (y - _WIRE / 2 + t / (2 * np.pi) * _WIRE).tolist())), 0.10)
    for way in (-1, 1):
        p.taper([(a * way * 0.62, y + a * 0.34) for a in np.linspace(0, 1, 30)], 0.12, 0.03)
        p.taper([(a * way * 0.62, y - a * 0.34) for a in np.linspace(0, 1, 30)], 0.12, 0.03)
    p.line([(-0.24, y - 0.05), (0.24, y - 0.05)], 0.09)
    p.line([(-0.24, y + 0.05), (0.24, y + 0.05)], 0.09)


def _chain(p: Pen, y: float) -> None:
    p.line(_round((0, y), 0.36, squash=1.45), 0.26)
    p.line(_round((0, y), 0.36, squash=1.45), 0.10, _GREY)
    p.line([(0, y + 0.42), (0, y + _CHAIN - 0.42)], 0.30)
    p.line([(0, y + 0.42), (0, y + _CHAIN - 0.42)], 0.13, _GREY)


def _blades(p: Pen, y: float) -> None:
    for way in (-1, 1):
        for size, shift in ((1.0, 0.0), (0.62, 0.62)):
            p.shape([(way * a * size, y + shift + b * size) for a, b in
                     _smooth([(0.05, -0.62), (0.55, -0.42), (1.35, 0.42), (0.62, 0.12), (0.10, 0.42)])], _INK, 0.03)
    p.shape([(0, y - 0.42), (0.18, y), (0, y + 0.42), (-0.18, y)], None, 0.07)


_BRAID, _WIRE, _CHAIN, _BLADES = 1.90, 1.30, 1.60, 1.35

SKETCHES: Dict[str, Sketch] = {
    "anchor": Sketch("Якорь", "classic", _anchor),
    "skull": Sketch("Череп", "classic", _skull),
    "rose": Sketch("Роза", "classic", _rose),
    "heart": Sketch("Сердце", "classic", _heart),
    "swallow": Sketch("Ласточка", "classic", _swallow),
    "dagger": Sketch("Кинжал", "classic", _dagger),
    "star": Sketch("Звезда", "classic", _nautical),
    "web": Sketch("Паутина", "classic", _web),
    "snake": Sketch("Змея", "classic", _snake),
    "braid": Sketch("Плетёнка", "band", _braid, _BRAID),
    "wire": Sketch("Колючая проволока", "band", _repeated(_wire, _WIRE), _WIRE),
    "chain": Sketch("Цепь", "band", _repeated(_chain, _CHAIN), _CHAIN),
    "blades": Sketch("Клинки", "band", _repeated(_blades, _BLADES), _BLADES),
}


def known(sketch: object) -> bool:
    return isinstance(sketch, str) and (sketch in SKETCHES or own.file(sketch) is not None)


def period(sketch: str) -> float:
    """Через сколько повторяется узор вокруг руки, 0 - это не узор"""
    return SKETCHES[sketch].period if sketch in SKETCHES else 0.0


@lru_cache(maxsize=32)
def image(sketch: str) -> Image.Image:
    """Эскиз с прозрачным фоном. У узора вокруг руки - один повтор"""
    if sketch not in SKETCHES:
        with Image.open(own.file(sketch)) as drawn:
            return drawn.convert("RGBA").convert("RGBa")
    found = SKETCHES[sketch]
    pen = Pen(found.period or 2 * SPAN)
    found.draw(pen)
    # Цвет краёв иначе смешался бы с чернотой прозрачного фона
    return pen.image.convert("RGBa")


def thumb(sketch: str, side: int = 96) -> bytes:
    """PNG для плитки, узор вокруг руки - полосой"""
    whole = image(sketch).convert("RGBA")
    if period(sketch):
        times = whole.width // whole.height + 1
        band = Image.new("RGBA", (whole.width, whole.height * times))
        for n in range(times):
            band.paste(whole, (0, whole.height * n))
        whole = band.crop((0, 0, whole.width, whole.width)).rotate(90)
    out = io.BytesIO()
    whole.resize((side, side), Image.BOX).save(out, "PNG")
    return out.getvalue()


def resized(sketch: str, fine: float) -> np.ndarray:
    """(H, W, 4) эскиз, `fine` точек на единицу, от 0 до 255"""
    whole = image(sketch)
    wide, high = (max(round(side * fine), 2) for side in (2 * SPAN, period(sketch) or 2 * SPAN))
    how = Image.BOX if wide <= whole.width else Image.BICUBIC
    return np.asarray(whole.resize((wide, high), how).convert("RGBA"), np.float32)
