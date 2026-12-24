"""
Поля слоёв конструктора блеска: описание, проверка присланного и цвет

Поле - кортеж (ключ, вид, умолчание, мин, макс, шаг, подписи ru/en). По этим
же кортежам страница строит форму, поэтому новое поле описывается один раз
"""

from __future__ import annotations

import math
import re

import numpy as np

DEFAULT_STOPS = [[0.0, "#ff4d4d"], [0.5, "#ffc93c"], [1.0, "#ff66b3"]]
MAX_STOPS = 8
MAX_TEXT = 60
_YES_NO = ("no", "yes")

#: Поля любого слоя. «image» - цвета самой картинки, есть только у неё
COMMON = [
    ("fill", "choice", "solid", ("solid", "space", "time", "flow", "heat", "image"), None, None,
     ("Заливка", "Fill")),
    ("color", "color", "#ffffff", None, None, None, ("Цвет слоя", "Layer color")),
    ("stops", "stops", DEFAULT_STOPS, None, None, None, ("Градиент", "Gradient")),
    ("gangle", "angle", 0, 0, 359, 1, ("Направление градиента", "Gradient direction")),
    ("turns", "range", 1, 1, 6, 1, ("Оборотов цвета", "Color turns")),
    ("power", "range", 1.0, 0, 1, 0.05, ("Яркость", "Brightness")),
    ("blend", "choice", "max", ("max", "add", "over", "screen", "diff", "mask", "cut"), None, None,
     ("Смешивание со слоями ниже", "Blend with layers below")),
    ("fade", "range", 0.15, 0, 0.5, 0.01, ("Плавность входа и выхода", "Fade in and out")),
    ("repeat", "range", 1, 1, 8, 1, ("Повторов за отрезок", "Repeats")),
    ("bounce", "choice", "once", ("once", "back"), None, None, ("Как повторять", "Repeat as")),
    ("ease", "choice", "even", ("even", "in", "out", "both", "spring", "steps"), None, None,
     ("Ход движения", "Easing")),
    ("reverse", "choice", "no", _YES_NO, None, None, ("Задом наперёд", "Reversed")),
    ("flicker", "range", 0, 0, 1, 0.05, ("Мерцание", "Flicker")),
    ("mirror", "choice", "none", ("none", "x", "y", "both"), None, None, ("Отражение", "Mirror")),
    ("tile_x", "range", 1, 1, 8, 1, ("Копий вдоль", "Copies along")),
    ("tile_y", "range", 1, 1, 6, 1, ("Копий поперёк", "Copies across")),
    ("turn", "range", 0, -180, 180, 1, ("Поворот слоя, °", "Layer rotation, °")),
    ("zoom", "range", 1, 0.2, 4, 0.05, ("Масштаб слоя", "Layer scale")),
    ("shift_x", "range", 0, -1, 1, 0.01, ("Сдвиг вдоль", "Shift along")),
    ("shift_y", "range", 0, -1, 1, 0.01, ("Сдвиг поперёк", "Shift across")),
    ("wobble", "range", 0, 0, 0.4, 0.01, ("Рябь", "Ripple")),
    ("wobble_n", "range", 3, 1, 12, 1, ("Частота ряби", "Ripple frequency")),
    ("pixel", "range", 0, 0, 0.3, 0.01, ("Пиксели", "Pixelate")),
    ("crisp", "range", 0, 0, 1, 0.05, ("Чёткость", "Crispness")),
    ("contour", "choice", "no", _YES_NO, None, None, ("Только контур", "Outline only")),
    ("glow", "range", 0, 0, 1, 0.05, ("Свечение", "Glow")),
    ("echo", "range", 0, 0, 1, 0.05, ("Шлейф", "Afterimage")),
    ("dust", "range", 0, 0, 1, 0.05, ("Зерно", "Grain")),
    ("scan", "range", 0, 0, 1, 0.05, ("Строки экрана", "Scan lines")),
]
#: Как страница складывает общие поля в разделы
GROUPS = {
    "time": (("Движение во времени", "Timing"), ("fade", "ease", "repeat", "bounce", "reverse", "flicker")),
    "place": (("Положение и копии", "Placement and copies"),
              ("mirror", "tile_x", "tile_y", "turn", "zoom", "shift_x", "shift_y")),
    "look": (("Эффекты слоя", "Layer effects"),
             ("glow", "echo", "wobble", "wobble_n", "pixel", "crisp", "contour", "dust", "scan")),
}
#: Обработка узора целиком, поверх всех слоёв
FINISH = [
    ("bright", "range", 1.0, 0.2, 2, 0.05, ("Яркость", "Brightness")),
    ("contrast", "range", 0, 0, 1, 0.05, ("Контраст", "Contrast")),
    ("bloom", "range", 0, 0, 1, 0.05, ("Свечение", "Glow")),
    ("edges", "range", 0, 0, 1, 0.05, ("Затемнить края", "Darken edges")),
    ("tempo", "choice", "even", ("even", "in", "out", "both"), None, None, ("Ход прохода", "Pass easing")),
    ("play", "choice", "once", ("once", "back"), None, None, ("Проход", "Pass")),
]
CHOICE_LABELS = {
    "right": ("→", "→"), "left": ("←", "←"), "down": ("↓", "↓"), "up": ("↑", "↑"),
    "reveal": ("Полосой", "With a stripe"), "flash": ("Вспышкой", "As a flash"),
    "still": ("Всё время", "All the time"),
    "own": ("Своя", "Its own"), "span": ("Один раз за слой", "Once per layer"),
    "fit": ("Целиком", "Whole"), "stretch": ("Растянуть", "Stretch"),
    "solid": ("Один цвет", "One color"), "space": ("Градиент", "Gradient"),
    "time": ("Перелив", "Color shift"), "image": ("Цвета картинки", "Picture colors"),
    "flow": ("Бегущий градиент", "Running gradient"), "heat": ("По яркости", "By brightness"),
    "max": ("Светлее", "Lighten"), "add": ("Сложить", "Add"), "over": ("Поверх", "Over"),
    "screen": ("Экран", "Screen"), "diff": ("Разница", "Difference"),
    "mask": ("Маска", "Mask"), "cut": ("Вырезать", "Cut out"),
    "once": ("Заново", "Restart"), "back": ("Туда и обратно", "Back and forth"),
    "no": ("Нет", "No"), "yes": ("Да", "Yes"),
    "even": ("Ровно", "Even"), "in": ("Разгон", "Speed up"), "out": ("Торможение", "Slow down"),
    "both": ("Оба", "Both"), "spring": ("Пружина", "Spring"), "steps": ("Рывками", "In steps"),
    "none": ("Нет", "No"), "x": ("Вдоль", "Along"), "y": ("Поперёк", "Across"),
}
#: Поля-счётчики: целые
_WHOLE = {"count", "pulses", "repeat", "turns", "tile_x", "tile_y", "wobble_n", "arms", "branches",
          "rate", "segments", "bars", "cycles"}
