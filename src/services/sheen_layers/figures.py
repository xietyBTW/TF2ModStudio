"""Фигуры для слоя «Фигуры»: каждая рисуется белым на квадрате 256×256"""

from __future__ import annotations

import functools
import math

_N = 256


def _polar(points: int, inner: float, turn: float = -90.0) -> list:
    out = []
    for i in range(points * 2):
        r = 0.48 if i % 2 == 0 else 0.48 * inner
        a = math.radians(turn + i * 180 / points)
        out.append((0.5 + r * math.cos(a), 0.52 + r * math.sin(a)))
    return out


def _heart() -> list:
    out = []
    for i in range(60):
        a = i / 60 * 2 * math.pi
        x = 16 * math.sin(a) ** 3
        y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
        out.append((0.5 + x / 36, 0.46 - y / 36))
    return out


#: Фигуры многоугольником, доли квадрата
_POLYGONS = {
    "star": _polar(5, 0.42), "spark": _polar(4, 0.22), "heart": _heart(),
    "diamond": [(0.5, 0.02), (0.84, 0.5), (0.5, 0.98), (0.16, 0.5)],
    "triangle": [(0.5, 0.06), (0.95, 0.88), (0.05, 0.88)],
    "square": [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)],
    "cross": [(.36, .06), (.64, .06), (.64, .36), (.94, .36), (.94, .64), (.64, .64), (.64, .94),
              (.36, .94), (.36, .64), (.06, .64), (.06, .36), (.36, .36)],
    "bolt": [(.58, .02), (.18, .56), (.46, .56), (.36, .98), (.82, .40), (.53, .40), (.72, .02)],
    "crown": [(.06, .84), (.06, .28), (.30, .52), (.5, .16), (.70, .52), (.94, .28), (.94, .84)],
    "arrow": [(.04, .36), (.54, .36), (.54, .10), (.97, .5), (.54, .90), (.54, .64), (.04, .64)],
}
FORMS = {
    "star": ("Звёзды", "Stars"), "heart": ("Сердца", "Hearts"), "snow": ("Снежинки", "Snowflakes"),
    "circle": ("Круги", "Circles"), "bubble": ("Пузыри", "Bubbles"), "diamond": ("Ромбы", "Diamonds"),
    "triangle": ("Треугольники", "Triangles"), "square": ("Квадраты", "Squares"),
    "spark": ("Блёстки", "Glints"), "cross": ("Кресты", "Crosses"), "bolt": ("Молнии", "Bolts"),
    "crown": ("Короны", "Crowns"), "arrow": ("Стрелки", "Arrows"), "moon": ("Месяцы", "Moons"),
    "note": ("Ноты", "Notes"), "skull": ("Черепа", "Skulls"),
}


@functools.lru_cache(maxsize=None)
def figure(form: str):
    """Картинка «L» 256×256"""
    from PIL import Image, ImageDraw

    img = Image.new("L", (_N, _N), 0)
    d = ImageDraw.Draw(img)

    def oval(x0: float, y0: float, x1: float, y1: float, fill: int = 255) -> None:
        d.ellipse([x0 * _N, y0 * _N, x1 * _N, y1 * _N], fill=fill)

    def box(x0: float, y0: float, x1: float, y1: float, fill: int = 255) -> None:
        d.rectangle([x0 * _N, y0 * _N, x1 * _N, y1 * _N], fill=fill)

    if form in _POLYGONS:
        d.polygon([(x * _N, y * _N) for x, y in _POLYGONS[form]], fill=255)
    elif form == "bubble":
        oval(.04, .04, .96, .96)
        oval(.13, .13, .87, .87, 40)
        oval(.26, .22, .44, .40)
    elif form == "moon":
        oval(.08, .06, .92, .94)
        oval(.34, .0, 1.1, .82, 0)
    elif form == "note":
        oval(.10, .66, .48, .94)
        box(.40, .10, .48, .80)
        d.polygon([(.40 * _N, .06 * _N), (.86 * _N, .22 * _N), (.86 * _N, .42 * _N), (.40 * _N, .26 * _N)], fill=255)
    elif form == "skull":
        oval(.10, .04, .90, .74)
        box(.30, .60, .70, .94)
        oval(.22, .32, .44, .56, 0)
        oval(.56, .32, .78, .56, 0)
        d.polygon([(.5 * _N, .54 * _N), (.56 * _N, .66 * _N), (.44 * _N, .66 * _N)], fill=0)
        for x in (.42, .5, .58):
            box(x - .012, .80, x + .012, .94, 0)
    elif form == "snow":
        c = _N / 2
        for i in range(6):
            a = math.radians(i * 60)
            tip = c + .47 * _N * math.cos(a), c + .47 * _N * math.sin(a)
            d.line([(c, c), tip], fill=255, width=14)
            for k in (.22, .34):
                at = c + k * _N * math.cos(a), c + k * _N * math.sin(a)
                for side in (-55, 55):
                    b = a + math.radians(side)
                    d.line([at, (at[0] + .14 * _N * math.cos(b), at[1] + .14 * _N * math.sin(b))], fill=255, width=11)
    else:
        oval(.04, .04, .96, .96)
    return img


def stamp(form: str, wide: float, tall: float, turn: float = 0.0):
    """Фигура нужного размера в точках маски, с поворотом: массив 0…1"""
    import numpy as np
    from PIL import Image

    img = figure(form)
    if turn:
        img = img.rotate(-turn, Image.BICUBIC)
    size = max(1, round(wide)), max(1, round(tall))
    return np.asarray(img.resize(size, Image.LANCZOS), np.float32) / 255
