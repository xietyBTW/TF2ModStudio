"""Читается ли картинка, которую выбрал человек

Без проверки битый файл молча ложился на карточку, а сборка потом винила модель
"""

from __future__ import annotations

import os
from functools import lru_cache

from PIL import Image

from src.services import vtf_image  # noqa: F401  - Pillow читает и VTF
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def trouble(path: str) -> str:
    """Почему картинку не взять. Пусто - годится"""
    if not path or not os.path.isfile(path):
        return 'Файл картинки не найден'
    stamp = os.stat(path)
    return _read(path, stamp.st_mtime_ns, stamp.st_size)


@lru_cache(maxsize=64)
def _read(path: str, _changed: int, _size: int) -> str:
    try:
        with Image.open(path) as img:
            img.load()
            # Файл .vtf сборка кладёт в мод как есть, не перерисовывая
            if img.format == 'VTF' or not path.lower().endswith('.vtf'):
                return ''
            logger.warning(f'картинка {path}: внутри {img.format}, а не VTF')
    # Pillow на битом файле бросает что угодно: OSError, ValueError, SyntaxError
    except Exception as exc:                                 # noqa: BLE001
        logger.warning(f'картинка {path}: {exc}')
    return 'Картинка не читается: файл повреждён или это не картинка'
