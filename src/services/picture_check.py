"""Читается ли картинка, которую выбрал человек

Без проверки битый файл молча ложился на карточку, а сборка потом винила модель
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from PIL import Image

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
    from src.services.vtf_preview_service import vtf_bytes_to_png_bytes

    try:
        if path.lower().endswith('.vtf'):
            if vtf_bytes_to_png_bytes(Path(path).read_bytes()):
                return ''
        else:
            with Image.open(path) as img:
                img.load()
            return ''
    # Pillow на битом файле бросает что угодно: OSError, ValueError, SyntaxError
    except Exception as exc:                                 # noqa: BLE001
        logger.warning(f'картинка {path}: {exc}')
    return 'Картинка не читается: файл повреждён или это не картинка'
