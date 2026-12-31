"""Эскиз на развёрнутой руке: рисуется картинкой, а на кожу ложится по месту на руке"""

from __future__ import annotations

from typing import Optional

import numpy as np
from PIL import ImageFilter

from src.services.arm_bare.looks.spot import GIRTH, Spot
from src.services.arm_bare.looks.strokes import Point, Strokes
from src.services.arm_wear import ink

AROUND = 2 * np.pi * GIRTH              # высота эскиза, что обходит руку кругом
_FROM, _TO = -5.0, 20.0                 # вдоль руки: пальцы и плечо
_FINE = 64                              # точек на единицу


class Flash(Strokes):
    """Вправо - от запястья к локтю, вниз - вокруг руки, середина повёрнута к игроку"""

    def __init__(self, to: float = _TO) -> None:
        self._to = max(to, _TO)
        super().__init__("L", -_FROM, self._to - _FROM, AROUND, _FINE, 255)

    def ring(self, at: Point, radius: float, wide: float, shade: int = 255) -> None:
        (x, y), = self._at([at])
        size = (radius + wide / 2) * _FINE
        self._draw.ellipse((x - size, y - size, x + size, y + size), None, shade, max(round(wide * _FINE), 1))

    def soft(self, size: float) -> "Flash":
        """Размытая копия"""
        out = Flash()
        out.image = self.image.filter(ImageFilter.GaussianBlur(size * _FINE))
        return out

    def on(self, spot: Spot, left: Optional[bool] = None, shake: float = 0.0, band: bool = False) -> np.ndarray:
        """(N,) сила рисунка от 0 до 1. `left` - только на левой руке или только на правой,
        `shake` - дрожь руки мастера, `band` - узор растянут на весь обхват и сходится сам с собой"""
        out = np.zeros(len(spot.along), np.float32)
        box = self.image.getbbox()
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
        uv = np.stack([(x - _FROM) / (self._to - _FROM), 0.5 - y / AROUND], -1)
        out[at] = ink.smooth(np.asarray(self.image, np.float32)[..., None] / 255, uv)[..., 0]
        return out
