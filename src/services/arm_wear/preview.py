"""Одетые руки для превью: копия разборки и картинки ткани

Одевание занимает секунды, а зависит только от моделей. Последние наборы
лежат готовыми: смена краски, команды или анимации мешей не трогает
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import Dict, Mapping, NamedTuple, Optional, Sequence, Tuple

from src.services import qc_skin_parser
from src.services.arm_wear import build, materials
from src.services.arm_wear.model import shown

_KEEP = 4
_lock = threading.Lock()
_ready: Dict[tuple, Tuple[Path, Dict[int, build.Worn]]] = {}


class Dressed(NamedTuple):
    directory: str                  # копия разборки рук, одетая
    red: Dict[str, str]             # {материал ткани: картинка}
    blue: Dict[str, str]
    hints: Dict[str, dict]          # как рисовать материалы

    @property
    def names(self) -> set:
        return set(self.red) | set(self.hints)


def dressed(arms_dir: str, weapon_key: str, tf2_class: str, wears_raw: Sequence[dict], reader,
            out_dir: str, own: Sequence[Mapping[str, str]] = ()) -> Optional[Dressed]:
    """None - одевать нечего. `out_dir` - куда класть картинки, `own` - см. materials.paint"""
    wears = shown(wears_raw)
    if not wears:
        return None
    directory, used = _geometry(arms_dir, weapon_key, tf2_class, tuple(w.model for w in wears), reader)
    if not used:
        return None
    qc = str(next(directory.glob("*.qc")))
    hands = materials.Look(reader, qc_skin_parser.parse_cdmaterials(qc))
    skins = materials.paint(used, wears, reader, hands, qc_skin_parser.parse_texturegroup_rows(qc), "tf2sg", own)
    return Dressed(str(directory), *materials.looks(materials.weave(used, wears, reader), skins, reader, out_dir))


def _geometry(arms_dir: str, weapon_key: str, tf2_class: str, models: Tuple[str, ...], reader):
    from src.shared.file_utils import make_preview_dir

    qc = next(Path(arms_dir).glob("*.qc"))
    # Разборка у двух видов своя, а модель одна: путь в ключ не входит
    key = qc.name, qc.stat().st_size, tf2_class, models
    # Обычный вид и вид от первого лица просят один набор разом: второй ждёт
    with _lock:
        found = _ready.get(key)
        if found is None or not found[0].is_dir():
            copy = Path(make_preview_dir("tf2sg_wear_", keep=_KEEP)) / "arms"
            shutil.copytree(arms_dir, copy, ignore=shutil.ignore_patterns("*_anims"))
            found = copy, build.dress(str(copy / qc.name), weapon_key, tf2_class, models, reader)
            for old in [k for k, (folder, _used) in _ready.items() if not folder.is_dir()]:
                del _ready[old]
            _ready[key] = found
        return found
