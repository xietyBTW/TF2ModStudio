"""Рисование развёртки с заворотом за край текстуры"""

import math
from typing import Iterable, Tuple


#: Больше повторов бывает только у битой развёртки: на сетке в тысячи плиток
#: рисование не кончилось бы
_MAX_TILES = 32


def draw_wrapped(draw, polygons: Iterable, size: Tuple[int, int]) -> None:
    """Треугольники развёртки на холсте. Выступ за край плитки 0..1 ложится
    с другой стороны - текстура в игре повторяется"""
    width, height = size
    for tri in polygons:
        us, vs = [u for u, _ in tri], [v for _, v in tri]
        for du in _tiles(min(us), max(us)):
            for dv in _tiles(min(vs), max(vs)):
                draw.polygon([((u - du) * width, (1.0 - (v - dv)) * height)
                              for u, v in tri], fill=255)


def _tiles(low: float, high: float) -> range:
    # Порог: касание края с погрешностью записи плиткой не считается
    first = math.floor(low + 1e-4)
    return range(first, min(first + _MAX_TILES, max(first + 1, math.ceil(high - 1e-4))))
