"""
Живая картинка слоя блеска: кадры GIF, WebP и APNG с их временем

Какой кадр показать, решает слой (sheen_builder._Layer), здесь только чтение
"""

from __future__ import annotations

import bisect
import functools
import math
from pathlib import Path
from typing import List, NamedTuple, Optional

#: Фото MPO с телефона тоже «многокадровое», но это не анимация
_FORMATS = {"GIF", "WEBP", "PNG"}
#: Длиннее не читаем: проход до 8 с, а гифки идут по 10-30 кадров в секунду
MAX_FRAMES = 400
#: Точек на все кадры вместе (RGBA - около 100 МБ), и на один кадр
_ALL_PIXELS = 24 << 20
_FRAME_PIXELS = 1 << 20
#: Кадр без времени (или с нулём) браузеры показывают столько, секунды
_DEFAULT_TIME = 0.1


class Film(NamedTuple):
    frames: List            # PIL RGBA
    ends: List[float]       # когда кадр кончается, секунды от начала

    def at(self, seconds: float):
        """Кадр в этот момент, после конца - сначала"""
        k = bisect.bisect_right(self.ends, seconds % self.ends[-1])
        return self.frames[min(k, len(self.frames) - 1)]


def is_film(path: Optional[Path]) -> bool:
    from PIL import Image
    try:
        with Image.open(path) as img:
            return img.format in _FORMATS and bool(getattr(img, "is_animated", False))
    except (OSError, ValueError, AttributeError):
        return False


@functools.lru_cache(maxsize=2)
def load(path: str, _mtime_ns: int, _size: int) -> Optional[Film]:
    """Кадры файла уменьшенными, None - картинка неподвижна"""
    from PIL import Image

    if not is_film(Path(path)):
        return None
    frames, ends, now = [], [], 0.0
    with Image.open(path) as img:
        count = min(img.n_frames, MAX_FRAMES)
        room = min(_FRAME_PIXELS, _ALL_PIXELS // count)
        k = min(1.0, math.sqrt(room / (img.width * img.height)))
        size = max(1, int(img.width * k)), max(1, int(img.height * k))
        for i in range(count):
            img.seek(i)
            frame = img.convert("RGBA")
            frames.append(frame if frame.size == size
                          else frame.resize(size, Image.LANCZOS, reducing_gap=3.0))
            time = float(img.info.get("duration") or 0) / 1000
            now += time if time > 0.01 else _DEFAULT_TIME
            ends.append(now)
    return Film(frames, ends)
