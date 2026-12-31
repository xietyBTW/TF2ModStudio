"""Одетые руки для превью: копия разборки и картинки ткани

Одевание занимает секунды, а зависит только от моделей. Последние наборы
лежат готовыми: смена краски, команды или анимации мешей не трогает
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence, Set, Tuple

import numpy as np

from src.services import qc_skin_parser
from src.services.arm_bare.looks.classes import LOOKS
from src.services.arm_bare.sheet import Sheet
from src.services.arm_bare.skin import NAME, Bare
from src.services.arm_wear import build, materials, numbers
from src.services.arm_wear.model import Wear, shown
from src.services.arm_wear.skin_kit import Coat

#: Обычный вид и рука с часами - два набора на одну одежду
_KEEP = 8
_lock = threading.Lock()
_ready: Dict[tuple, Tuple[Path, build.Dressed]] = {}


class Dressed(NamedTuple):
    directory: str                  # копия разборки рук, одетая
    red: Dict[str, str]             # {материал ткани: картинка}
    blue: Dict[str, str]
    hints: Dict[str, dict]          # как рисовать материалы
    cards: Dict[str, str]           # {материал ткани: подпись карточки}
    vmts: Dict[str, str]            # {материал ткани: его VMT, красный}
    native: Dict[str, numbers.Native]
    bare: str                       # разборка голых рук
    coat: Optional[Coat] = None     # голая кожа

    def put_bare(self, folder: str, smds: Sequence[str], zup: bool) -> List[str]:
        """Голые руки рядом с одетыми (numbers), вернёт их материалы"""
        return numbers.put(folder, self.bare, smds, self.native, zup)

    @property
    def names(self) -> set:
        return set(self.red) | set(self.hints)


def dressed(arms_dir: str, weapon_key: str, tf2_class: str, wears_raw: Sequence[dict], reader,
            out_dir: str, own: Sequence[Mapping[str, str]] = (), view: Optional[build.View] = None) -> Optional[Dressed]:
    """None - одевать нечего. `out_dir` - куда класть картинки, `own` - см. materials.paint,
    `view` - руки не из модели рук (companions)"""
    wears = shown(wears_raw)
    if not wears:
        return None
    directory, (used, native, seen) = _geometry(arms_dir, weapon_key, tf2_class, tuple(w.model for w in wears), reader, view)
    if not used:
        return None
    qc = str(next(directory.glob("*.qc")))
    hands = materials.Look(reader, qc_skin_parser.parse_cdmaterials(qc))
    flat: Dict[str, tuple] = {}
    skins = materials.paint(used, wears, reader, hands, qc_skin_parser.parse_texturegroup_rows(qc), "tf2sg", own, flat)
    fabrics = materials.weave(used, wears, reader)
    texts = {**fabrics.vmts, **{name: text for name, (text, _picture) in skins.items()}}
    return Dressed(str(directory), *materials.looks(fabrics, skins, reader, out_dir), _labels(used, wears, seen),
                   {name: texts[name] for name in fabrics.red if name in texts}, native, arms_dir,
                   _coat(used, flat, tf2_class))


def room(arms_dir: str, weapon_key: str, tf2_class: str, wears_raw: Sequence[dict], reader) -> dict:
    """Где у рук в этих вещах видно голую кожу. Одетые так руки остаются готовыми"""
    models = tuple(w.model for w in shown(wears_raw))
    sheet = _sheet(_geometry(arms_dir, weapon_key, tf2_class, models, reader, None)[1].used)
    return dict(sheet.room) if sheet else {}


def _sheet(used: Mapping[int, build.Worn]) -> Optional[Sheet]:
    return next((s.sheet for worn in used.values() for s in worn.skins if isinstance(s, Bare)), None)


def _coat(used: Mapping[int, build.Worn], flat: Mapping[str, tuple], tf2_class: str) -> Optional[Coat]:
    sheet = _sheet(used)
    if sheet is None or NAME not in flat:
        return None
    red, blue = (np.asarray(flat[name][1]) for name in (NAME, f"{NAME}_blue"))
    return Coat(sheet, red, blue, tf2_class if tf2_class in LOOKS else "")


def _labels(used: Mapping[int, build.Worn], wears: Sequence[Wear], seen: Set[str]) -> Dict[str, str]:
    """Карточка зовётся вещью, а у нескольких материалов ещё и номером. Рисунок на
    коже бывает целиком закрыт другой вещью, тогда карточки у него нет"""
    out = {}
    for number, worn in used.items():
        own, name = [c for c in worn.cards(wears[number].model) if c in seen], wears[number].name
        out.update({card: name if len(own) == 1 else f"{name} {i}" for i, card in enumerate(own, 1)})
    return out


def _geometry(arms_dir: str, weapon_key: str, tf2_class: str, models: Tuple[str, ...], reader,
              view: Optional[build.View]):
    from src.shared.file_utils import make_preview_dir, touch_preview_dir

    qc = next(Path(arms_dir).glob("*.qc"))
    # Разборка у двух видов своя, а модель одна: путь в ключ не входит
    key = qc.name, qc.stat().st_size, tf2_class, models
    # Обычный вид и вид от первого лица просят один набор разом: второй ждёт
    with _lock:
        found = _ready.get(key)
        if found is None or not found[0].is_dir():
            copy = Path(make_preview_dir("tf2sg_wear_", keep=_KEEP)) / "arms"
            shutil.copytree(arms_dir, copy, ignore=shutil.ignore_patterns("*_anims"))
            found = copy, build.dress(str(copy / qc.name), weapon_key, tf2_class, models, reader, view=view)
            for old in [k for k, (folder, _used) in _ready.items() if not folder.is_dir()]:
                del _ready[old]
            _ready[key] = found
        touch_preview_dir(str(found[0].parent))
        return found
