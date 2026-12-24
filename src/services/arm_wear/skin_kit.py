"""Из чего сложена голая кожа. Пока её правят, складывает страница на видеокарте
(viewer_skin_live.js): целиком картинка рисуется больше секунды

Порядок и числа те же, что у Sheet._dressed
"""

from __future__ import annotations

import base64
import weakref
from pathlib import Path
from typing import Callable, Dict, NamedTuple

import numpy as np
from PIL import Image

from src.services import fast_png
from src.services.arm_bare.looks import own, sketches
from src.services.arm_bare.looks.layers import DRAWN, WHOLE
from src.services.arm_bare.sheet import Sheet

_KEEP = 3
_PLACE = slice(3, 8)                    # вдоль руки, косинус и синус обхода, от оси, левая ли: looks.spot.marks


class Coat(NamedTuple):
    """Голая кожа показанных рук. `red` и `blue` - на развёртке игры, `look` - чей у неё свой вид"""
    sheet: Sheet
    red: np.ndarray
    blue: np.ndarray
    look: str


_folders: "weakref.WeakKeyDictionary[Sheet, Path]" = weakref.WeakKeyDictionary()


def kit(coat: Coat, seed: int, have: str = "") -> Dict[str, object]:
    """Сама кожа и где на ней что. `seed` меньше нуля - свой вид класса не нужен, `have` -
    чьи места у страницы уже есть: они большие"""
    sheet = coat.sheet
    folder = _folder(sheet)
    out: Dict[str, object] = {"key": folder.name, "size": sheet.size, "whole": WHOLE, "faded": _faded(sheet, folder)}
    for team in ("red", "blue"):
        skin = getattr(coat, team)
        name = f"{hash(skin.tobytes()) & 0xffffffffffff:x}"
        drawn = _saved(folder / f"{name}_{seed}.png", lambda: sheet.drawn(skin, coat.look, seed)[..., :3]) if coat.look and seed >= 0 else ""
        plain = sheet.plain(skin)
        out[team] = {"plain": _saved(folder / f"{name}.png", lambda: plain[..., :3]), "drawn": drawn, "usual": sheet.usual(plain)}
    if have != folder.name:
        # У зеркальных кистей развёртка бывает и за краем картинки
        out["uv"] = _packed(sheet.laid - np.floor(sheet.laid.mean(1, keepdims=True)))
        out["place"] = _packed(sheet.spot[..., _PLACE])
    return out


def layer(coat: Coat, name: str, shuffle: int) -> str:
    """Картинка слоя: во сколько раз он меняет кожу"""
    if name not in DRAWN:
        return ""

    def make() -> np.ndarray:
        out = np.full((*coat.sheet.worn.shape, 3), WHOLE, np.uint8)
        out[coat.sheet.worn] = coat.sheet.layer(name, shuffle)[:, :3]
        return out
    return _saved(_folder(coat.sheet) / f"{name}_{int(shuffle)}.png", make)


def sprite(sketch: str, coat: Coat) -> str:
    """Эскиз крупно, на прозрачном"""
    if not sketches.known(sketch):
        return ""
    if sketch not in sketches.SKETCHES:
        return str(own.file(sketch))
    return _saved(_folder(coat.sheet) / f"{sketch}.png", lambda: np.asarray(sketches.image(sketch).convert("RGBA")))


def _folder(sheet: Sheet) -> Path:
    from src.shared.file_utils import make_preview_dir, touch_preview_dir

    if sheet not in _folders or not _folders[sheet].is_dir():
        _folders[sheet] = Path(make_preview_dir("tf2sg_skin_kit_", keep=_KEEP))
    touch_preview_dir(str(_folders[sheet]))
    return _folders[sheet]


def _faded(sheet: Sheet, folder: Path) -> str:
    def make() -> np.ndarray:
        out = np.full(sheet.worn.shape, 0.86, np.float32)
        out[sheet.worn] = sheet.faded()
        high, wide = out.shape
        # Неровности краски крупные, вчетверо меньшей картинки им хватает
        small = out.reshape(high // 2, 2, wide // 2, 2).mean((1, 3))
        return np.repeat((small * 255).round().astype(np.uint8)[..., None], 3, 2)
    return _saved(folder / "faded.png", make)


def _saved(path: Path, make: Callable[[], np.ndarray]) -> str:
    if not path.is_file():
        fast_png.save(Image.fromarray(make()), str(path))
    return str(path)


def _packed(values: np.ndarray) -> str:
    return base64.b64encode(values.astype("<f4").tobytes()).decode("ascii")