#: Углы старых узоров: 0° - вдоль оружия к дулу, 90° - вниз, как на плитке превью
_OLD_DIRS = {"right": 0, "down": 90, "left": 180, "up": 270}


def times(k: float) -> dict:
    """Значение поля в идее: во сколько раз против нынешнего"""
    return {"times": k}


def _finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def clean_stops(value) -> list:
    """Точки градиента [[позиция 0…1, #rrggbb]], от 2 до MAX_STOPS, по порядку"""
    out = []
    for item in value if isinstance(value, list) else []:
        try:
            pos, colour = float(item[0]), str(item[1]).lower()
        except (TypeError, ValueError, IndexError):
            continue
        if re.fullmatch(r"#[0-9a-f]{6}", colour) and math.isfinite(pos):
            out.append([min(1.0, max(0.0, pos)), colour])
    out.sort(key=lambda st: st[0])
    return out[:MAX_STOPS] if len(out) >= 2 else [list(st) for st in DEFAULT_STOPS]


def clean_value(field: tuple, raw: dict):
    """Значение поля из присланного: в пределах, мусор - умолчание"""
    key, view, default, lo, hi, _step, _label = field
    value = raw.get(key, default)
    if view == "choice":
        return value if value in lo else default
    if view == "stops":
        return clean_stops(value)
    if view == "color":
        return str(value).lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", str(value)) else default
    if view == "image":
        return str(value or "")
    if view == "text":
        return re.sub(r"[\x00-\x1f\x7f]", " ", str(value))[:MAX_TEXT]
    if view == "angle":
        return int(round(float(value) % 360)) % 360 if _finite(value) else default
    v = min(hi, max(lo, float(value))) if _finite(value) else default
    return int(round(v)) if view == "seed" or key in _WHOLE else v


def upgrade(raw: dict) -> dict:
    """Слой узора прошлых версий в нынешних полях"""
    raw = dict(raw)
    if "angle" not in raw and raw.get("dir") in _OLD_DIRS:
        raw["angle"] = _OLD_DIRS[raw["dir"]]
    if raw.get("fill") in ("along", "across"):
        raw["gangle"] = 0 if raw["fill"] == "along" else 90
        raw["fill"] = "space"
    return raw


def clean_span(raw: dict, start: float, end: float) -> tuple:
    """Отрезок слоя (начало, конец) внутри прохода, не короче 0.02"""
    a, b = (min(1.0, max(0.0, float(raw[key]))) if _finite(raw.get(key)) else default
            for key, default in (("start", start), ("end", end)))
    if b < a:
        a, b = b, a
    if b - a < 0.02:
        b = min(1.0, a + 0.02)
        a = b - 0.02
    return a, b


def clean_finish(raw) -> dict:
    """Обработка узора: только то, что отличается от обычного"""
    raw = raw if isinstance(raw, dict) else {}
    made = {f[0]: clean_value(f, raw) for f in FINISH}
    return {f[0]: made[f[0]] for f in FINISH if made[f[0]] != f[2]}


def rgb(hexc: str) -> np.ndarray:
    """#rrggbb -> (3,) float32 0…1"""
    return np.array([int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


def gradient(stops: list, x: np.ndarray) -> np.ndarray:
    """Цвет градиента 0…1 в точках x (любой формы) -> (..., 3)"""
    pos = [st[0] for st in stops]
    cols = np.array([rgb(st[1]) for st in stops])
    return np.stack([np.interp(x, pos, cols[:, c]) for c in range(3)], axis=-1).astype(np.float32)


def ramp(stops: list, closed: bool = False, size: int = 256) -> np.ndarray:
    """Таблица цветов градиента (3, size). `closed` - конец сходится с началом:
    бегущему градиенту нельзя показывать шов"""
    x = np.linspace(0, 1, size, endpoint=not closed)
    if closed:
        stops = [[st[0] * 0.85, st[1]] for st in stops] + [[1.0, stops[0][1]]]
    return gradient(stops, x).T
