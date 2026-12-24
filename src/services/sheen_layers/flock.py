"""Стаи: много одинаковых штампов плывут по оружию - фигуры и штрихи"""

from __future__ import annotations

import math

import numpy as np

from src.services.sheen_layers.base import Layer, register
from src.services.sheen_layers.fields import times
from src.services.sheen_layers.figures import FORMS, stamp
from src.services.sheen_layers.plane import paste

#: Поворот штампа шагами: готовых картинок немного, а вращение гладкое
_TURNS = 24


class _Flock(Layer):
    """`self.sizes` - размер каждого, `mark` отдаёт штамп. Ушедшие за край
    возвращаются с другого, поэтому стая не редеет"""

    def prepare(self) -> None:
        rng = np.random.default_rng(int(self.s["seed"]))
        n = int(self.s["count"])
        self.q0, self.r0 = rng.random(n), rng.random(n)
        self.pace = 1 - 0.5 * rng.random(n)             # ближние быстрее дальних
        self.phase0 = rng.random(n)
        self.sizes = 1 - float(self.s.get("spread", 0)) * rng.random(n)
        a = math.radians(float(self.s["angle"]))
        self.dir = math.cos(a), math.sin(a)
        self.span = self.motion[2]
        self.cross = self.aspect * abs(self.dir[1]) + abs(self.dir[0])
        self.margin = self.reach()
        self.cache: dict = {}

    def reach(self) -> float:
        """На сколько высот штамп выступает за свою точку"""
        return float(self.s["size"])

    def mark(self, i: int, s: float) -> np.ndarray:
        raise NotImplementedError

    def draw(self, s: float) -> np.ndarray:
        out = self.blank()
        c, sn = self.dir
        room = self.span + 2 * self.margin
        sway = float(self.s.get("sway", 0))
        for i in range(len(self.q0)):
            q = (self.q0[i] + float(self.s["speed"]) * self.pace[i] * s) % 1 * room - self.margin - self.span / 2
            r = (self.r0[i] - 0.5) * self.cross
            if sway:
                r += sway * math.sin(2 * math.pi * (2 * s + self.phase0[i]))
            x = self.aspect / 2 + q * c - r * sn
            y = 0.5 + q * sn + r * c
            paste(out, self.mark(i, s), round(x * self.plane.px_x), round(y * self.plane.px_y), 1.0)
        return out


@register
class Shapes(_Flock):
    kind = "shapes"
    label = ("Фигуры", "Shapes")
    section = "shapes"
    fields = [
        ("form", "choice", "star", tuple(FORMS), None, None, ("Фигура", "Shape")),
        ("count", "range", 14, 1, 80, 1, ("Сколько", "Amount")),
        ("size", "range", 0.25, 0.04, 1, 0.01, ("Размер", "Size")),
        ("spread", "range", 0.5, 0, 0.9, 0.05, ("Разброс размера", "Size variation")),
        ("angle", "angle", 0, 0, 359, 1, ("Куда летят", "Direction")),
        ("speed", "range", 1, 0, 4, 0.1, ("Скорость", "Speed")),
        ("spin", "range", 0.3, -3, 3, 0.1, ("Вращение", "Spin")),
        ("sway", "range", 0.05, 0, 0.5, 0.01, ("Покачивание", "Sway")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("form", "count", "size", "angle", "speed", "spin")
    ideas = [
        (("Крупные и редкие", "Large and rare"), {"count": times(0.4), "size": times(2.2)}),
        (("Мелкая россыпь", "Small scatter"), {"count": times(3), "size": times(0.5)}),
        (("Гуще", "Denser"), {"count": times(2.2)}),
        (("Кружатся", "Spinning"), {"spin": 2, "sway": 0.2}),
    ]
    labels = FORMS

    def mark(self, i: int, s: float) -> np.ndarray:
        spin = float(self.s["spin"])
        turn = round((self.phase0[i] * bool(spin) + spin * s) * _TURNS) % _TURNS
        size = round(self.sizes[i] * 8) / 8 * float(self.s["size"])
        key = size, turn
        if key not in self.cache:
            self.cache[key] = stamp(self.s["form"], size * self.plane.px_x, size * self.plane.px_y,
                                    turn * 360 / _TURNS)
        return self.cache[key]


@register
class Streaks(_Flock):
    kind = "streaks"
    label = ("Штрихи", "Streaks")
    section = "nature"
    fields = [
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("count", "range", 30, 1, 120, 1, ("Сколько", "Amount")),
        ("long", "range", 0.8, 0.05, 3, 0.05, ("Длина", "Length")),
        ("size", "range", 0.04, 0.01, 0.3, 0.01, ("Толщина", "Thickness")),
        ("speed", "range", 2, 0.1, 6, 0.1, ("Скорость", "Speed")),
        ("tail", "range", 0.8, 0, 1, 0.05, ("Хвост", "Tail")),
        ("spread", "range", 0.5, 0, 0.9, 0.05, ("Разброс длины", "Length variation")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("angle", "count", "long", "size", "speed")
    ideas = [
        (("Длиннее", "Longer"), {"long": times(2.2)}),
        (("Тонкий дождь", "Thin rain"), {"count": times(3), "size": times(0.4)}),
        (("Толстые мазки", "Thick strokes"), {"count": times(0.5), "size": times(3)}),
        (("Короткие штрихи", "Short dashes"), {"long": times(0.35), "tail": 0}),
    ]

    def reach(self) -> float:
        return float(self.s["long"]) / 2

    def mark(self, i: int, s: float) -> np.ndarray:
        size = round(self.sizes[i] * 6) / 6
        if size not in self.cache:
            self.cache[size] = self._line(max(0.05, size) * float(self.s["long"]))
        return self.cache[size]

    def _line(self, long: float) -> np.ndarray:
        c, sn = self.dir
        thick = float(self.s["size"])
        rx = math.ceil((abs(c) * long + abs(sn) * thick) / 2 * self.plane.px_x) + 1
        ry = math.ceil((abs(sn) * long + abs(c) * thick) / 2 * self.plane.px_y) + 1
        yy, xx = np.mgrid[-ry:ry + 1, -rx:rx + 1].astype(np.float32)
        dx, dy = xx / self.plane.px_x, yy / self.plane.px_y
        q = (dx * c + dy * sn) / long + 0.5              # 0 - хвост, 1 - голова
        r = np.abs(-dx * sn + dy * c) / (thick / 2)
        # Штрих тоньше точки маски бледнеет, а не рвётся
        soft = max(0.6, 1.2 / max(1e-3, thick / 2 * self.plane.px_y))
        side = np.clip((1 - r) / soft + 0.5 * (soft > 0.6), 0, 1)
        tail = float(self.s["tail"])
        along = np.clip(q, 0, 1) ** (1 + tail) * tail + (1 - tail)
        return (side * along * ((q >= 0) & (q <= 1))).astype(np.float32)
