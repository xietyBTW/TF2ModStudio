"""Брелок так, как его выбрал человек: точка, подвес, подвеска, ручки

Геометрии и физики здесь нет: из этого описания их строит `rig.build`, одно
и то же для превью и для сборки. В работе брелок лежит словарём `to_dict`, а
картинки, карты и VMT его карточек - там же, где у карточек оружия
"""

from __future__ import annotations

import hashlib
import math
import re
import zlib
from dataclasses import asdict, dataclass, field, replace
from itertools import count
from typing import Any, Dict, List, Optional, Tuple

from src.domain.preview.side_cards import CHARM_PREFIX
from src.services import item_paint
from src.services.charms import hangers, pendants

#: Встроенные подвески; "model" - игровой предмет или свой файл (pendants.py)
PENDANTS = ("cube", "octa", "star", "model")
LENGTH_RANGE = (0.3, 20.0)
SIZE_RANGE = (0.1, 3.0)
OFFSET_RANGE = (-30.0, 30.0)
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_ID = re.compile(r"^[0-9a-f]{6}$")
_NAME = re.compile(r"[^a-z0-9_]+")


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
    #: Свои картинки подвески-модели, пока им не нашлось карточек: материал -> файл
    textures: Dict[str, str] = field(default_factory=dict)
    paint: Tuple[str, ...] = ()             # краска шапки (RED, BLU), пусто - родной цвет
    visible: bool = True                    # скрытый не виден и в мод не идёт
    id: str = ""                            # по нему зовутся карточки: место в списке меняется

    @property
    def hanger_card(self) -> str:
        return f"{CHARM_PREFIX}{self.id}_hanger"

    def pendant_card(self, material: str = "") -> str:
        """Карточка материала подвески-модели, пусто - фигуры. Она же имя материала
        в модели оружия, а studiomdl понимает не всякое. От хвоста карточки даёт её же.
        На _blue кончаются только синие двойники (rig.build)"""
        name = _NAME.sub("_", material.lower())
        if name != material or len(name) > 41 or name.endswith("_blue"):
            name = f"{name[:32]}_{zlib.crc32(material.encode()):08x}"
        return self._pendant + name

    @property
    def _pendant(self) -> str:
        look = f"m{zlib.crc32(self.model.lower().encode()):08x}_" if self.pendant == "model" else self.pendant
        return f"{CHARM_PREFIX}{self.id}_{look}"

    @property
    def cards(self) -> Tuple[str, str]:
        """Начала имён всех его карточек"""
        return self.hanger_card, self._pendant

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
        id=raw["id"] if isinstance(raw.get("id"), str) and _ID.match(raw["id"]) else "",
    )


def load_all(raw: Any) -> List[Charm]:
    """Брелки работы. Без номера бывают новые и из работ до карточек, им он выдаётся
    один и тот же: отмена возвращает такую работу ещё раз"""
    found = [c for c in map(from_dict, raw or ()) if c is not None]
    taken, seen, out = {c.id for c in found}, set(), []
    for c in found:
        if not c.id or c.id in seen:
            fresh = (hashlib.sha1(repr((k, c.anchor, c.model)).encode()).hexdigest()[:6] for k in count())
            c = replace(c, id=next(i for i in fresh if i not in taken))
            taken.add(c.id)
        seen.add(c.id)
        out.append(c)
    return out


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
