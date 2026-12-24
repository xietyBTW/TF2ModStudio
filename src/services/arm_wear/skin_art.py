"""Что нарисовано на голой коже: свой вид класса, слои и наколки

Лежит в отметке `model.BARE`, приходит с диска и со страницы, поэтому всё приводится к
своим границам
"""

from __future__ import annotations

import math
import re
from typing import Any, List, NamedTuple, Optional, Tuple

from src.services.arm_bare.looks import sketches

#: Слои снизу вверх, рисует их arm_bare.looks.layers. Живость - сама кожа
LAYERS = "alive", "veins", "bruises", "scars", "hair", "dirt"
MOST = 12                               # наколок на обеих руках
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


class Style(NamedTuple):
    """Чем раскрашена голая кожа"""
    seed: int = 0                       # номер узора своего вида, см. arm_bare.looks.spot
    power: float = 1.0                  # 0 - рисунка не видно
    own: bool = True                    # свой вид класса или обычная кожа
    layers: Tuple[Tuple[str, int], ...] = ()
    shuffle: int = 0                    # номер расстановки слоёв
    tattoos: Tuple[Tattoo, ...] = ()


def layers(raw: Any) -> Tuple[Tuple[str, int], ...]:
    """Слои с их силой в процентах, выключенных нет"""
    found = raw if isinstance(raw, dict) else {}
    return tuple((name, power) for name in LAYERS if (power := whole(found.get(name), 0, 100)))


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


def listed(found: Tuple[Tattoo, ...]) -> List[dict]:
    return [t._asdict() for t in found]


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
