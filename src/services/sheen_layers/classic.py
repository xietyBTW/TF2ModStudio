"""Основа узора: маска игры, полоса, вспышка, искры, дымка и сплошная заливка"""

from __future__ import annotations

import math

import numpy as np

from src.services.sheen_layers.base import Layer, register
from src.services.sheen_layers.fields import times
from src.services.sheen_layers.plane import bands, fbm, paste

#: Ярче маска не бывает (стоковая - до 216)
PEAK = 230


@register
class Game(Layer):
    """Маска самой игры (sheen_game_mask): весь проход, без нашей плавности"""

    kind = "game"
    label = ("Как в игре", "As in game")
    defaults = {"end": 1.0, "fade": 0}

    def prepare(self) -> None:
        from src.services import sheen_game_mask
        self.film = sheen_game_mask.film()

    def draw(self, s: float) -> np.ndarray:
        """Кадр маски игры, между соседними - плавно. Делим на PEAK: на
        выходе на него умножат, и яркость останется игровой"""
        from PIL import Image

        if self.film is None:
            return self.blank()
        at = 1 + s * (len(self.film) - 2)           # кадр 0 игра не рисует
        k = min(int(at), len(self.film) - 2)
        f = np.float32(at - k)
        pic = self.film[k] * (1 - f) + self.film[k + 1] * f
        return np.asarray(Image.fromarray(pic).resize((self.w, self.h), Image.BILINEAR)) / PEAK


@register
class Stripe(Layer):
    kind = "stripe"
    label = ("Полоса", "Stripe")
    fields = [
        ("angle", "angle", 0, 0, 359, 1, ("Направление", "Direction")),
        ("count", "range", 1, 1, 12, 1, ("Сколько полос", "Stripes")),
        ("spacing", "range", 0.35, 0.05, 2, 0.05, ("Расстояние между", "Spacing")),
        ("trail", "range", 0.3, 0, 1, 0.05, ("Затухание следующих", "Trailing fade")),
        ("width", "range", 0.25, 0.02, 1.5, 0.01, ("Ширина", "Width")),
        ("soft", "range", 0.8, 0.05, 1, 0.05, ("Мягкость края", "Edge softness")),
        ("tilt", "range", 0, -60, 60, 1, ("Наклон, °", "Tilt, °")),
        ("wave", "range", 0.05, 0, 0.5, 0.01, ("Волнистость", "Waviness")),
        ("waves", "range", 1.5, 0.5, 8, 0.5, ("Частота волн", "Wave frequency")),
    ]
    main = ("angle", "width", "count", "spacing")
    ideas = [
        (("Тоньше", "Thinner"), {"width": times(0.4)}),
        (("Широкая и мягкая", "Wide and soft"), {"width": times(2.2), "soft": 1}),
        (("Три подряд", "Three in a row"), {"count": 3, "spacing": 0.4, "trail": 0.35}),
        (("Частые полоски", "Thin rows"), {"count": 10, "spacing": 0.3, "trail": 0, "width": 0.1}),
        (("Змейка", "Wavy"), {"wave": 0.28, "waves": 2}),
        (("Чёткий край", "Sharp edge"), {"soft": 0.1, "wave": 0}),
    ]

    def prepare(self) -> None:
        # Наклон за проход не меняется, волна - только фазой
        q, across, _span = self.motion
        self.tilted = q + np.float32(math.tan(math.radians(self.s["tilt"]))) * (across - 0.5)
        self.wave_at = np.float32(2 * np.pi * self.s["waves"]) * across

    def draw(self, s: float) -> np.ndarray:
        sp = self.s
        _q, front = self.moving(s)
        q = self.tilted
        if sp["wave"]:
            q = q + np.float32(sp["wave"]) * np.sin(self.wave_at + np.float32(s * 6))
        return bands(q, front, int(sp["count"]), float(sp["spacing"]), float(sp["width"]),
                     float(sp["soft"]), 1 - float(sp["trail"]))


@register
class Flash(Layer):
    kind = "flash"
    label = ("Вспышка", "Flash")
    ignores = ("contour",)
    fields = [
        ("pulses", "range", 1, 1, 8, 1, ("Сколько вспышек", "Flashes")),
        ("sharp", "range", 0.3, 0, 1, 0.05, ("Резкость", "Sharpness")),
        ("grain", "range", 0.25, 0, 1, 0.05, ("Рисунок", "Texture")),
    ]
    main = ("pulses", "sharp", "grain")
    ideas = [
        (("Тремя ударами", "Three beats"), {"pulses": 3, "sharp": 0.7}),
        (("Пятнами", "Patchy"), {"grain": 0.9}),
        (("Ровным светом", "Even light"), {"grain": 0}),
    ]

    def prepare(self) -> None:
        g = float(self.s["grain"])
        self.map = (1 - g + g * fbm(self.w, self.h, 3, 3 * self.aspect, 5)).astype(np.float32)

    def draw(self, s: float) -> np.ndarray:
        beat = np.sin(np.pi * int(self.s["pulses"]) * s) ** 2
        return self.map * np.float32(beat ** (1 + 6 * float(self.s["sharp"])))


