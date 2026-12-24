"""Вещь на руках так, как её выбрал человек: модель косметики, стиль, краска

В том же списке отметки `BARE`: рукава или перчатки класса сняты (arm_bare).

В работе лежит словарём `to_dict`. Меша здесь нет: из этого описания его строит
`build.dress`, один и тот же для превью и для сборки
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, List, Optional, Tuple

from src.services import item_paint
from src.services.arm_wear import skin_art
from src.services.arm_wear.skin_art import Style, Tattoo, whole

#: Путь модели косметики внутри VPK: работа приходит с диска, и `..` в ней не место
_MODEL = re.compile(r"^models/(?:[\w.\-]+/)+[\w.\-]+\.mdl$")
_MAX_ROW, _MAX_SEED = 64, 9999
#: Вместо модели: что с рук класса снято
SLEEVE, GLOVE = BARE = "bare:sleeve", "bare:glove"


@dataclass(frozen=True)
class Wear:
    model: str                          # MDL косметики для класса этих рук или одно из BARE
    name: str = ""
    icon: str = ""                      # ключ иконки каталога
    key: str = ""                       # шапка каталога: по ней находятся стили
    style: str = ""
    row: int = 0                        # строка скина стиля, красная. У BARE 1 - кожа своего вида
    paint: Tuple[str, ...] = ()         # (RED, BLU) или пусто - без краски
    visible: bool = True
    seed: int = 0                       # номер узора на коже своего вида
    power: int = 100                    # его сила в процентах
    layers: Tuple[Tuple[str, int], ...] = ()        # слои на голой коже, см. skin_art
    shuffle: int = 0                    # номер их расстановки
    tattoos: Tuple[Tattoo, ...] = ()

    @property
    def look(self) -> Style:
        """Чем раскрашена голая кожа"""
        return Style(self.seed, self.power / 100, bool(self.row), self.layers, self.shuffle, self.tattoos)

    def to_dict(self) -> dict:
        return {**asdict(self), "paint": list(self.paint), "layers": dict(self.layers), "tattoos": skin_art.listed(self.tattoos)}


def from_dict(raw: Any) -> Optional[Wear]:
    """Вещь из работы. None - без модели показывать нечего"""
    if not isinstance(raw, dict):
        return None
    model = str(raw.get("model") or "").replace("\\", "/").lower()
    if model not in BARE and (not _MODEL.match(model) or ".." in model):
        return None
    return Wear(model=model, row=whole(raw.get("row"), 0, _MAX_ROW), seed=whole(raw.get("seed"), 0, _MAX_SEED),
                power=whole(raw.get("power"), 100, 100), shuffle=whole(raw.get("shuffle"), 0, _MAX_SEED),
                layers=skin_art.layers(raw.get("layers")), tattoos=skin_art.tattoos(raw.get("tattoos")), paint=item_paint.colors(raw.get("paint")),
                visible=raw.get("visible") is not False,
                **{k: str(raw.get(k) or "")[:300] for k in ("name", "icon", "key", "style")})


def load_all(raw: Any) -> List[Wear]:
    return [w for w in map(from_dict, raw or ()) if w is not None]


def shown(raw: Any) -> List[Wear]:
    """Что надето. Одна модель дважды - два меша в одном месте, берётся первая"""
    return list({w.model: w for w in reversed(load_all(raw)) if w.visible}.values())[::-1]
