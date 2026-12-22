"""Брелок так, как его выбрал человек: точка, подвес, подвеска, ручки

Геометрии и физики здесь нет: из этого описания их строит `rig.build`, одно
и то же для превью и для сборки. В работе брелок лежит словарём `to_dict`
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from src.services import item_paint
from src.services.charms import hangers, pendants

#: Встроенные подвески; "model" - игровой предмет или свой файл (pendants.py)
PENDANTS = ("cube", "octa", "star", "model")
LENGTH_RANGE = (0.3, 20.0)
SIZE_RANGE = (0.1, 3.0)
OFFSET_RANGE = (-30.0, 30.0)
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True)
class Charm:
    anchor: Tuple[float, float, float]      # в осях модели, как в её SMD
    hanger: str = "chain"
    length: float = 3.0
    pendant: str = "cube"
    size: float = 0.45
    hanger_color: str = "#b8b8b8"
    pendant_color: str = "#d8a848"
    weight: float = 0.8
    liveliness: float = 0.4
    settle: float = 0.9
    swing: Optional[float] = None           # None - размах вида подвеса
    model: str = ""                         # источник подвески-модели (pendants.py)
    model_name: str = ""                    # как её назвать в списке
    icon: str = ""                          # ключ иконки игрового предмета для списка
    detail: int = 800                       # треугольников подвески-модели, не больше
    #: Гизмо: сдвиг подвески от точки под цепочкой и её поворот (x, y, z, w)
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    rot: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    #: Свои картинки подвески-модели: материал модели -> файл
    textures: Dict[str, str] = field(default_factory=dict)
    paint: Tuple[str, ...] = ()             # краска шапки (RED, BLU), пусто - родной цвет
    visible: bool = True                    # скрытый не виден и в мод не идёт

    def to_dict(self) -> dict:
        out = asdict(self)
        out["anchor"], out["paint"] = list(self.anchor), list(self.paint)
        return out


def from_dict(raw: Any) -> Optional[Charm]:
    """Брелок из работы; всё, что вне допустимого, приводится к краю"""
    if not isinstance(raw, dict):
        return None
    try:
        anchor = tuple(float(v) for v in raw["anchor"])
    except (KeyError, TypeError, ValueError):
        return None
    if len(anchor) != 3 or not all(math.isfinite(v) for v in anchor):
        return None
    base = Charm(anchor)
    model = raw.get("model") if isinstance(raw.get("model"), str) else ""
    pendant = _pick(raw.get("pendant"), PENDANTS, base.pendant)
    if pendant == "model" and not model.startswith(("game:", "weapon:", "file:", "own:")):
        pendant, model = base.pendant, ""
    swing = raw.get("swing")
    return Charm(
        anchor=anchor,
        hanger=_pick(raw.get("hanger"), hangers.KINDS, base.hanger),
        length=_clamp(raw.get("length"), LENGTH_RANGE, base.length),
        pendant=pendant,
        size=_clamp(raw.get("size"), SIZE_RANGE, base.size),
        hanger_color=_color(raw.get("hanger_color"), base.hanger_color),
        pendant_color=_color(raw.get("pendant_color"), base.pendant_color),
        weight=_clamp(raw.get("weight"), (0.0, 1.0), base.weight),
        liveliness=_clamp(raw.get("liveliness"), (0.0, 1.0), base.liveliness),
        settle=_clamp(raw.get("settle"), (0.0, 1.0), base.settle),
        swing=None if swing is None else _clamp(swing, (0.0, 1.0), 0.4),
        model=model,
        model_name=str(raw.get("model_name") or "")[:120] if model else "",
        icon=str(raw.get("icon") or "")[:300] if model else "",
        detail=int(_clamp(raw.get("detail"), pendants.DETAIL_RANGE, base.detail)),
        offset=tuple(_clamp(v, OFFSET_RANGE, 0.0) for v in _numbers(raw.get("offset"), 3, base.offset)),
        rot=_quat(raw.get("rot")),
        textures=_textures(raw.get("textures")) if model else {},
        paint=item_paint.colors(raw.get("paint")) if model.startswith("game:") else (),
        visible=raw.get("visible") is not False,
    )


def load_all(raw: Any) -> List[Charm]:
    return [c for c in map(from_dict, raw or ()) if c is not None]


def _textures(raw: Any) -> Dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {str(m): p for m, p in raw.items() if isinstance(p, str) and p}


def _pick(value: Any, allowed, default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _clamp(value: Any, span: Tuple[float, float], default: float) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return default
    return min(span[1], max(span[0], value))


def _numbers(value: Any, n: int, default: tuple) -> tuple:
    if not isinstance(value, (list, tuple)) or len(value) != n:
        return default
    try:
        out = tuple(float(v) for v in value)
    except (TypeError, ValueError):
        return default
    return out if all(math.isfinite(v) for v in out) else default


def _quat(value: Any) -> Tuple[float, float, float, float]:
    q = _numbers(value, 4, (0.0, 0.0, 0.0, 1.0))
    norm = math.sqrt(sum(v * v for v in q))
    return tuple(v / norm for v in q) if norm > 1e-6 else (0.0, 0.0, 0.0, 1.0)


def _color(value: Any, default: str) -> str:
    return value.lower() if isinstance(value, str) and _HEX.match(value) else default
