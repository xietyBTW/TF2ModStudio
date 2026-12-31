"""Наколка на коже: эскиз переносится на руку по месту каждого пикселя, поэтому на швах
развёртки он не рвётся"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np

from src.services.arm_bare.looks.sketches import SPAN, period, resized
from src.services.arm_bare.looks.spot import GIRTH, Spot
from src.services.arm_wear.skin_art import Tattoo
from src.services.arm_wear.surface import wrapped

_FINE = 60                              # пикселей на единицу руки, столько же, сколько на картинке кожи
_LIGHT = np.float32([0.3, 0.6, 0.1])
_FRESH = 0.92                           # совсем непрозрачной краска под кожей не бывает


class Print(NamedTuple):
    at: np.ndarray                      # (K,) номера пикселей руки
    color: np.ndarray                   # (K, 3)
    share: np.ndarray                   # (K,)

    def on(self, skin: np.ndarray, power: float, shade: np.ndarray) -> None:
        """`shade` - (N,), см. shaded"""
        part = skin[self.at, :3]
        color = self.color * shade[self.at][:, None]
        skin[self.at, :3] = part + (color - part) * (self.share * np.float32(power * _FRESH))[:, None]


def usual(picture: np.ndarray, worn: np.ndarray) -> float:
    """Яркость обычного места кожи"""
    skin = picture.reshape(-1, picture.shape[2])[np.flatnonzero(worn)[::101], :3]
    return max(float(np.median(skin @ _LIGHT)), 1.0)


def shaded(skin: np.ndarray, usual: float) -> np.ndarray:
    """(N,) во сколько раз краска темнее своей. Складки и тень кожи видны и сквозь неё, а на
    тёмной коже она вся темнее"""
    return ((0.45 + 0.55 / usual * (skin[:, :3] @ _LIGHT)) * (0.4 + 0.6 * min(1.0, usual / 160))).astype(np.float32)


def faded(spot: Spot, at=slice(None)) -> np.ndarray:
    """Где краска под кожей слабее, по пикселям руки `at`"""
    return (0.86 + 0.35 * (spot.noise(0.5, 8)[at] - 0.5) + 0.35 * (spot.noise(0.16, 9)[at] - 0.5)).clip(0, 1)


def stamped(spot: Spot, tattoo: Tattoo) -> Print:
    """Как лежит наколка. Сила её сюда не входит"""
    repeat = period(tattoo.sketch)
    around = wrapped(spot.turn - np.radians(tattoo.turn))
    at = np.flatnonzero(spot.left == tattoo.left)
    if repeat:
        # Узор сходится сам с собой, поэтому повторов целое число
        count = max(round(2 * np.pi * GIRTH / (repeat * tattoo.size)), 1)
        size = 2 * np.pi * GIRTH / count / repeat
        at = at[np.abs(spot.along[at] - tattoo.along) < SPAN * size]
        x, y = (spot.along[at] - tattoo.along) / size, around[at] / (2 * np.pi) * count * repeat
    else:
        size, reach = tattoo.size, SPAN * tattoo.size * 2 ** 0.5
        along, off = spot.along - tattoo.along, around * spot.far
        at = at[(np.abs(along[at]) < reach) & (np.abs(off[at]) < reach)]
        # Верх эскиза смотрит на кисть: так его видит сам игрок
        c, s = np.cos(np.radians(tattoo.angle)), np.sin(np.radians(tattoo.angle))
        x, y = (-off[at] * c + along[at] * s) / size, (off[at] * s + along[at] * c) / size
        inside = (np.abs(x) < SPAN) & (np.abs(y) < SPAN)
        at, x, y = at[inside], x[inside], y[inside]
    fine = _FINE * size
    seen = _sampled(resized(tattoo.sketch, fine), (x + SPAN) * fine, (y + (repeat or 2 * SPAN) / 2) * fine)
    drawn = seen[:, 3] > 0
    at, color, share = at[drawn], seen[drawn, :3], seen[drawn, 3] / 255
    if tattoo.color:
        # Одной краской: светлое в эскизе становится разбавленным
        share = share * (1 - 0.8 * (color @ _LIGHT) / 255)
        color = np.broadcast_to(np.float32([int(tattoo.color[n:n + 2], 16) for n in (1, 3, 5)]), color.shape)
    return Print(at, color, (share * faded(spot, at)).astype(np.float32))


def _sampled(image: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """(K, 4) цвет между пикселями. За краем картинка повторяется"""
    high, wide = image.shape[:2]
    left, top = np.floor(x - 0.5), np.floor(y - 0.5)
    by_x, by_y = (x - 0.5 - left)[:, None].astype(np.float32), (y - 0.5 - top)[:, None].astype(np.float32)
    left, top = left.astype(int), top.astype(int)
    a, b = (image[(top + n) % high, left.clip(0, wide - 1)] * (1 - by_x) + image[(top + n) % high, (left + 1).clip(0, wide - 1)] * by_x
            for n in (0, 1))
    return a * (1 - by_y) + b * by_y
