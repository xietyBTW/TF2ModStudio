"""Кэш в памяти с потолком по объёму"""

import threading
from collections import OrderedDict
from typing import Tuple


class ByteLru:
    """
    Кэш с потолком по БАЙТАМ, а не по числу записей: картинка бывает и в
    полсотни килобайт, и в 16 МБ. Под замком: спрашивают его разные потоки
    """

    def __init__(self, budget: int):
        self._items: "OrderedDict[object, Tuple[object, int]]" = OrderedDict()
        self._budget = budget
        self._used = 0
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            hit = self._items.get(key)
            if hit is None:
                return None
            self._items.move_to_end(key)
            return hit[0]

    def put(self, key, value, size: int) -> None:
        if size > self._budget:
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._used -= old[1]
            self._items[key] = (value, size)
            self._used += size
            while self._used > self._budget:
                _, (_, freed) = self._items.popitem(last=False)
                self._used -= freed

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._used = 0
