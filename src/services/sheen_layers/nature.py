"""Стихии: пламя, вода, молнии и растворение"""

from __future__ import annotations

import math

import numpy as np

from src.services.sheen_layers.base import Layer, register
from src.services.sheen_layers.fields import times
from src.services.sheen_layers.plane import Drift, halo


@register
class Fire(Layer):
    kind = "fire"
    label = ("Пламя", "Fire")
    section = "nature"
    fields = [
        ("angle", "angle", 270, 0, 359, 1, ("Куда горит", "Burns toward")),
        ("height", "range", 0.6, 0.1, 1.5, 0.05, ("Высота языков", "Flame height")),
        ("size", "range", 0.3, 0.08, 1, 0.01, ("Размер языков", "Flame size")),
        ("speed", "range", 2, 0, 6, 0.1, ("Скорость", "Speed")),
        ("soft", "range", 0.5, 0.05, 1, 0.05, ("Мягкость края", "Edge softness")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("angle", "height", "size", "speed")
    ideas = [
        (("Выше", "Taller"), {"height": times(1.7)}),
        (("Низкие языки", "Low tongues"), {"height": times(0.5)}),
        (("Крупные языки", "Large tongues"), {"size": times(2)}),
        (("Мелкие язычки", "Small tongues"), {"size": times(0.5)}),
        (("Чёткий край", "Sharp edge"), {"soft": 0.1}),
    ]
    defaults = {"fill": "heat", "stops": [[0.0, "#7a1500"], [0.45, "#ff5a1f"], [0.8, "#ffc93c"], [1.0, "#ffffff"]]}

    def prepare(self) -> None:
        q, r, span = self.motion
        size, seed = float(self.s["size"]), int(self.s["seed"])
        cross = self.aspect * abs(math.sin(math.radians(self.s["angle"]))) + abs(
            math.cos(math.radians(self.s["angle"])))
        # Языки вытянуты вдоль огня, мелкий шум рвёт их края
        self.big = Drift(q * np.float32(0.55), r * np.float32(cross), size, seed)
        self.small = Drift(q, r * np.float32(cross), size * 0.4, seed + 11)
        self.low = q / np.float32(span)

    def draw(self, s: float) -> np.ndarray:
        run = float(self.s["speed"]) * s
        heat = self.big.at(-run * 0.55, 0) * np.float32(0.7) + self.small.at(-run * 1.4, run * 0.1) * np.float32(0.3)
        high = float(self.s["height"])
        return np.clip((np.float32(high) * (np.float32(1.9) * heat + np.float32(0.05)) - self.low)
                       / np.float32(high * (0.35 + 1.1 * float(self.s["soft"]))), 0, 1)


@register
class Water(Layer):
    """Блики на дне: светлые жилки там, где встречаются две волны"""

    kind = "water"
    label = ("Вода", "Water")
    section = "nature"
    fields = [
        ("angle", "angle", 0, 0, 359, 1, ("Куда течёт", "Flow")),
        ("size", "range", 0.35, 0.08, 1.5, 0.01, ("Размер волн", "Wave size")),
        ("speed", "range", 0.6, 0, 4, 0.1, ("Скорость", "Speed")),
        ("sharp", "range", 0.5, 0, 1, 0.05, ("Резкость", "Sharpness")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("angle", "size", "speed", "sharp")
    ideas = [
        (("Крупные волны", "Large waves"), {"size": times(2.2)}),
        (("Мелкая сетка", "Fine net"), {"size": times(0.45)}),
        (("Резкие блики", "Sharp glints"), {"sharp": 1}),
        (("Мягкая вода", "Soft water"), {"sharp": 0.05}),
    ]

    def prepare(self) -> None:
        a = math.radians(float(self.s["angle"]))
        self.way = math.cos(a), math.sin(a)
        size, seed = float(self.s["size"]), int(self.s["seed"])
        self.one = Drift(self.x, self.y, size, seed)
        self.two = Drift(self.x, self.y, size * 1.3, seed + 5)

    def draw(self, s: float) -> np.ndarray:
        d = float(self.s["speed"]) * s
        c, sn = self.way
        gap = self.one.at(-d * c, -d * sn) - self.two.at(d * sn * 0.6 + d * 0.3, -d * c * 0.6)
        return np.clip(1 - np.abs(gap) * np.float32(3 + 9 * float(self.s["sharp"])), 0, 1) ** 2


@register
class Dissolve(Layer):
    """Оружие покрывается пятнами: горит граница или вся съеденная часть"""

    kind = "dissolve"
    label = ("Растворение", "Dissolve")
    section = "nature"
    fields = [
        ("part", "choice", "edge", ("edge", "body"), None, None, ("Что светится", "What glows")),
        ("size", "range", 0.4, 0.08, 1.5, 0.01, ("Размер пятен", "Patch size")),
        ("width", "range", 0.12, 0.02, 0.6, 0.01, ("Ширина края", "Edge width")),
        ("lean", "range", 0.4, 0, 1, 0.05, ("Идти по направлению", "Follow direction")),
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("part", "size", "width", "lean", "angle")
    ideas = [
        (("Пятна целиком", "Whole patches"), {"part": "body"}),
        (("Тонкая кромка", "Thin edge"), {"width": times(0.45)}),
        (("Толстая кромка", "Thick edge"), {"width": times(2.5)}),
        (("Крупные пятна", "Large patches"), {"size": times(2)}),
        (("Мелкие пятна", "Small patches"), {"size": times(0.45)}),
    ]
    labels = {"edge": ("Граница", "Edge"), "body": ("Вся часть", "Whole patch")}

    def prepare(self) -> None:
        lean = np.float32(self.s["lean"])
        rough = Drift(self.x, self.y, float(self.s["size"]), int(self.s["seed"])).at(0, 0)
        self.map = rough * (1 - lean) + self.motion[0] / np.float32(self.motion[2]) * lean
        lo, hi = float(self.map.min()), float(self.map.max())
        self.map = (self.map - lo) / max(hi - lo, 1e-6)

    def draw(self, s: float) -> np.ndarray:
        width = float(self.s["width"])
        at = np.float32(-width + (1 + 2 * width) * s)
        if self.s["part"] == "body":
            return np.clip((at - self.map) / np.float32(width) + 0.5, 0, 1)
        return np.clip(1 - np.abs(self.map - at) / np.float32(width), 0, 1)


@register
class Lightning(Layer):
    kind = "lightning"
    label = ("Молнии", "Lightning")
    section = "nature"
    fields = [
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("count", "range", 2, 1, 6, 1, ("Сколько молний", "Bolts")),
        ("rate", "range", 6, 1, 20, 1, ("Ударов за проход", "Strikes per pass")),
        ("jag", "range", 0.35, 0.05, 1, 0.05, ("Изломанность", "Jaggedness")),
        ("thick", "range", 0.04, 0.01, 0.2, 0.01, ("Толщина", "Thickness")),
        ("branches", "range", 3, 0, 8, 1, ("Ветвей", "Branches")),
        ("aura", "range", 0.5, 0, 1, 0.05, ("Сияние вокруг", "Aura")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("angle", "count", "rate", "jag", "thick")
    ideas = [
        (("Один толстый разряд", "One thick bolt"), {"count": 1, "thick": 0.12, "aura": 0.9}),
        (("Сеть разрядов", "Web of bolts"), {"count": 5, "branches": 7, "thick": 0.025}),
        (("Без ветвей", "No branches"), {"branches": 0}),
        (("Ломаные", "Jagged"), {"jag": 0.9}),
        (("Плавные", "Smooth"), {"jag": 0.1}),
    ]

    def prepare(self) -> None:
        self.shown = -1
        self.picture = self.blank()

    def draw(self, s: float) -> np.ndarray:
        at = s * int(self.s["rate"])
        k = min(int(at), int(self.s["rate"]) - 1)
        if k != self.shown:
            self.shown, self.picture = k, self._strike(k)
        # Удар вспыхивает сразу и гаснет, на середине ещё раз вздрагивает
        f = at - k
        glow = max(math.exp(-2.5 * f), 0.85 * math.exp(-40 * (f - 0.5) ** 2))
        return self.picture * np.float32(glow)

    def _strike(self, k: int) -> np.ndarray:
        from PIL import Image, ImageDraw

        rng = np.random.default_rng(int(self.s["seed"]) * 101 + k)
        # Линии рисуются вдвое крупнее: у тонких края без ступенек
        w, h = self.w * 2, self.h * 2
        img = Image.new("L", (w, h), 0)
        pen = ImageDraw.Draw(img)
        a = math.radians(float(self.s["angle"]))
        c, sn, span = math.cos(a), math.sin(a), self.motion[2]
        cross = self.aspect * abs(sn) + abs(c)

        def pixel(q: float, r: float) -> tuple:
            x = self.aspect / 2 + (q - 0.5) * span * c - r * sn
            y = 0.5 + (q - 0.5) * span * sn + r * c
            return x / self.aspect * w, y * h

        def bolt(q0: float, q1: float, r0: float, r1: float, thick: float, jag: float) -> list:
            n = max(4, int(abs(q1 - q0) * span * 7))
            q = np.linspace(q0, q1, n + 1)
            r = np.linspace(r0, r1, n + 1)
            r[1:-1] += np.convolve(rng.normal(0, jag * 0.35, n + 1), [0.5, 1, 0.5], "same")[1:-1]
            pen.line([pixel(*p) for p in zip(q, r)], fill=255, width=max(1, round(thick * h)), joint="curve")
            return list(zip(q, r))

        thick, jag = float(self.s["thick"]), float(self.s["jag"])
        for _ in range(int(self.s["count"])):
            path = bolt(-0.02, 1.02, *(rng.uniform(-0.3, 0.3, 2) * cross), thick, jag)
            for _b in range(int(self.s["branches"])):
                q, r = path[int(rng.integers(1, len(path) - 1))]
                bolt(q, min(1.05, q + rng.uniform(0.05, 0.25)), r, r + rng.uniform(-0.6, 0.6) * cross,
                     thick * 0.5, jag * 0.6)
        lum = np.asarray(img.resize((self.w, self.h), Image.BOX), np.float32) / 255
        return np.clip(lum + np.float32(1.5 * float(self.s["aura"])) * halo(lum), 0, 1)
