"""Что нарисовано на голой коже: свой вид класса, слои, наколки и мазки кисти

Лежит в отметке `model.SKIN`, приходит с диска и со страницы, поэтому всё приводится к
своим границам
"""

from __future__ import annotations

import base64
import binascii
import math
import re
from typing import Any, List, NamedTuple, Optional, Tuple

import numpy as np

from src.services.arm_bare.looks import sketches

#: Слои снизу вверх, рисует их arm_bare.looks.layers. Живость - сама кожа
LAYERS = "alive", "veins", "bruises", "scars", "hair", "dirt", "blood"
MOST = 12                               # наколок на обеих руках
DOTS = 8000                             # касаний кисти на обеих руках
#: Касание - шесть чисел int16. Во сколько раз каждое больше своего: вдоль руки, обход в
#: радианах, от оси, наклон кожи вдоль руки и вокруг, сколько раз кисть коснулась
_SCALE = np.float32([1000, 10000, 1000, 10000, 10000, 100])
MAX_SEED = 9999
_COLOR = re.compile(r"^#[0-9a-f]{6}$")


class Tattoo(NamedTuple):
    sketch: str                         # см. arm_bare.looks.sketches
    left: bool = True
    along: float = 5.5                  # от запястья к локтю, предплечье - 10
    turn: float = 0.0                   # вокруг руки в градусах, 0 - к игроку
    size: float = 1.0
    angle: float = 0.0                  # наклон в градусах, 0 - верхом к кисти
    color: str = ""                     # одной краской, пусто - в цвете
    power: int = 100


class Stroke(NamedTuple):
    """Один проход кистью по коже, см. arm_bare.looks.brush"""
    layer: str                          # один из LAYERS, кроме живости
    dots: str                           # касания по порядку в base64, см. _SCALE
    left: bool = True
    size: float = 0.45                  # радиус
    power: int = 70
    kind: float = 0.0                   # давность от 0 до 3, у грязи 0 - земля, 1 - сажа, 2 - масло
    erase: bool = False

    @property
    def path(self) -> np.ndarray:
        """(K, 6) касания в мерах руки"""
        return np.frombuffer(base64.b64decode(self.dots), "<i2").reshape(-1, len(_SCALE)) / _SCALE


class Style(NamedTuple):
    """Чем раскрашена голая кожа"""
    seed: int = 0                       # номер узора своего вида, см. arm_bare.looks.spot
    power: float = 1.0                  # 0 - рисунка не видно
    own: bool = True                    # свой вид класса или обычная кожа
    layers: Tuple[Tuple[str, int], ...] = ()
    shuffle: Tuple[Tuple[str, int], ...] = ()       # номер расстановки слоя, если не нулевой
    tattoos: Tuple[Tattoo, ...] = ()
    strokes: Tuple[Stroke, ...] = ()


def layers(raw: Any) -> Tuple[Tuple[str, int], ...]:
    """Слои с их силой в процентах, выключенных нет"""
    return _each(raw if isinstance(raw, dict) else {}, 100)


def shuffle(raw: Any) -> Tuple[Tuple[str, int], ...]:
    """Расстановка каждого слоя. Раньше номер был один на все"""
    return _each(raw if isinstance(raw, dict) else dict.fromkeys(LAYERS, raw), MAX_SEED)


def _each(found: dict, most: int) -> Tuple[Tuple[str, int], ...]:
    return tuple((name, value) for name in LAYERS if (value := whole(found.get(name), 0, most)))


def tattoos(raw: Any) -> Tuple[Tattoo, ...]:
    found = map(_tattoo, raw if isinstance(raw, (list, tuple)) else ())
    return tuple(t for t in found if t is not None)[:MOST]


def _tattoo(raw: Any) -> Optional[Tattoo]:
    if not isinstance(raw, dict) or not sketches.known(raw.get("sketch")):
        return None
    color = str(raw.get("color") or "").lower()
    return Tattoo(raw["sketch"], raw.get("left") is not False, _number(raw.get("along"), 5.5, -9, 20),
                  _number(raw.get("turn"), 0, -180, 180), _number(raw.get("size"), 1, 0.3, 3),
                  _number(raw.get("angle"), 0, -180, 180), color if _COLOR.match(color) else "",
                  whole(raw.get("power"), 100, 100))


def strokes(raw: Any) -> Tuple[Stroke, ...]:
    """Мазки по порядку, пока касаний не больше DOTS"""
    out, left = [], DOTS
    for stroke in filter(None, map(_stroke, raw if isinstance(raw, (list, tuple)) else ())):
        left -= len(stroke.path)
        if left < 0:
            break
        out.append(stroke)
    return tuple(out)


def _stroke(raw: Any) -> Optional[Stroke]:
    if not isinstance(raw, dict) or raw.get("layer") not in LAYERS[1:]:
        return None
    dots = str(raw.get("dots") or "")[:DOTS * 16]
    try:
        long = len(base64.b64decode(dots, validate=True))
    except (binascii.Error, ValueError):
        return None
    if not long or long % (2 * len(_SCALE)):
        return None
    return Stroke(raw["layer"], dots, raw.get("left") is not False, _number(raw.get("size"), 0.45, 0.1, 2),
                  whole(raw.get("power"), 70, 100), _number(raw.get("kind"), 0, 0, 3), raw.get("erase") is True)


def listed(found: Tuple[NamedTuple, ...]) -> List[dict]:
    return [one._asdict() for one in found]


def whole(value: Any, usual: int, most: int) -> int:
    try:
        return min(most, max(0, int(value)))
    except (TypeError, ValueError, OverflowError):
        return usual


def _number(value: Any, usual: float, low: float, high: float) -> float:
    try:
        found = float(value)
    except (TypeError, ValueError, OverflowError):
        return usual
    return round(min(high, max(low, found)), 3) if math.isfinite(found) else usual
