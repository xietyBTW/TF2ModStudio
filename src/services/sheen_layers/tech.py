"""Техника: график, эквалайзер, цифровой дождь, помехи и игра «Жизнь»"""

from __future__ import annotations

import math

import numpy as np

from src.services.sheen_layers.base import Layer, register
from src.services.sheen_layers.fields import times


@register
class Wave(Layer):
    """Линия осциллографа: проявляется за бегущей точкой или бежит вся"""

    kind = "wave"
    label = ("График", "Waveform")
    section = "tech"
    fields = [
        ("form", "choice", "heart", ("heart", "sine", "saw", "pulse", "voice"), None, None, ("Линия", "Line")),
        ("cycles", "range", 3, 1, 12, 1, ("Повторов по длине", "Cycles")),
        ("amp", "range", 0.7, 0.05, 1, 0.05, ("Размах", "Amplitude")),
        ("thick", "range", 0.06, 0.01, 0.3, 0.01, ("Толщина", "Thickness")),
        ("way", "choice", "draw", ("draw", "run"), None, None, ("Движение", "Movement")),
        ("tail", "range", 0.6, 0.05, 1, 0.05, ("Хвост", "Tail")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("form", "cycles", "amp", "thick", "way", "tail")
    ideas = [
        (("Толще", "Thicker"), {"thick": times(2.5)}),
        (("Чаще", "More cycles"), {"cycles": times(2.4)}),
        (("Реже", "Fewer cycles"), {"cycles": times(0.4)}),
        (("Ниже размах", "Lower amplitude"), {"amp": times(0.4)}),
        (("Длинный хвост", "Long tail"), {"tail": 1}),
    ]
    labels = {"heart": ("Пульс", "Heartbeat"), "sine": ("Волна", "Sine"), "saw": ("Пила", "Saw"),
              "pulse": ("Ступени", "Square"), "voice": ("Голос", "Voice"),
              "draw": ("Рисуется", "Draws itself"), "run": ("Бежит", "Runs")}

    def prepare(self) -> None:
        from PIL import Image, ImageDraw

        n = self.w * 2
        u = np.linspace(0, 1, n)
        y = 0.5 - 0.5 * float(self.s["amp"]) * self._shape(u)
        img = Image.new("L", (n, self.h * 2), 0)
        ImageDraw.Draw(img).line([(x, float(v) * self.h * 2) for x, v in enumerate(y)], fill=255,
                                 width=max(2, round(float(self.s["thick"]) * self.h * 2)), joint="curve")
        self.line = np.asarray(img.resize((self.w, self.h), Image.BOX), np.float32) / 255
        self.u = self.x[0] / np.float32(self.aspect)

    def _shape(self, u: np.ndarray) -> np.ndarray:
        """Высота линии -1…1 по длине оружия"""
        form, f = self.s["form"], u * int(self.s["cycles"])
        t = f % 1
        if form == "sine":
            return np.sin(2 * np.pi * f)
        if form == "saw":
            return 2 * t - 1
        if form == "pulse":
            return np.where(t < 0.5, 1.0, -1.0) * 0.9
        if form == "voice":
            rng = np.random.default_rng(int(self.s["seed"]))
            out = sum(np.sin(2 * np.pi * u * int(self.s["cycles"]) * k + rng.random() * 7) * rng.random()
                      for k in (3, 5, 8, 13))
            return out / np.abs(out).max() * np.abs(np.sin(np.pi * f))
        # Зубцы кардиограммы: место, ширина и высота каждого
        return sum(high * np.exp(-((t - at) / wide) ** 2) for at, wide, high in (
            (0.25, 0.035, 0.15), (0.38, 0.012, -0.2), (0.42, 0.016, 1.0), (0.46, 0.014, -0.45), (0.65, 0.05, 0.25)))

    def draw(self, s: float) -> np.ndarray:
        if self.s["way"] == "run":
            return np.roll(self.line, round(s * self.w), axis=1)
        tail = float(self.s["tail"])
        back = s * (1 + tail) - self.u                     # сколько прошло после точки
        return self.line * np.where((back >= 0) & (back < tail), 1 - back / tail, 0).astype(np.float32) ** 0.7


@register
class Equalizer(Layer):
    kind = "equalizer"
    label = ("Эквалайзер", "Equalizer")
    section = "tech"
    fields = [
        ("bars", "range", 20, 3, 64, 1, ("Столбцов", "Bars")),
        ("gap", "range", 0.25, 0, 0.8, 0.05, ("Просвет", "Gap")),
        ("segments", "range", 8, 0, 24, 1, ("Делений (0 - сплошной)", "Segments (0 - solid)")),
        ("speed", "range", 2, 0.2, 8, 0.1, ("Скорость", "Speed")),
        ("base", "choice", "bottom", ("bottom", "middle"), None, None, ("Растут", "Grow from")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("bars", "gap", "segments", "speed", "base")
    ideas = [
        (("От середины", "From the middle"), {"base": "middle"}),
        (("Сплошные столбцы", "Solid bars"), {"segments": 0}),
        (("Тонкие столбцы", "Thin bars"), {"bars": times(2.2)}),
        (("Широкие столбцы", "Wide bars"), {"bars": times(0.4)}),
        (("Мелкие деления", "Fine segments"), {"segments": 18}),
    ]
    labels = {"bottom": ("Снизу", "Bottom"), "middle": ("От середины", "Middle")}

    def prepare(self) -> None:
        n = int(self.s["bars"])
        rng = np.random.default_rng(int(self.s["seed"]))
        self.freq = rng.uniform(0.6, 2.4, (3, n))
        self.phase0 = rng.random((3, n)) * 2 * np.pi
        at = self.x[0] / np.float32(self.aspect) * n
        self.col = np.minimum(at.astype(np.intp), n - 1)
        gap = float(self.s["gap"])
        self.solid = (np.abs(at % 1 - 0.5) < (1 - gap) / 2).astype(np.float32)
        level = 1 - self.y if self.s["base"] == "bottom" else np.abs(self.y - np.float32(0.5)) * 2
        steps = int(self.s["segments"])
        self.cells = np.float32(1)
        if steps:
            self.cells = (level * steps % 1 > 0.25).astype(np.float32)
            level = np.floor(level * steps) / steps
        self.level = level

    def draw(self, s: float) -> np.ndarray:
        t = 2 * np.pi * float(self.s["speed"]) * s
        wave = np.sin(self.freq * t + self.phase0).mean(axis=0) * 0.8 + 0.5
        high = np.clip(wave, 0.04, 1).astype(np.float32)[self.col]
        return np.clip((high - self.level) * self.h / 2, 0, 1) * self.solid * self.cells


@register
class Matrix(Layer):
    kind = "matrix"
    label = ("Цифровой дождь", "Digital rain")
    section = "tech"
    fields = [
        ("size", "range", 0.12, 0.05, 0.5, 0.01, ("Размер знаков", "Glyph size")),
        ("way", "choice", "down", ("down", "along"), None, None, ("Куда падает", "Falls")),
        ("speed", "range", 2, 0.2, 8, 0.1, ("Скорость", "Speed")),
        ("tail", "range", 0.6, 0.1, 2, 0.05, ("Хвост", "Tail")),
        ("change", "range", 0.4, 0, 1, 0.05, ("Смена знаков", "Glyph change")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("size", "way", "speed", "tail")
    ideas = [
        (("Крупные знаки", "Large glyphs"), {"size": times(2)}),
        (("Мелкие знаки", "Small glyphs"), {"size": times(0.55)}),
        (("Длинные хвосты", "Long tails"), {"tail": times(2.5)}),
        (("Короткие хвосты", "Short tails"), {"tail": times(0.35)}),
    ]
    labels = {"down": ("Вниз", "Down"), "along": ("Вдоль оружия", "Along the weapon")}
    defaults = {"color": "#4dff80"}

    def prepare(self) -> None:
        size = max(float(self.s["size"]), 5 / self.h)
        along, across = (self.y, self.x) if self.s["way"] == "down" else (self.x, self.y)
        length = 1.0 if self.s["way"] == "down" else self.aspect
        row, col = along / np.float32(size), across / np.float32(size * 0.8)
        self.row, self.col = row.astype(np.intp), col.astype(np.intp)
        self.rows, cols = int(self.row.max()) + 1, int(self.col.max()) + 1
        # Знак - случайная сетка 4×5 точек: читается как письмо и не просит шрифта
        gx = np.minimum((col % 1 * 5).astype(np.intp), 4)
        gy = np.minimum((row % 1 * 6).astype(np.intp), 5)
        self.dot = gy * 5 + gx
        self.rng = np.random.default_rng(int(self.s["seed"]))
        glyphs = self.rng.random((40, 30)) < 0.55
        glyphs[:, 4::5] = glyphs[:, 25:] = False            # просвет между знаками
        self.glyphs = glyphs.astype(np.float32)
        self.text = self.rng.integers(0, 40, (self.rows, cols))
        self.head = self.rng.random(cols)
        self.pace = self.rng.uniform(0.6, 1.4, cols)
        self.tail = float(self.s["tail"]) * length / size
        self.age = np.arange(self.rows)[:, None]

    def draw(self, s: float) -> np.ndarray:
        room = self.rows + self.tail
        head = (self.head + float(self.s["speed"]) * self.pace * s) % 1 * room
        back = head - self.age
        light = np.where(back >= 0, np.clip(1 - back / self.tail, 0, 1), 0) ** 1.5
        light[(back >= 0) & (back < 1)] = 1
        swap = self.rng.random(self.text.shape) < float(self.s["change"]) * 0.15
        self.text[swap] = self.rng.integers(0, 40, int(swap.sum()))
        return (light.astype(np.float32)[self.row, self.col]
                * self.glyphs[self.text[self.row, self.col], self.dot])


@register
class Glitch(Layer):
    kind = "glitch"
    label = ("Помехи", "Glitch")
    section = "tech"
    fields = [
        ("count", "range", 10, 1, 60, 1, ("Сколько пятен", "Blocks")),
        ("size", "range", 0.4, 0.05, 2, 0.05, ("Длина пятна", "Block length")),
        ("tall", "range", 0.12, 0.02, 1, 0.01, ("Высота пятна", "Block height")),
        ("rate", "range", 20, 1, 60, 1, ("Смен за проход", "Changes per pass")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("count", "size", "tall", "rate")
    ideas = [
        (("Крупные блоки", "Large blocks"), {"size": times(1.6), "tall": times(3)}),
        (("Строчками", "In lines"), {"count": times(2), "size": times(3), "tall": 0.04}),
        (("Мелкая рябь", "Fine noise"), {"count": times(4), "size": times(0.3), "tall": 0.05}),
    ]

    def draw(self, s: float) -> np.ndarray:
        out = self.blank()
        tick = min(int(s * int(self.s["rate"])), int(self.s["rate"]) - 1)
        rng = np.random.default_rng(int(self.s["seed"]) * 1009 + tick)
        for _ in range(int(self.s["count"])):
            x, y, a, b, light = rng.random(5)
            wide = max(1, int((0.2 + a) * float(self.s["size"]) * self.plane.px_x))
            tall = max(1, int((0.2 + b) * float(self.s["tall"]) * self.h))
            x0, y0 = int(x * self.w) - wide // 2, int(y * self.h) - tall // 2
            cut = out[max(0, y0):max(0, y0 + tall), max(0, x0):max(0, x0 + wide)]
            np.maximum(cut, np.float32(0.35 + 0.65 * light), out=cut)
        return out


@register
class Life(Layer):
    """«Жизнь» Конвея на поле, замкнутом по краям"""

    kind = "life"
    label = ("Игра «Жизнь»", "Game of Life")
    section = "tech"
    ignores = ("contour",)
    fields = [
        ("size", "range", 0.08, 0.04, 0.3, 0.01, ("Размер клетки", "Cell size")),
        ("density", "range", 0.3, 0.05, 0.8, 0.05, ("Клеток в начале", "Cells at start")),
        ("rate", "range", 20, 1, 60, 1, ("Поколений за проход", "Generations per pass")),
        ("gap", "range", 0.2, 0, 0.6, 0.05, ("Просвет", "Gap")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("size", "density", "rate")
    ideas = [
        (("Крупные клетки", "Large cells"), {"size": times(2)}),
        (("Мелкие клетки", "Small cells"), {"size": times(0.55)}),
        (("Без просветов", "No gaps"), {"gap": 0}),
        (("Больше жизни", "More life"), {"density": times(1.8)}),
    ]

    def prepare(self) -> None:
        size = max(float(self.s["size"]), 3 / self.h)
        rows, cols = max(4, round(1 / size)), max(4, round(self.aspect / size))
        rng = np.random.default_rng(int(self.s["seed"]))
        self.past = [rng.random((rows, cols)) < float(self.s["density"])]
        v, u = self.y * rows, self.x / np.float32(self.aspect) * cols
        self.at = np.minimum(v.astype(np.intp), rows - 1) * cols + np.minimum(u.astype(np.intp), cols - 1)
        half = (1 - float(self.s["gap"])) / 2
        self.cell = ((np.abs(u % 1 - 0.5) < half) & (np.abs(v % 1 - 0.5) < half)).astype(np.float32)

    def draw(self, s: float) -> np.ndarray:
        # Поколения хранятся: «туда и обратно» просит их не по порядку
        want = int(s * int(self.s["rate"]))
        while len(self.past) <= want:
            now = self.past[-1]
            near = sum(np.roll(now, (dy, dx), (0, 1)).astype(np.int8)
                       for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx)
            self.past.append((near == 3) | (now & (near == 2)))
        return self.past[want].ravel()[self.at].astype(np.float32) * self.cell
