"""
Готовые списки из файлов игры между запусками

Каталог звуков, War Paint и иконки оружия собираются из одних и тех же файлов
игры, и каждый запуск тратил на это секунды чистого Python под GIL. Здесь
хранится готовый результат. Место то же, что у запаса превью
(preview_disk_cache): с его потолком, уборкой и кнопкой «Очистить кэш»

Ключ - время и размер исходных файлов и отпечаток кода приложения, поэтому
обновление игры или приложения просто не находит старую запись
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple

from src.services import preview_disk_cache
from src.shared.paths import is_frozen

_KIND = 'game'


def stamp(files: Iterable[object]) -> List[Tuple[str, int, int]]:
    """[(путь, время, размер)] файлов. Нет файла - нули: появится, и отпечаток
    станет другим"""
    out = []
    for file in files:
        path = str(file or '')
        try:
            st = os.stat(path)
            out.append((path, st.st_mtime_ns, st.st_size))
        except OSError:
            out.append((path, 0, 0))
    return out


@functools.lru_cache(maxsize=1)
def _code_stamp() -> str:
    """Отпечаток кода: списки зависят и от правил разбора. Из исходников это
    все файлы src, иначе правка разбора не была бы видна до очистки кэша"""
    if is_frozen():
        return repr(stamp([sys.executable]))
    found = []
    for folder, _dirs, _names in os.walk(Path(__file__).resolve().parents[1]):
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.endswith('.py'):
                    st = entry.stat()
                    found.append((entry.path, st.st_mtime_ns, st.st_size))
    return hashlib.blake2b(repr(sorted(found)).encode('utf-8'), digest_size=16).hexdigest()


def remembered(kind: str, files: Iterable[object], build: Callable[[], object],
               params: tuple = (), keep: Optional[Callable[[], bool]] = None):
    """
    Результат build() с диска, если исходные файлы и код те же

    Результат обязан переживать JSON без изменений: словари со строковыми
    ключами, списки, числа. Пустой не хранится: игры могло не быть на месте.
    `keep` спрашивают после build(), False - не хранить
    """
    key = hashlib.blake2b(
        repr((kind, params, _code_stamp(), stamp(files))).encode('utf-8'),
        digest_size=16).digest()
    raw = preview_disk_cache.get(_KIND, key)
    if raw is not None:
        try:
            return json.loads(raw)
        except ValueError:
            preview_disk_cache.drop(_KIND, key)
    made = build()
    if made and (keep is None or keep()):
        preview_disk_cache.put(_KIND, key, json.dumps(made, ensure_ascii=False).encode('utf-8'))
    return made
