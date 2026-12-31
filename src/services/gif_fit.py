"""
Гифка под предел игры на один VTF

Движок складывает двоичные логарифмы сторон и числа кадров (каждый вниз) и не
читает файл, если вышло больше 25 (materialsystem, CVTFTexture). Вес файла ни
при чём, поэтому сжатие не помогает: только меньшая сторона или меньше кадров
"""

from __future__ import annotations

import math
import os
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate
from typing import Sequence, Tuple

Size = Tuple[int, int]

_ENGINE_BITS = 25
#: Обычная скорость гифок (100 мс на кадр): ради большей резкостью не платим
_SMOOTH_FPS = 10
#: Меньше этого ради плавности не ужимаем: на предмете это уже мыло
_SMALLEST = 512


def max_frames(size: Size) -> int:
    """Сколько кадров такого размера игра читает из одного VTF"""
    bits = sum(max(1, side).bit_length() - 1 for side in size)
    return max(0, (1 << max(0, _ENGINE_BITS - bits + 1)) - 1)


@dataclass(frozen=True)
class Fit:
    """Что от анимации попадёт в VTF"""
    size: Size
    #: Номера исходных кадров по порядку. Долгий кадр повторяется: у VTF
    #: частота одна на всю анимацию
    picks: Tuple[int, ...]
    #: Задержки этих кадров, мс
    delays: Tuple[float, ...]


def spread(delays: Sequence[float], count: int) -> Tuple[int, ...]:
    """`count` кадров через равное время. Длина анимации и первый кадр те же,
    поэтому круг замыкается без рывка"""
    ends = list(accumulate(delays))
    return tuple(bisect_right(ends, i * ends[-1] / count) for i in range(count))


def thin(delays: Sequence[float], count: int) -> Tuple[Tuple[int, ...], Tuple[float, ...]]:
    """(номера кадров, их задержки), не больше `count`"""
    if len(delays) <= count:
        return tuple(range(len(delays))), tuple(delays)
    return spread(delays, count), (sum(delays) / count,) * count


def for_viewer(count: int, side: int) -> Tuple[int, int]:
    """(сторона кадра, сколько кадров) для показа на модели. Вьювер держит все
    кадры на видеокарте, поэтому длинная анимация идёт вдвое мельче: памяти
    столько же, а движение остаётся плавным"""
    if count > max_frames((side, side)):
        side //= 2
    return side, max_frames((side, side))


def fit(delays: Sequence[float], native: Size, size: Size) -> Fit:
    """
    Анимация с кадрами `native` в текстуре `size`

    Сначала уходит размер, которого в самой картинке нет: растянутая до 2048
    гифка 500x500 от уменьшения ничего не теряет. Потом размер, без которого
    движение не плавное, и последними - лишние кадры
    """
    total = len(delays)
    width, height = size
    if total > max_frames(size):
        smooth = min(total, math.ceil(_SMOOTH_FPS * sum(delays) / 1000))
        while (left := max_frames((width, height))) < total:
            spare = native[0] <= width // 2 and native[1] <= height // 2
            if not spare and (left >= smooth or min(width, height) <= _SMALLEST):
                break
            width, height = max(1, width // 2), max(1, height // 2)
    count = min(total, max_frames((width, height)))
    return Fit((width, height), *thin(delays, count))


@lru_cache(maxsize=256)
def _read(path: str, _mtime: int, _bytes: int) -> Tuple[Tuple[int, ...], Size]:
    from PIL import Image

    out = []
    with Image.open(path) as img:
        for index in range(int(getattr(img, 'n_frames', 1))):
            img.seek(index)
            delay = int(img.info.get('duration', 0) or 0)
            # Задержку короче 20 мс браузеры показывают как 100
            out.append(delay if delay >= 20 else 100)
        return tuple(out), img.size


def read(path: str) -> Tuple[Tuple[int, ...], Size]:
    """(задержки кадров в мс, размер картинки)"""
    info = os.stat(path)
    return _read(path, info.st_mtime_ns, info.st_size)


def fit_file(path: str, size: Size) -> Fit:
    """Анимация из файла в текстуре `size`"""
    return fit(*read(path), size)
