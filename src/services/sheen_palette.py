"""
Гамма своего узора блеска: как записать цвета слоёв в маску, чтобы игра их
показала

Проход блеска (weapon_sheen_pass, проверено в игре на обрезе):

  цвет            = оттенок эффекта x маска по каналам
  непрозрачность  = самый яркий канал оттенка x КРАСНЫЙ канал маски

Красный цвета и непрозрачность - одно и то же число, поэтому записи три:

  тёплая     оттенок (1, 1, 1), маска = цвет слоя. Белый, жёлтый, красный,
             розовый точны, синий и чёрный прозрачны
  холодная   оттенок (0, 1, 1), красный маски = форма слоя. Чёрный, синий,
             голубой, зелёный точны, красного нет ни у кого
  смешанная  оттенок (1, CARRY, 1). Непрозрачность упирается в единицу уже
             при красном 1/CARRY, а дальше красный свободен: у плотного места
             любой цвет, кроме совсем чёрного (он выходит тёмно-красным).
             Полупрозрачные края подобраны под обычное оружие

Запись выбирают цвета слоёв, человеку думать о ней не нужно
"""

from __future__ import annotations

import functools
from typing import Optional, Set, Tuple

import numpy as np

WARM, COLD, MIXED = "warm", "cold", "mixed"

#: Запас непрозрачности смешанной записи и его канал: у зелёного в DXT1 больше
#: ступеней. Больше запас - чернее чёрный, но грубее ступени на градиенте
CARRY = 20.0
#: Яркость оружия, на которой подбираются полупрозрачные места
_BACK = 0.05
_STEPS, _ALPHAS, _CURVE = 32, 24, 8191
#: Цена спрятанной под слоем раскраски против неточного цвета
_HIDE = 0.06

#: Красного почти нет или он меньше половины зелёного и синего: в тёплой
#: записи такой цвет почти прозрачен
_NO_RED = 0.15
#: Заливки, у которых цвета в точках градиента
_GRADIENTS = ("space", "time", "flow", "heat")


def _rgb(hexc: str) -> Tuple[float, float, float]:
    text = str(hexc or "").lstrip("#")
    try:
        return tuple(int(text[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return (1.0, 1.0, 1.0)


def _suits(r: float, g: float, b: float) -> Set[str]:
    """Какая запись нужна цвету. Обе - красный у него средний, как у
    фиолетового: в тёплой он бледнеет, в холодной синеет"""
    if r > _NO_RED and min(g, b) < r < 0.8 * max(g, b):
        return {WARM, COLD}
    return {COLD} if r <= _NO_RED or r < 0.5 * max(g, b) else {WARM}


def _picture(layer: dict) -> Set[str]:
    """Что нужно заметным цветам картинки. Тёмные не в счёт: чёрный фон в
    тёплой записи прозрачен, и свечение на нём остаётся свечением"""
    from src.services.sheen_layers.picture import resolve_image, source

    path = resolve_image(layer.get("image", ""))
    if not path:
        return {WARM}
    st = path.stat()
    try:
        small = np.asarray(source(str(path), st.st_mtime_ns, st.st_size).resize((32, 32)), np.float32) / 255
    except OSError:
        return {WARM}
    rgb = small[..., :3] if layer.get("invert") != "yes" else 1 - small[..., :3]
    seen = rgb[(small[..., 3] > 0.5) & (rgb.max(axis=-1) > 0.25)]
    asked = [_suits(*c) for c in seen.tolist()]
    return {p for p in (WARM, COLD) if sum(p in a for a in asked) > 0.02 * len(asked)} or {WARM}


def classify(spec: dict) -> str:
    """Запись, в которой видны все слои узора"""
    asked: Set[str] = set()
    for layer in spec.get("layers") or []:
        if not layer.get("on", True) or layer.get("blend") in ("mask", "cut"):
            continue
        fill = layer.get("fill", "solid")
        if fill == "image":
            asked |= _picture(layer)
        elif fill in _GRADIENTS:
            asked |= set().union(*(_suits(*_rgb(c)) for _pos, c in layer.get("stops") or []))
        else:
            asked |= _suits(*_rgb(layer.get("color", "#ffffff")))
    return MIXED if len(asked) > 1 else next(iter(asked), WARM)


def tint(palette: str, bright: float) -> Tuple[float, float, float]:
    """Оттенок эффекта для записи (линейный, как пишет vmt_effects)"""
    red, green = {WARM: (1, 1), COLD: (0, 1), MIXED: (1, CARRY)}[palette]
    return (red * bright, green * bright, bright)


def palette_of(pattern_id: str) -> Optional[str]:
    """Запись узора со своими цветами по id; None - узора нет"""
    from src.services import sheen_library
    data = sheen_library.load(pattern_id, deleted=True)
    return classify(data["spec"]) if data else None


def linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0) + 0.055) / 1.055) ** 2.4).astype(np.float32)


