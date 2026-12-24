"""Эскиз на развёрнутой руке: рисуется картинкой, а на кожу ложится по месту на руке"""

from __future__ import annotations

from typing import Iterable, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from src.services.arm_bare.looks.spot import GIRTH, Spot
from src.services.arm_wear import ink

Point = Tuple[float, float]

AROUND = 2 * np.pi * GIRTH              # высота эскиза, что обходит руку кругом
_FROM, _TO = -5.0, 20.0                 # вдоль руки: пальцы и плечо
_FINE = 64                              # точек на единицу


class Flash:
    """Вправо - от запястья к локтю, вниз - вокруг руки, середина повёрнута к игроку"""

    def __init__(self) -> None:
        self._image = Image.new("L", (round((_TO - _FROM) * _FINE), round(AROUND * _FINE)))
        self._pen = ImageDraw.Draw(self._image)

    @staticmethod
    def _at(points: Iterable[Point]) -> list:
        return [((x - _FROM) * _FINE, (y + AROUND / 2) * _FINE) for x, y in points]

    def line(self, points: Sequence[Point], wide: float, shade: int = 255, blunt: bool = False) -> None:
        dots = self._at(points)
        self._pen.line(dots, shade, max(round(wide * _FINE), 1), "curve")
        for x, y in () if blunt else (dots[0], dots[-1]):
            self._round(x, y, wide * _FINE / 2, shade)

    def taper(self, points: np.ndarray, wide: np.ndarray, shade: int = 255) -> None:
        """Черта, у которой своя ширина в каждой точке"""
        for (x, y), size in zip(self._at(points), wide):
            self._round(x, y, size * _FINE / 2, shade)

    def dot(self, at: Point, radius: float, shade: int = 255) -> None:
        (x, y), = self._at([at])
        self._round(x, y, radius * _FINE, shade)

    def ring(self, at: Point, radius: float, wide: float, shade: int = 255) -> None:
        (x, y), = self._at([at])
        size = (radius + wide / 2) * _FINE
        self._pen.ellipse((x - size, y - size, x + size, y + size), None, shade, max(round(wide * _FINE), 1))

    def shape(self, points: Iterable[Point], shade: int = 255) -> None:
        self._pen.polygon(self._at(points), shade)

    def _round(self, x: float, y: float, size: float, shade: int) -> None:
        self._pen.ellipse((x - size, y - size, x + size, y + size), shade)

    def soft(self, size: float) -> "Flash":
        """Размытая копия"""
        out = Flash()
        out._image = self._image.filter(ImageFilter.GaussianBlur(size * _FINE))
        return out

    def shifted(self, by: float) -> "Flash":
        """Копия, сдвинутая вокруг руки"""
        out = Flash()
        out._image.paste(self._image, (0, round(by * _FINE)))
        return out

    def on(self, spot: Spot, left: Optional[bool] = None, shake: float = 0.0, band: bool = False) -> np.ndarray:
        """(N,) сила рисунка от 0 до 1. `left` - только на левой руке или только на правой,
        `shake` - дрожь руки мастера, `band` - узор растянут на весь обхват и сходится сам с собой"""
        out = np.zeros(len(spot.along), np.float32)
        box = self._image.getbbox()
        if box is None:
            return out
        a, b = _FROM + (box[0] - 1) / _FINE, _FROM + (box[2] + 1) / _FINE
        at = np.flatnonzero((spot.along > a - shake) & (spot.along < b + shake))
        at = at if left is None else at[spot.left[at] == left]
        x, y = spot.along[at], spot.turn[at] * (GIRTH if band else spot.far[at])
        if shake:
            x = x + shake * (spot.noise(0.9, 20)[at] - 0.5)
            y = y + shake * (spot.noise(0.9, 21)[at] - 0.5)
        inside = (x > a) & (x < b) & (band | (np.abs(y) < AROUND / 2))
        at, x, y = at[inside], x[inside], y[inside]
        uv = np.stack([(x - _FROM) / (_TO - _FROM), 0.5 - y / AROUND], -1)
        out[at] = ink.smooth(np.asarray(self._image, np.float32)[..., None] / 255, uv)[..., 0]
        return out


def turned(points: Iterable[Point], at: Point, degrees: float = 0.0, size: float = 1.0) -> list:
    """Точки, повёрнутые вокруг нуля и перенесённые в `at`"""
    c, s = np.cos(np.radians(degrees)) * size, np.sin(np.radians(degrees)) * size
    return [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x, y in points]
