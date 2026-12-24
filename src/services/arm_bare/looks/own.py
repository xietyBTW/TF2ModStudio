"""Свои наколки: картинка человека остаётся в приложении

В работе лежит её номер, а не файл: исходник переложат, и наколка пропала бы. Убранная из
списка уходит в `deleted`, работы рисуют её и оттуда
"""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import List, NamedTuple, Optional

import numpy as np
from PIL import Image, ImageFilter, ImageOps, PngImagePlugin

from src.shared.file_utils import write_bytes_atomic

_ID = re.compile(r"^own_[0-9a-f]{12}$")
_SIDE = 880                             # крупнее на кожу не ложится и самый большой размер
_NEAR = 36                              # насколько цвет бумаги бывает неровным, JPEG её портит


class Entry(NamedTuple):
    id: str
    name: str
    hidden: bool


class Empty(ValueError):
    """На картинке ничего не нарисовано"""


def library_dir() -> Path:
    from src.services import work_store
    return (Path(work_store.WORK_DIR) / "tattoos").resolve()


def add(path: str) -> str:
    """Картинка - в список, ответ - её номер. Та же второй раз не плодится"""
    key = "own_" + hashlib.sha1(Path(path).read_bytes()).hexdigest()[:12]
    target, gone = _paths(key)
    if target.is_file():
        return key
    target.parent.mkdir(parents=True, exist_ok=True)
    if gone.is_file():
        gone.replace(target)
        return key
    note = PngImagePlugin.PngInfo()
    note.add_itxt("name", Path(path).stem[:60])
    out = io.BytesIO()
    with Image.open(path) as picture:
        _drawn(picture).save(out, "PNG", pnginfo=note)
    write_bytes_atomic(target, out.getvalue())
    return key


def hide(key: str) -> None:
    if _ID.match(key):
        target, gone = _paths(key)
        gone.parent.mkdir(parents=True, exist_ok=True)
        if target.is_file():
            target.replace(gone)


def entries() -> List[Entry]:
    """Новые первыми, убранные тоже: они бывают на руке"""
    found = [(file.stat().st_mtime, Entry(file.stem, _name(file), hidden))
             for hidden, folder in ((False, library_dir()), (True, library_dir() / "deleted"))
             for file in folder.glob("own_*.png") if _ID.match(file.stem)]
    return [entry for _, entry in sorted(found, key=lambda f: -f[0])]


def file(key: str) -> Optional[Path]:
    return next((p for p in _paths(key) if p.is_file()), None) if _ID.match(key) else None


def _paths(key: str):
    return library_dir() / f"{key}.png", library_dir() / "deleted" / f"{key}.png"


def _name(png: Path) -> str:
    try:
        with Image.open(png) as image:
            return str(image.info.get("name") or "")
    except OSError:
        return ""


def _drawn(picture: Image.Image) -> Image.Image:
    """Рисунок без фона посреди квадратной клетки"""
    whole = ImageOps.exif_transpose(picture).convert("RGBA")
    whole.thumbnail((_SIDE, _SIDE), Image.LANCZOS)
    out = Image.fromarray(_cut(np.asarray(whole, np.float32)).clip(0, 255).round().astype(np.uint8), "RGBA")
    box = out.getchannel("A").point(lambda a: 255 * (a > 8)).getbbox()
    if box is None:
        raise Empty("На картинке ничего не нарисовано")
    out = out.crop(box)
    side = round(max(out.size) * 1.03) + 2
    cell = Image.new("RGBA", (side, side))
    cell.paste(out, ((side - out.width) // 2, (side - out.height) // 2))
    return cell


def _cut(image: np.ndarray) -> np.ndarray:
    """Снимает одноцветный фон. Со своей прозрачностью картинка остаётся как есть, и
    фото тоже: фона у него нет"""
    rim = np.concatenate([image[0], image[-1], image[:, 0], image[:, -1]])
    paper = np.median(rim[:, :3], 0)
    if image[..., 3].min() < 250 or (np.abs(rim[:, :3] - paper).max(1) > _NEAR).mean() > 0.1:
        return image
    out, color = image.copy(), image[..., :3]
    if paper.min() > 200 and np.percentile(np.ptp(color, axis=2), 99) < 24:
        # Чёрная краска на бумаге: белое внутри рисунка - тоже кожа, а серое - разбавленная краска
        light = color.mean(2)
        dark = np.percentile(light, 1)
        out[..., :3] = min(dark, 60.0)
        out[..., 3] = 255 * ((paper.mean() - _NEAR / 3 - light) / max(paper.mean() - _NEAR / 3 - dark, 1)).clip(0, 1)
        return out
    far = np.abs(color - paper).max(2)
    outside = _reached(far < _NEAR)
    edge = np.asarray(Image.fromarray(outside).convert("L").filter(ImageFilter.MaxFilter(5))) > 0
    share = np.where(outside, 0, np.where(edge, (far / 150).clip(0, 1), 1))
    # В пикселях края бумага смешана с краской, и вокруг рисунка шла бы её кайма
    out[..., :3] = paper + (color - paper) / np.maximum(share, 0.2)[..., None]
    out[..., 3] = 255 * share
    return out


def _reached(free: np.ndarray) -> np.ndarray:
    """Что из `free` соединено с краем картинки"""
    seen = free.copy()
    seen[1:-1, 1:-1] = False
    count = 0
    while (now := int(seen.sum())) != count:
        count = now
        for turned, wall in ((seen, ~free), (seen.T, ~free.T)):
            for way in (1, -1):
                at = np.arange(1, turned.shape[1] + 1)
                here, stop = turned[:, ::way], wall[:, ::way]
                here |= np.maximum.accumulate(here * at, 1) > np.maximum.accumulate(stop * at, 1)
        seen &= free
    return seen
