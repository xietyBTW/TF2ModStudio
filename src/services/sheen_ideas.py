"""
Подборка «Вариантов» конструктора блеска: чем дополнить узор, как его
обработать и как ему двигаться. Идеи формы стоят у самих видов слоёв
(sheen_layers, `ideas`), цвета - из PALETTES, складывает их страница
(sheen-ideas.js)

Направление, поворот и отражение подборка не трогает: перевёрнутый слой
выглядит ошибкой, а не предложением
"""

from __future__ import annotations

from src.services.sheen_layers import defaults


def _with(ru: str, en: str, kind: str, under: bool = False, **fields) -> dict:
    """Новый слой к узору. `under` - ложится под остальные"""
    return {"label": (ru, en), "under": under, "layer": {**defaults(kind), "end": 1.0, "fill": "solid", **fields}}


def _all(ru: str, en: str, finish: dict | None = None, **fields) -> dict:
    """Поля каждому слою и отделка всему узору"""
    return {"label": (ru, en), "set": fields, "finish": finish or {}}


_CUT = {"blend": "cut", "fade": 0, "show": "still", "inside": 0}

ACCENTS = [
    _with("Искры", "Sparkles", "sparkle", count=45, size=0.04),
    _with("Полоса следом", "Trailing stripe", "stripe", width=0.1, start=0.2, power=0.8),
    _with("Кольцо в конце", "Closing ring", "rings", count=1, width=0.14, glow=0.5, start=0.4, power=0.8),
    _with("Молнии", "Lightning", "lightning", count=1, rate=5, power=0.9),
    _with("Звёзды", "Stars", "shapes", count=14, size=0.24, speed=0.8),
    _with("Штрихи скорости", "Speed lines", "streaks", count=26, speed=3, power=0.6),
    _with("Помехи", "Glitches", "glitch", count=6, power=0.6),
    _with("Линия пульса", "Pulse line", "wave", cycles=3, thick=0.04, power=0.85),
    _with("Дымка сзади", "Mist behind", "clouds", under=True, scale=5, density=0.45, power=0.4),
    _with("Соты сзади", "Honeycomb behind", "grid", under=True, show="still", inside=0.1, power=0.35),
    _with("Лучи сзади", "Rays behind", "rays", under=True, arms=12, width=0.4, speed=0.3, power=0.35),
    _with("Огонь снизу", "Fire below", "fire", under=True, height=0.45, power=0.6),
    _with("Вода сзади", "Water behind", "water", under=True, power=0.4),
    _with("Разбить на соты", "Split into honeycomb", "grid", size=0.24, line=0.22, **_CUT),
    _with("Разбить на чешую", "Split into scales", "grid", form="scales", size=0.26, line=0.2, **_CUT),
    _with("Разбить на плитки", "Split into tiles", "grid", form="square", size=0.2, line=0.2, **_CUT),
    _with("Рваные клочья", "Torn patches", "clouds", blend="mask", fade=0, scale=3, density=0.6),
]
LOOKS = [
    _all("Неоновый контур", "Neon outline", contour="yes", glow=0.7),
    _all("Сияние", "Radiance", {"bloom": 0.4}, glow=0.7),
    _all("Шлейф", "Afterimage", echo=0.7),
    _all("Пиксели", "Pixels", pixel=0.09),
    _all("Старый экран", "Old screen", scan=0.9, dust=0.3),
    _all("Рябь", "Ripple", wobble=0.14, wobble_n=4),
    _all("Песок", "Sand", dust=0.8),
    _all("Трафарет", "Stencil", crisp=0.9, glow=0, echo=0),
    _all("Ярче и контрастнее", "Brighter, more contrast", {"contrast": 0.5, "bloom": 0.5, "bright": 1.3}),
    _all("Тёмные края", "Dark edges", {"edges": 0.8}),
]
MOVES = [
    _all("Дважды за проход", "Twice per pass", repeat=2),
    _all("Четыре раза за проход", "Four times per pass", repeat=4),
    _all("Рывками", "In steps", ease="steps"),
    _all("Пружиной", "Springy", ease="spring"),
    _all("С разгоном", "Speeding up", ease="in"),
    _all("Мерцает", "Flickering", flicker=0.7),
    _all("Туда и обратно", "Back and forth", {"play": "back"}),
]
