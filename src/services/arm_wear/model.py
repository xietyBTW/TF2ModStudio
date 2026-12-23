"""Вещь на руках так, как её выбрал человек: модель косметики, стиль, краска

В работе лежит словарём `to_dict`. Меша здесь нет: из этого описания его строит
`build.dress`, один и тот же для превью и для сборки
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, List, Optional, Tuple

from src.services import item_paint

#: Путь модели косметики внутри VPK: работа приходит с диска, и `..` в ней не место
_MODEL = re.compile(r"^models/(?:[\w.\-]+/)+[\w.\-]+\.mdl$")
_MAX_ROW = 64


@dataclass(frozen=True)
class Wear:
    model: str                          # MDL косметики для класса этих рук
    name: str = ""
    icon: str = ""                      # ключ иконки каталога
    key: str = ""                       # шапка каталога: по ней находятся стили
    style: str = ""
    row: int = 0                        # строка скина стиля, красная
    paint: Tuple[str, ...] = ()         # (RED, BLU) или пусто - без краски
    visible: bool = True

    def to_dict(self) -> dict:
        return {**asdict(self), "paint": list(self.paint)}


def from_dict(raw: Any) -> Optional[Wear]:
    """Вещь из работы. None - без модели показывать нечего"""
    if not isinstance(raw, dict):
        return None
    model = str(raw.get("model") or "").replace("\\", "/").lower()
    if not _MODEL.match(model) or ".." in model:
        return None
    try:
        row = min(_MAX_ROW, max(0, int(raw.get("row") or 0)))
    except (TypeError, ValueError):
        row = 0
    return Wear(model=model, row=row, paint=item_paint.colors(raw.get("paint")),
                visible=raw.get("visible") is not False,
                **{k: str(raw.get(k) or "")[:300] for k in ("name", "icon", "key", "style")})


def load_all(raw: Any) -> List[Wear]:
    return [w for w in map(from_dict, raw or ()) if w is not None]


def shown(raw: Any) -> List[Wear]:
    """Что надето. Одна модель дважды - два меша в одном месте, берётся первая"""
    return list({w.model: w for w in reversed(load_all(raw)) if w.visible}.values())[::-1]