def srgb(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 0) ** (1 / 2.4) - 0.055).astype(np.float32)


def _cap(colour: np.ndarray, alpha) -> np.ndarray:
    """Предел цвета у полупрозрачной точки (3, ...). Своего красного у неё нет:
    синему хватит его цвета, а белый стал бы голубым, и видеокарта, смешивая
    соседние точки маски, обвела бы слой каймой"""
    red = colour[0] / np.maximum(colour.max(axis=0), 1e-4)
    return colour * (1 - red) + alpha / CARRY * red


@functools.lru_cache(maxsize=1)
def _alphas() -> np.ndarray:
    """Номер лучшей непрозрачности на обычном оружии: [форма, r, g, b]"""
    x = linear(np.linspace(0, 1, _STEPS))
    colour = np.stack(np.meshgrid(x, x, x, indexing="ij"))
    out = np.empty((_STEPS,) * 4, np.uint8)
    for i, form in enumerate(x):
        want = form * colour + (1 - form) * _BACK
        misses = []
        for n in range(1, _ALPHAS + 1):
            alpha = n / _ALPHAS
            behind = (1 - alpha) * _BACK
            got = np.clip((want - behind) / alpha, 0, _cap(colour, alpha) if alpha < 1 else 1)
            got[0] = alpha / CARRY if alpha < 1 else np.clip(want[0], 1 / CARRY, 1)
            # Лишняя непрозрачность прячет раскраску оружия под краями слоя
            misses.append(((np.sqrt(alpha * got + behind) - np.sqrt(want)) ** 2).sum(axis=0)
                          + _HIDE * (alpha - form) ** 2)
        out[i] = np.argmin(misses, axis=0)
    return out


@functools.lru_cache(maxsize=1)
def _curves() -> tuple:
    """linear и srgb таблицами: степени на каждый кадр дороже всего остального"""
    x = np.linspace(0, 1, _CURVE + 1)
    return linear(x), srgb(x)


def _curve(table: np.ndarray, x: np.ndarray) -> np.ndarray:
    return table[(x * _CURVE + 0.5).astype(np.intp)]


def mixed_mask(acc: np.ndarray, cov: np.ndarray) -> np.ndarray:
    """Маска смешанной записи (3, h, w) из цвета слоёв и их формы, всё 0…1"""
    to_linear, to_srgb = _curves()
    acc, cov = np.clip(acc, 0, 1), np.clip(cov, 0, 1)
    form = _curve(to_linear, cov)
    colour = _curve(to_linear, acc)
    want = form * colour + (1 - form) * _BACK
    best = _alphas()[tuple((x * (_STEPS - 1) + 0.5).astype(np.intp) for x in (cov, *acc))]
    alpha = (best.astype(np.float32) + 1) / _ALPHAS
    full = best == _ALPHAS - 1
    out = np.clip((want - (1 - alpha) * _BACK) / alpha, 0, np.where(full, 1, _cap(colour, alpha)))
    out[0] = np.where(full, np.clip(want[0], 1 / CARRY, 1), alpha / CARRY)
    out[1] /= CARRY
    out[:, cov < 1 / 255] = 0
    return _curve(to_srgb, out)
