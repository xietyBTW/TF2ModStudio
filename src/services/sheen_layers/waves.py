"""Рисунки по полю координат: кольца, лучи, сетка и плазма"""

from __future__ import annotations

import math

import numpy as np

from src.services.sheen_layers.base import Layer, register
from src.services.sheen_layers.fields import times
from src.services.sheen_layers.plane import band, bands

_CENTRE = [
    ("at_x", "range", 0.5, -0.2, 1.2, 0.01, ("Центр по длине", "Center along")),
    ("at_y", "range", 0.5, -0.2, 1.2, 0.01, ("Центр по высоте", "Center up and down")),
]


@register
class Rings(Layer):
    kind = "rings"
    label = ("Кольца", "Rings")
    fields = [
        *_CENTRE,
        ("way", "choice", "outward", ("outward", "inward"), None, None, ("Движение", "Movement")),
        ("count", "range", 3, 1, 12, 1, ("Сколько колец", "Rings")),
        ("spacing", "range", 0.4, 0.05, 2, 0.05, ("Расстояние между", "Spacing")),
        ("trail", "range", 0.3, 0, 1, 0.05, ("Затухание следующих", "Trailing fade")),
        ("width", "range", 0.18, 0.02, 1.5, 0.01, ("Толщина", "Thickness")),
        ("soft", "range", 0.7, 0.05, 1, 0.05, ("Мягкость края", "Edge softness")),
    ]
    main = ("at_x", "at_y", "way", "count", "width")
    ideas = [
        (("Одно толстое", "One thick ring"), {"count": 1, "width": 0.5, "soft": 0.9}),
        (("Тонкие и частые", "Thin and close"), {"count": 9, "spacing": 0.2, "trail": 0, "width": 0.07}),
        (("Тоньше", "Thinner"), {"width": times(0.45)}),
        (("Мягкие волны", "Soft waves"), {"width": times(2), "soft": 1}),
        (("Чёткий край", "Sharp edge"), {"soft": 0.1}),
    ]
    labels = {"outward": ("От центра", "From center"), "inward": ("К центру", "To center")}

    def prepare(self) -> None:
        self.r, _a = self.plane.polar(self.s["at_x"], self.s["at_y"])
        tail = self.s["spacing"] * (self.s["count"] - 1)
        self.far = float(self.r.max()) + self.s["width"] + tail

    def draw(self, s: float) -> np.ndarray:
        sp = self.s
        s = 1 - s if sp["way"] == "inward" else s
        return bands(self.r, s * self.far, int(sp["count"]), sp["spacing"], sp["width"], sp["soft"],
                     1 - sp["trail"])


@register
class Rays(Layer):
    kind = "rays"
    label = ("Лучи и вихрь", "Rays and vortex")
    fields = [
        *_CENTRE,
        ("arms", "range", 6, 1, 24, 1, ("Лучей", "Rays")),
        ("width", "range", 0.5, 0.05, 1, 0.05, ("Ширина луча", "Ray width")),
        ("twist", "range", 0, -3, 3, 0.1, ("Закрутка", "Twist")),
        ("speed", "range", 0.5, -4, 4, 0.1, ("Оборотов за проход", "Turns per pass")),
        ("soft", "range", 0.6, 0.05, 1, 0.05, ("Мягкость края", "Edge softness")),
        ("hole", "range", 0.05, 0, 1, 0.05, ("Пустой центр", "Empty center")),
    ]
    main = ("at_x", "at_y", "arms", "width", "twist", "speed")
    ideas = [
        (("Вихрь", "Vortex"), {"arms": 4, "twist": 1.4}),
        (("Прямые лучи", "Straight rays"), {"arms": 14, "twist": 0, "width": 0.45}),
        (("Три лопасти", "Three blades"), {"arms": 3, "width": 0.6}),
        (("Тонкие лучи", "Thin rays"), {"arms": 24, "width": 0.2}),
        (("Пустая середина", "Hollow middle"), {"hole": 0.6}),
        (("Чёткий край", "Sharp edge"), {"soft": 0.1}),
    ]

    def prepare(self) -> None:
        r, a = self.plane.polar(self.s["at_x"], self.s["at_y"])
        self.turn = a / np.float32(2 * np.pi) + np.float32(self.s["twist"]) * r
        self.fade = np.clip(r / max(self.s["hole"], 0.01), 0, 1).astype(np.float32)

    def draw(self, s: float) -> np.ndarray:
        q = ((self.turn - np.float32(self.s["speed"] * s)) * self.s["arms"]) % 1
        return band(q, 0.5, self.s["width"], self.s["soft"]) * self.fade


