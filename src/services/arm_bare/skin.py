"""Материал голой кожи: рука инженера, перекрашенная под тон класса, а где перчатка
снята с родной руки (peel) - сама картинка рук без неё"""

from __future__ import annotations

import io
from typing import NamedTuple, Optional, Tuple

import numpy as np
from PIL import Image

from src.domain.preview.side_cards import WEAR_PREFIX
from src.services.arm_bare.looks.classes import LOOKS
from src.services.arm_bare.peel import Print
from src.services.arm_bare.sheet import Sheet
from src.services.arm_bare.strip import DONOR
from src.services.arm_wear.skin_art import Style

#: Один на обе версии: карточка и правки к ней не меняются, снята ли и перчатка
NAME = f"{WEAR_PREFIX}bare_skin"
_FOLDER = "models/player/engineer"
#: Во сколько раз кожа класса светлее инженера по каналам, по лицу
_TONE = {"spy": (0.94, 0.92, 0.97), "medic": (1.10, 1.09, 1.10)}


class Bare(NamedTuple):
    """Материал в одетых руках, см. arm_wear.build.Worn"""
    tf2_class: str
    printed: Optional[Print] = None
    native: str = ""                # материал рук, голых и в игре
    sheet: Optional[Sheet] = None
    name: str = NAME

    @property
    def hand(self) -> str:
        """Материал рук, чьей картинкой она нарисована. Пусто - своей"""
        return self.printed.hand if self.printed else self.native

    def flat(self, reader, text: str = "", own: Optional[np.ndarray] = None) -> Tuple[str, np.ndarray]:
        """(VMT, картинка на развёртке игры). `text` и `own` - VMT и картинка материала `hand`"""
        from src.services.arm_wear.materials import Look

        if self.hand and not self.printed and own is not None:
            return _matte(text, reader), own
        look = Look(reader, [_FOLDER])
        picture = look.pixels(DONOR)
        if picture is None:
            raise ValueError(f"В игре нет текстуры {_FOLDER}/{DONOR}")
        if self.printed and own is not None:
            return _matte(text, reader), self.printed.picture(own, picture)
        return look.vmt(DONOR), picture * (*_TONE.get(self.tf2_class, (1.0, 1.0, 1.0)), 1.0)

    def picture(self, flat: np.ndarray, style: Style = Style(own=False)) -> np.ndarray:
        """Картинка `flat` на своей развёртке, `style` - чем раскрашена"""
        if not self.sheet:
            return flat
        return self.sheet.picture(flat, self.tf2_class if style.own and self.tf2_class in LOOKS else "", style)


def _matte(text: str, reader) -> str:
    """VMT рук без карты нормалей: на ней складки перчатки. Блеск держала её альфа,
    без неё он был бы полным"""
    from src.services import vmt_parse
    from src.services.part_materials import without_uv_maps
    from src.services.vmt_spread import set_key
    from src.services.vtf_preview_service import vtf_bytes_to_png_bytes

    params = vmt_parse.parse(text).root.params
    raw = reader.find_vtf_for_basetexture(params["bumpmap"]) if "bumpmap" in params else None
    png = vtf_bytes_to_png_bytes(raw) if raw else None
    text = without_uv_maps(text)
    if png and "phongboost" in params:
        mask = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))[..., 3]
        # Кожа блестит сильнее ткани
        text = set_key(text, "$phongboost", f'"{float(params["phongboost"]) * np.percentile(mask, 95) / 255:.3f}"')
    return text
