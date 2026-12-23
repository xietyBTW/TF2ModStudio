"""Материал кожи: татуировки и голая рука ниже закатанного рукава

В меше такой вещи лежит копия руки персонажа. У модели рук кожа другого оттенка
и формы, и копия поверх неё выглядела рукавом телесного цвета. Поэтому с копии
берётся только рисунок и печатается на родную руку. Там, где под копией родной
рукав, она остаётся, но красится и блестит как кисть
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

import numpy as np
from PIL import Image

from src.services.arm_wear import ink
from src.services.arm_wear.charts import NEAR, hue

_GAIN = (-1.6, 1.1)                 # ln, во сколько раз меняется цвет копии


@dataclass(eq=False)
class Skin:
    """Материал кожи: чем её рисовать, скажет `picture`"""
    name: str                       # имя в модели рук
    mesh: str                       # материал вещи
    hand: str                       # материал рук, на который она похожа
    own: np.ndarray                 # (T, 3, 2) места родной кожи на картинке рук
    item: np.ndarray                # (T, 3, 2) эти же углы на картинке вещи
    near: np.ndarray                # (T, 3) близко ли край: рисунок там гаснет, копия берёт цвет кисти
    tone: Tuple[float, ...] = ()            # цвет кожи вещи, если это её копия, а не рисунок
    sheet: Optional[np.ndarray] = None      # (P, 3, 2) вся такая кожа: у рисунка на картинке вещи, у копии - рук
    glove: bool = False             # кожа только в вырезах, остальное - вещь
    _marks: Dict[str, np.ndarray] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._layout = ink.Layout(self.own, self.item)

    @property
    def printed(self) -> bool:
        return not self.tone

    def picture(self, key: str, item: np.ndarray, hand: Image.Image) -> Image.Image:
        """`key` - чья это картинка `item`: рисунок с неё снимается один раз"""
        look = np.asarray(hand.convert("RGBA"), np.float32)
        if self.printed:
            if key not in self._marks:
                self._marks[key] = ink.lift(item[..., :3], self._layout, self.sheet, self.near)
            out = ink.tattooed(look, self._layout, self._marks[key])
        else:
            out = self._toned(item, look)
        return Image.fromarray(out.clip(0, 255).round().astype(np.uint8), "RGBA")

    def _toned(self, item: np.ndarray, hand: np.ndarray) -> np.ndarray:
        size = item.shape[1::-1]
        rgb, tone = item[..., :3], np.array(self.tone)
        color = np.median(ink.sample(hand, self.sheet.reshape(-1, 2)), 0)
        usual = np.log(np.maximum(color[:3], 6.0) / np.maximum(tone, 6.0)).clip(*_GAIN)
        look = np.log(np.maximum(rgb, 1.0))
        same = np.clip(2.0 - np.linalg.norm(hue(rgb) - hue(tone), axis=-1) / NEAR, 0.0, 1.0)
        out = look + usual * same[..., None]
        if self.near.any():
            near = self._layout.spread(self.near[..., None], size, 0.0).clip(0.0, 1.0)
            there = np.log(np.maximum(ink.sample(ink.softened(hand[..., :3]), self.own), 1.0))
            here = ink.skin_color(rgb, np.maximum(same, near[..., 0]) * self._layout.worn(size))
            joined = self._layout.spread(there, size, 0.0) + (look - here) * (1.0 - near)
            out += (joined - out) * near
        out = np.exp(out)
        # В альфе у рук бывает маска блеска, у вещи своя
        alpha = item[..., 3:] if self.glove else np.full((*out.shape[:2], 1), color[3])
        return np.concatenate([out, alpha], 2)