#: Рисунок сетки -> подпись
_GRIDS = {"hex": ("Соты", "Honeycomb"), "square": ("Клетки", "Squares"), "scales": ("Чешуя", "Scales"),
          "bricks": ("Кирпичи", "Bricks"), "dots": ("Точки", "Dots"), "lines": ("Линии", "Lines"),
          "zigzag": ("Зигзаг", "Zigzag")}


@register
class Grid(Layer):
    """Сетка из ячеек: видны линии, ячейки или и то и другое"""

    kind = "grid"
    label = ("Сетка", "Grid")
    fields = [
        ("form", "choice", "hex", tuple(_GRIDS), None, None, ("Рисунок", "Pattern")),
        ("size", "range", 0.25, 0.05, 1, 0.01, ("Размер ячейки", "Cell size")),
        ("line", "range", 0.15, 0.02, 0.6, 0.01, ("Толщина линий", "Line width")),
        ("inside", "range", 0.35, 0, 1, 0.05, ("Свет внутри ячеек", "Light inside cells")),
        ("show", "choice", "sweep", ("sweep", "twinkle", "still"), None, None,
         ("Как появляется", "How it shows")),
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("width", "range", 0.8, 0.05, 3, 0.05, ("Ширина проявления", "Reveal width")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("form", "size", "line", "inside", "show", "angle")
    ideas = [
        (("Крупнее", "Bigger"), {"size": times(2)}),
        (("Мельче", "Smaller"), {"size": times(0.5)}),
        (("Залитые ячейки", "Filled cells"), {"inside": 0.85}),
        (("Только линии", "Lines only"), {"inside": 0, "line": 0.12}),
        (("По всему оружию", "All over the weapon"), {"show": "still"}),
        (("Ячейки мигают", "Blinking cells"), {"show": "twinkle", "inside": 0.7}),
    ]
    labels = {**_GRIDS, "sweep": ("Полосой", "With a stripe"), "twinkle": ("Мигают", "Twinkle")}

    def prepare(self) -> None:
        size = float(self.s["size"])
        cx, cy, edge = _cells(self.s["form"], self.x / size, self.y / size)
        # Номер ячейки -> случайное число: свой ритм мигания у каждой
        key = (cx.astype(np.int64) * 73856093) ^ (cy.astype(np.int64) * 19349663) ^ (int(self.s["seed"]) * 83492791)
        self.luck = ((key % 9973) / 9973).astype(np.float32)
        thin = max(float(self.s["line"]), 1.6 / (size * self.plane.px_y))
        line = np.clip((thin - edge) / (thin * 0.5), 0, 1)
        self.line, self.inner = line.astype(np.float32), (1 - line).astype(np.float32) * np.float32(self.s["inside"])

    def draw(self, s: float) -> np.ndarray:
        show = self.s["show"]
        if show == "twinkle":
            beat = np.sin(np.float32(np.pi) * ((self.luck + np.float32(s * 2)) % 1)) ** 6
            return self.line * np.float32(0.25) + (self.inner + self.line * np.float32(0.75)) * beat
        out = self.line + self.inner
        if show == "sweep":
            q, front = self.moving(s)
            # Каждая ячейка загорается чуть раньше или позже соседней
            out = out * band(q + (self.luck - np.float32(0.5)) * np.float32(self.s["size"]), front,
                             self.s["width"], 1.0)
        return out


def _cells(form: str, u: np.ndarray, v: np.ndarray) -> tuple:
    """(столбец, строка, расстояние до границы ячейки) в размерах ячейки"""
    if form == "hex":
        # Две прямоугольные решётки, точка принадлежит ближайшему центру
        h = np.float32(math.sqrt(3))
        ax, ay = np.round(u), np.round(v / h)
        bx, by = np.round(u - 0.5), np.round(v / h - 0.5)
        dax, day = u - ax, v - ay * h
        dbx, dby = u - bx - np.float32(0.5), v - (by + np.float32(0.5)) * h
        near = dax ** 2 + day ** 2 < dbx ** 2 + dby ** 2
        dx, dy = np.abs(np.where(near, dax, dbx)), np.abs(np.where(near, day, dby))
        edge = 0.5 - np.maximum(dx, dx * 0.5 + dy * (h / 2))
        return np.where(near, ax * 2, bx * 2 + 1), np.where(near, ay * 2, by * 2 + 1), edge
    if form == "scales":
        row = np.floor(v * 2)
        shifted = u + np.where(row % 2 == 0, np.float32(0), np.float32(0.5))
        col = np.floor(shifted)
        dx, dy = shifted - col - np.float32(0.5), v * 2 - row
        return col, row, np.abs(np.hypot(dx, dy * np.float32(0.55)) - np.float32(0.5)) * np.float32(1.6)
    if form == "bricks":
        row = np.floor(v * 2)
        shifted = u + np.where(row % 2 == 0, np.float32(0), np.float32(0.5))
        col = np.floor(shifted)
        fx, fy = shifted - col, v * 2 - row
        return col, row, np.minimum(np.minimum(fx, 1 - fx), np.minimum(fy, 1 - fy) / 2)
    if form == "lines":
        col = np.floor(u)
        fx = u - col
        return col, np.zeros_like(col), np.minimum(fx, 1 - fx)
    if form == "zigzag":
        at = u + np.abs((v % 1) * 2 - 1) * np.float32(0.5)
        col = np.floor(at)
        fx = at - col
        return col, np.zeros_like(col), np.minimum(fx, 1 - fx)
    col, row = np.floor(u), np.floor(v)
    fx, fy = u - col, v - row
    if form == "dots":
        return col, row, np.abs(np.hypot(fx - np.float32(0.5), fy - np.float32(0.5)))
    return col, row, np.minimum(np.minimum(fx, 1 - fx), np.minimum(fy, 1 - fy))


@register
class Plasma(Layer):
    kind = "plasma"
    label = ("Плазма", "Plasma")
    section = "nature"
    fields = [
        ("scale", "range", 1, 0.2, 4, 0.1, ("Размер", "Size")),
        ("speed", "range", 1, 0, 4, 0.1, ("Скорость", "Speed")),
        ("rolls", "range", 1.5, 0.5, 6, 0.5, ("Переливов", "Folds")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("scale", "speed", "rolls")
    ideas = [
        (("Крупные разводы", "Large swirls"), {"scale": times(2)}),
        (("Мелкие разводы", "Small swirls"), {"scale": times(0.5)}),
        (("Много колец", "Many rings"), {"rolls": times(2.4)}),
        (("Чёткие пятна", "Crisp blobs"), {"crisp": 0.7}),
    ]

    def prepare(self) -> None:
        rng = np.random.default_rng(int(self.s["seed"]))
        k = np.float32(4.2 / float(self.s["scale"]))
        x, y = self.x * k, self.y * k
        self.shift = rng.random(4) * 2 * np.pi
        cx, cy = rng.random() * self.aspect * k, rng.random() * k
        self.parts = [x, y * np.float32(1.4), (x + y) * np.float32(0.7),
                      np.hypot(x - np.float32(cx), y - np.float32(cy)) * np.float32(1.2)]

    def draw(self, s: float) -> np.ndarray:
        t = 2 * np.pi * float(self.s["speed"]) * s
        total = sum(np.sin(part + np.float32(a + t * way))
                    for part, a, way in zip(self.parts, self.shift, (1, -1.3, 0.7, -1.1)))
        return np.float32(0.5) + np.float32(0.5) * np.sin(total * np.float32(self.s["rolls"] * 0.8))