@register
class Sparkle(Layer):
    kind = "sparkle"
    label = ("Искры", "Sparkles")
    fields = [
        ("count", "range", 60, 5, 400, 5, ("Сколько искр", "Sparkles")),
        ("size", "range", 0.05, 0.01, 0.12, 0.005, ("Размер", "Size")),
        ("life", "range", 0.2, 0.05, 1, 0.05, ("Сколько живёт искра", "Sparkle life")),
        ("star", "range", 0.5, 0, 1, 0.05, ("Лучи звезды", "Star rays")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("count", "size", "life")
    ideas = [
        (("Крупные звёзды", "Big stars"), {"count": times(0.5), "size": times(2), "star": 0.9}),
        (("Мелкая пыль", "Fine dust"), {"count": times(4), "size": times(0.5), "star": 0}),
        (("Гуще", "Denser"), {"count": times(2.5)}),
        (("Реже", "Sparser"), {"count": times(0.4)}),
        (("Горят дольше", "Longer glow"), {"life": times(3)}),
    ]

    def prepare(self) -> None:
        rng = np.random.default_rng(int(self.s["seed"]))
        n = int(self.s["count"])
        self.pos = np.column_stack([rng.random(n) * self.aspect, rng.random(n)])
        self.birth = rng.random(n) * max(0.0, 1 - float(self.s["life"]))
        self.stamp = self._stamp()

    def envelope(self, s: float, phase: float) -> float:
        # Искры гаснут сами - плавность слоя только приглушает край
        return min(1.0, self.fading(s) * 3) * float(self.s["power"])

    def _stamp(self) -> np.ndarray:
        """Одна искра в точках маски: точка и лучи креста - круглая на
        оружии при любой пропорции маски"""
        r = float(self.s["size"]) / 2                  # в высотах оружия
        star = float(self.s["star"])
        reach = r * (2.5 + 1.5 * star)                 # лучи до 4r
        px_y, px_x = self.plane.px_y, self.plane.px_x
        ry = max(1, int(math.ceil(reach * px_y)))
        rx = max(1, int(math.ceil(reach * px_x)))
        yy, xx = np.mgrid[-ry:ry + 1, -rx:rx + 1].astype(np.float64)
        dx = xx / px_x
        dy = yy / px_y
        dot = np.exp(-(dx * dx + dy * dy) / (r * r))
        if star > 0:
            ray = (np.exp(-(dy / (r * 0.15)) ** 2 - (dx / (r * 4)) ** 2)
                   + np.exp(-(dx / (r * 0.15)) ** 2 - (dy / (r * 4)) ** 2))
            dot = np.maximum(dot, star * ray)
        return dot.astype(np.float32)

    def draw(self, s: float) -> np.ndarray:
        out = self.blank()
        k = (s - self.birth) / float(self.s["life"])
        for i in np.nonzero((k > 0) & (k < 1))[0]:
            paste(out, self.stamp, int(self.pos[i, 0] / self.aspect * self.w), int(self.pos[i, 1] * self.h),
                  math.sin(math.pi * k[i]) ** 2)
        return out


@register
class Clouds(Layer):
    kind = "clouds"
    label = ("Дымка", "Mist")
    section = "nature"
    fields = [
        ("angle", "angle", 0, 0, 359, 1, ("Куда плывёт", "Drift")),
        ("scale", "range", 3, 1, 10, 0.5, ("Размер клубов", "Cloud size")),
        ("density", "range", 0.5, 0.05, 1, 0.05, ("Плотность", "Density")),
        ("speed", "range", 1, 0, 4, 0.1, ("Скорость", "Speed")),
        ("seed", "seed", 1, 0, 9999, 1, ("Расклад", "Layout")),
    ]
    main = ("angle", "scale", "density", "speed")
    ideas = [
        (("Крупные клубы", "Large puffs"), {"scale": times(2)}),
        (("Мелкие клубы", "Small puffs"), {"scale": times(0.45)}),
        (("Плотнее", "Thicker"), {"density": times(1.7)}),
        (("Редкие клочья", "Rare wisps"), {"density": times(0.5)}),
    ]

    def prepare(self) -> None:
        # Шум шире маски вдвое - есть куда плыть, бесшовный. Клетки
        # квадратные на оружии: по длине их в A раз больше
        from PIL import Image, ImageFilter
        cells = 12.0 / float(self.s["scale"])
        cloud = fbm(self.w * 2, self.h, cells, cells * self.aspect * 2, int(self.s["seed"]))
        # Сетка шума видна ступеньками - сглаживаем один раз
        img = Image.fromarray((cloud * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(self.h / 48))
        self.cloud = np.asarray(img, np.float32) / 255

    def draw(self, s: float) -> np.ndarray:
        a = math.radians(float(self.s["angle"]))
        dist = float(self.s["speed"]) * s               # путь в высотах оружия
        cloud = np.roll(self.cloud, (int(round(dist * math.sin(a) * self.h)),
                                     int(round(dist * math.cos(a) * self.w / self.aspect))), axis=(0, 1))
        return np.clip((cloud[:, :self.w] - (1 - float(self.s["density"]))) / 0.4, 0, 1)


@register
class Fill(Layer):
    """Ровный свет по всему оружию: основа под маски и градиенты"""

    kind = "fill"
    label = ("Заливка", "Solid fill")
    ignores = ("contour", "repeat", "ease", "wobble", "crisp", "pixel", "echo", "glow")

    def draw(self, s: float) -> np.ndarray:
        return np.ones((self.h, self.w), np.float32)
