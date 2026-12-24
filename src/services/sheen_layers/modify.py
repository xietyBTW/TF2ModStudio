"""
Правки готового слоя: куда он ляжет и что с ним сделать после отрисовки

Вид слоя о них не знает: он рисует свою картинку на весь бок оружия, а
копии, поворот, рябь и свечение одинаковы для всех видов
"""

from __future__ import annotations

import math
from typing import Callable, Optional

import numpy as np

from src.services.sheen_layers.plane import Plane, halo, resized


def eased(how: str, s: float) -> float:
    """Доля пути 0…1 для доли времени 0…1"""
    if how == "in":
        return s * s
    if how == "out":
        return 1 - (1 - s) ** 2
    if how == "both":
        return s * s * (3 - 2 * s)
    if how == "spring":
        return 1 - math.cos(s * math.pi * 4.5) * (1 - s) ** 2
    if how == "steps":
        return min(1.0, math.floor(s * 8) / 7)
    return s


def placement(spec: dict, plane: Plane) -> Optional[Callable[[np.ndarray], np.ndarray]]:
    """Перенос точек слоя: сдвиг, поворот, размер, копии и отражение. None -
    слой лежит как нарисован"""
    tx, ty, mirror = spec["tile_x"], spec["tile_y"], spec["mirror"]
    if (tx, ty, mirror, spec["turn"], spec["zoom"], spec["shift_x"], spec["shift_y"]) \
            == (1, 1, "none", 0, 1, 0, 0):
        return None
    aspect = plane.aspect
    dx = plane.x - np.float32(aspect * (0.5 + spec["shift_x"]))
    dy = plane.y - np.float32(0.5 + spec["shift_y"])
    a = math.radians(spec["turn"])
    c, s = np.float32(math.cos(a) / spec["zoom"]), np.float32(math.sin(a) / spec["zoom"])
    u = (dx * c + dy * s) / aspect + np.float32(0.5)
    v = (dy * c - dx * s) + np.float32(0.5)
    if tx > 1 or ty > 1:
        # Копии заполняют весь бок: повёрнутая сетка не оставляет пустых углов
        u = (u * tx) % 1
        v = (v * ty) % 1
    if mirror in ("x", "both"):
        u = 1 - np.abs(2 * u - 1)
    if mirror in ("y", "both"):
        v = 1 - np.abs(2 * v - 1)
    return _sampler(u, v, plane.h, plane.w)


def _sampler(u: np.ndarray, v: np.ndarray, h: int, w: int) -> Callable[[np.ndarray], np.ndarray]:
    inside = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    fx, fy = u * w - 0.5, v * h - 0.5
    x0, y0 = np.floor(fx), np.floor(fy)
    tx, ty = (fx - x0).astype(np.float32), (fy - y0).astype(np.float32)
    x0, y0 = x0.astype(np.intp), y0.astype(np.intp)
    corners = []
    for ox, wx in ((0, 1 - tx), (1, tx)):
        for oy, wy in ((0, 1 - ty), (1, ty)):
            at = np.clip(y0 + oy, 0, h - 1) * w + np.clip(x0 + ox, 0, w - 1)
            corners.append((at, (wx * wy * inside).astype(np.float32)))

    def sample(field: np.ndarray) -> np.ndarray:
        if field.ndim == 3:
            return np.stack([sample(channel) for channel in field])
        flat = np.ascontiguousarray(field).ravel()
        return sum(flat[at] * weight for at, weight in corners)
    return sample


class Finisher:
    """Эффекты слоя по кадрам. Шлейф помнит прошлый кадр, поэтому кадры
    обязаны идти подряд"""

    def __init__(self, spec: dict, plane: Plane) -> None:
        self.s, self.plane = spec, plane
        self.tail: Optional[np.ndarray] = None
        self.keep = 0.5 ** (1 / (1 + 14 * spec["echo"])) if spec["echo"] else 0
        self.rng = np.random.default_rng(7)
        if spec["wobble"]:
            self.wave = (plane.x[0] * (2 * np.pi * spec["wobble_n"] / plane.aspect)).astype(np.float32)
            self.rows = (np.arange(plane.h, dtype=np.float32))[:, None]
        if spec["dust"]:
            self.dust = self.rng.random((plane.h, plane.w)).astype(np.float32)
        if spec["scan"]:
            self.lines = plane.y * np.float32(2 * np.pi * 14)

    def __call__(self, lum: np.ndarray, s: float) -> np.ndarray:
        sp, h, w = self.s, self.plane.h, self.plane.w
        if sp["wobble"]:
            lum = self._wobble(lum, s)
        if sp["pixel"]:
            ny = max(2, round(1 / sp["pixel"]))
            lum = resized(resized(lum, max(2, round(ny * self.plane.aspect)), ny), w, h, smooth=False)
        if sp["crisp"]:
            lum = np.clip((lum - 0.5) * np.float32(1 + 14 * sp["crisp"]) + 0.5, 0, 1)
        if sp["contour"] == "yes":
            edge = np.clip(lum, 0, 1)
            lum = 4 * edge * (1 - edge)
        if sp["dust"]:
            dy, dx = (int(v) for v in self.rng.integers(0, (h, w)))
            lum = lum * (1 - np.float32(sp["dust"]) * np.roll(self.dust, (dy, dx), (0, 1)))
        if sp["scan"]:
            lum = lum * (1 - np.float32(sp["scan"] / 2) * (1 + np.cos(self.lines - np.float32(s * 12))))
        if sp["glow"]:
            lum = np.maximum(lum, np.clip(lum + np.float32(sp["glow"]) * halo(lum), 0, 1))
        if self.keep:
            if self.tail is not None:
                lum = np.maximum(lum, self.tail * np.float32(self.keep))
            self.tail = lum
        return lum

    def _wobble(self, lum: np.ndarray, s: float) -> np.ndarray:
        h = self.plane.h
        at = self.rows + np.float32(self.s["wobble"] * h) * np.sin(self.wave + np.float32(2 * np.pi * 2 * s))
        np.clip(at, 0, h - 1, out=at)
        top = at.astype(np.intp)
        f = at - top
        low = np.minimum(top + 1, h - 1)
        return np.take_along_axis(lum, top, 0) * (1 - f) + np.take_along_axis(lum, low, 0) * f


class PatternFinish:
    """Обработка узора целиком (fields.FINISH)"""

    def __init__(self, spec: dict, plane: Plane) -> None:
        self.s = spec
        edges = spec.get("edges", 0)
        self.shade = None
        if edges:
            near = np.minimum(np.minimum(plane.x, plane.aspect - plane.x) * 1.4,
                              np.minimum(plane.y, 1 - plane.y) * 2.8)
            self.shade = (1 - np.float32(edges) * (1 - np.clip(near, 0, 1))).astype(np.float32)

    def time(self, t: float) -> float:
        """Какую долю прохода показать в доле t"""
        if self.s.get("play") == "back":
            t = 1 - abs(2 * t - 1)
        return eased(self.s.get("tempo", "even"), t)

    def __call__(self, field: np.ndarray) -> np.ndarray:
        """Один канал кадра 0…1 на месте"""
        bloom, contrast, bright = (self.s.get(k, d) for k, d in (("bloom", 0), ("contrast", 0), ("bright", 1)))
        if contrast:
            field -= 0.5
            field *= 1 + 3 * contrast
            field += 0.5
            np.clip(field, 0, 1, out=field)
        if bloom:
            field += np.float32(bloom) * halo(field)
        if self.shade is not None:
            field *= self.shade
        if bright != 1:
            field *= np.float32(bright)
        return field
