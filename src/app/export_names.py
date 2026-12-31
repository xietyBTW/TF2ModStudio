"""
Вопрос перед тем, как мод заменит чужой файл в папке экспорта

Пробная сборка того же предмета заменяет свой прошлый файл молча: её делают
по десять раз подряд. Обо всём остальном спрашиваем - имя легко совпадает у
разных предметов, а старый мод после замены не вернуть
"""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

#: {файл: чей он} - что собрано за этот запуск
_built: Dict[str, str] = {}


def _key(folder: str, filename: str) -> str:
    return os.path.normcase(os.path.abspath(os.path.join(folder, filename)))


def question(folder: str, filename: str, owner: str = '',
             agreed: Any = False) -> Optional[Dict[str, Any]]:
    """{'confirm_overwrite': имя} странице или None. `owner` - ключ предмета,
    пустой не совпадает ни с чем"""
    key = _key(folder, filename)
    if agreed or not os.path.isfile(key) or (owner and _built.get(key) == owner):
        return None
    return {'confirm_overwrite': filename}


def remember(folder: str, filename: str, owner: str = '') -> None:
    _built[_key(folder, filename)] = owner
