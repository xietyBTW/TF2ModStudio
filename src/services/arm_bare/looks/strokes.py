"""Черты, точки и пятна, из которых сложены эскизы"""

from __future__ import annotations

from typing import Iterable, List, Optional, Tuple, Union

import numpy as np
from PIL import Image, ImageDraw

Point = Tuple[float, float]
Ink = Union[int, Tuple[int, ...]]


class Strokes:
    """Картинка `wide` на `high` единиц, в единице `fine` точек. Ноль по высоте посередине, а по
    ширине в `left` от края. `ink` - цвет, пока не назван другой"""

    def __init__(self, mode: str, left: float, wide: float, high: float, fine: int, ink: Ink) -> None:
        self.image = Image.new(mode, (round(wide * fine), round(high * fine)))
        self._draw = ImageDraw.Draw(self.image)
        self._left, self._high, self._fine, self._ink = left, high, fine, ink

    def _at(self, points: Iterable[Point]) -> List[Point]:
        return [((x + self._left) * self._fine, (y + self._high / 2) * self._fine) for x, y in points]

    def _color(self, ink: Optional[Ink]) -> Ink:
        return self._ink if ink is None else ink

    def line(self, points: Iterable[Point], wide: float, ink: Optional[Ink] = None, blunt: bool = False) -> None:
        dots = self._at(points)
        self._draw.line(dots, self._color(ink), max(round(wide * self._fine), 1), "curve")
        for at in () if blunt else (dots[0], dots[-1]):
            self._disc(at, wide / 2, ink)

    def taper(self, points: Iterable[Point], wide: Iterable[float], ink: Optional[Ink] = None) -> None:
        """Черта, у которой своя ширина в каждой точке"""
        for at, size in zip(self._at(points), wide):
            self._disc(at, size / 2, ink)

    def dot(self, at: Point, radius: float, ink: Optional[Ink] = None) -> None:
        self._disc(self._at([at])[0], radius, ink)

    def shape(self, points: Iterable[Point], ink: Optional[Ink] = None) -> None:
        self._draw.polygon(self._at(points), self._color(ink))

    def _disc(self, at: Point, radius: float, ink: Optional[Ink]) -> None:
        (x, y), size = at, radius * self._fine
        self._draw.ellipse((x - size, y - size, x + size, y + size), self._color(ink))


def turned(points: Iterable[Point], at: Point, degrees: float = 0.0, size: float = 1.0) -> List[Point]:
    """Точки, повёрнутые вокруг нуля и перенесённые в `at`"""
    c, s = np.cos(np.radians(degrees)) * size, np.sin(np.radians(degrees)) * size
    return [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in points]


def star(at: Point, size: float, degrees: float = 0.0) -> List[Point]:
    """Пять лучей, без поворота первый смотрит вверх"""
    turn = np.radians(np.arange(10) * 36 - 90)
    far = np.where(np.arange(10) % 2, 0.42, 1.0)
    return turned(np.column_stack([np.cos(turn) * far, np.sin(turn) * far]), at, degrees, size)
