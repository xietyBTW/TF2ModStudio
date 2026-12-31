"""Вещь на руках так, как её выбрал человек: модель косметики, стиль, краска

В том же списке отметки `BARE`: рукава или перчатки класса сняты и что нарисовано на
голой коже (arm_bare).

В работе лежит словарём `to_dict`. Меша здесь нет: из этого описания его строит
`build.dress`, один и тот же для превью и для сборки
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, replace
from typing import Any, List, Optional, Tuple

from src.services import item_paint
from src.services.arm_wear import skin_art
from src.services.arm_wear.skin_art import MAX_SEED, Stroke, Style, Tattoo, whole

#: Путь модели косметики внутри VPK: работа приходит с диска, и `..` в ней не место
_MODEL = re.compile(r"^models/(?:[\w.\-]+/)+[\w.\-]+\.mdl$")
_MAX_ROW = 64
#: Вместо модели: что с рук класса снято и рисунок на его коже. Он отдельно, чтобы не
#: пропадать вместе со снятой отметкой
SLEEVE, GLOVE = OFF = "bare:sleeve", "bare:glove"
SKIN = "bare:skin"
BARE = (*OFF, SKIN)
#: Поля рисунка
_DRAWN = "row", "seed", "power", "layers", "shuffle", "tattoos", "strokes"


@dataclass(frozen=True)
class Wear:
    model: str                          # MDL косметики для класса этих рук или одно из BARE
    name: str = ""
    icon: str = ""                      # ключ иконки каталога
    key: str = ""                       # шапка каталога: по ней находятся стили
    style: str = ""
    row: int = 0                        # строка скина стиля, красная. У SKIN 1 - кожа своего вида
    paint: Tuple[str, ...] = ()         # (RED, BLU) или пусто - без краски
    visible: bool = True
    seed: int = 0                       # номер узора на коже своего вида
    power: int = 100                    # его сила в процентах
    layers: Tuple[Tuple[str, int], ...] = ()        # слои на голой коже, см. skin_art
    shuffle: Tuple[Tuple[str, int], ...] = ()       # и расстановка каждого
    tattoos: Tuple[Tattoo, ...] = ()
    strokes: Tuple[Stroke, ...] = ()    # нарисованное кистью

    @property
    def look(self) -> Style:
        """Чем раскрашена голая кожа"""
        return Style(self.seed, self.power / 100, bool(self.row), self.layers, self.shuffle, self.tattoos, self.strokes)

    @property
    def drawn(self) -> bool:
        """На коже что-то есть"""
        return bool(self.row or self.layers or self.tattoos or self.strokes)

    def dyed(self, by: "Wear") -> "Wear":
        """С рисунком на коже, как у `by`"""
        return replace(self, **{key: getattr(by, key) for key in _DRAWN})

    def to_dict(self) -> dict:
        return {**asdict(self), "paint": list(self.paint), "layers": dict(self.layers), "shuffle": dict(self.shuffle),
                "tattoos": skin_art.listed(self.tattoos), "strokes": skin_art.listed(self.strokes)}


def from_dict(raw: Any) -> Optional[Wear]:
    """Вещь из работы. None - без модели показывать нечего"""
    if not isinstance(raw, dict):
        return None
    model = str(raw.get("model") or "").replace("\\", "/").lower()
    if model not in BARE and (not _MODEL.match(model) or ".." in model):
        return None
    return Wear(model=model, row=whole(raw.get("row"), 0, _MAX_ROW), seed=whole(raw.get("seed"), 0, MAX_SEED),
                power=whole(raw.get("power"), 100, 100), shuffle=skin_art.shuffle(raw.get("shuffle")),
                layers=skin_art.layers(raw.get("layers")), tattoos=skin_art.tattoos(raw.get("tattoos")),
                strokes=skin_art.strokes(raw.get("strokes")), paint=item_paint.colors(raw.get("paint")),
                visible=raw.get("visible") is not False,
                **{k: str(raw.get(k) or "")[:300] for k in ("name", "icon", "key", "style")})


def load_all(raw: Any) -> List[Wear]:
    found = [w for w in map(from_dict, raw or ()) if w is not None]
    # Раньше рисунок лежал у снятого рукава и снятых перчаток
    old = next((w for w in found if w.model in OFF and w.drawn), None)
    if old and all(w.model != SKIN for w in found):
        found.append(Wear(SKIN, old.name).dyed(old))
    return [w.dyed(Wear(w.model)) if w.model in OFF else w for w in found]


def shown(raw: Any) -> List[Wear]:
    """Что надето. Одна модель дважды - два меша в одном месте, берётся первая. Рисунок
    переходит к снятому: руки раздеты и без своей отметки у него те же"""
    found = {w.model: w for w in reversed(load_all(raw)) if w.visible}
    if SKIN in found and not found.keys().isdisjoint(OFF):
        skin = found.pop(SKIN)
        found = {model: w.dyed(skin) if model in OFF else w for model, w in found.items()}
    return list(found.values())[::-1]
