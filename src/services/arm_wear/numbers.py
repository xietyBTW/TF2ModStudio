"""Номера треугольников рук под одеждой

Части модели выбирают по номерам треугольников голых рук: они не меняются, что
бы человек ни надел. В одетом меше часть рук убрана, а оставшееся мельче, поэтому
рядом с ним лежат голые руки и таблица «треугольник в кадре -> он же на голых»
"""

from __future__ import annotations

import functools
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Mapping, NamedTuple, Optional, Sequence

BARE_OBJ = "bare.obj"
_TABLE = "bare.json"


class Native(NamedTuple):
    """Что осталось от рук в одном SMD, треугольники по порядку"""
    given: List[str]                # материалы голого SMD
    origin: List[int]               # из какого его треугольника вышел каждый
    shown: List[str]                # материал в одетом: у рисунка он свой


class Bare(NamedTuple):
    obj: str
    numbers: Dict[str, List[int]]   # {материал рук: номера на голых}


def table(native: Mapping[str, Native], files: Sequence[str]) -> Dict[str, List[int]]:
    """`files` - имена SMD в том порядке, в каком из них собран OBJ"""
    out: Dict[str, List[int]] = defaultdict(list)
    before: Counter = Counter()
    for name in files:
        smd = native.get(name.lower())
        if smd is None:
            continue
        own = []
        for material in smd.given:
            own.append(before[material])
            before[material] += 1
        for origin, shown in zip(smd.origin, smd.shown):
            if smd.given[origin] == shown:
                out[shown].append(own[origin])
    return dict(out)


def put(folder: str, arms_dir: str, smds: Sequence[str], native: Mapping[str, Native], zup: bool) -> List[str]:
    """Кладёт в `folder` голые руки из разборки `arms_dir` такими, какими они
    были бы в кадре без одежды, и таблицу номеров к ним. Вернёт их материалы"""
    from src.data.viewmodel_anims import ARMS_PROP_MATERIALS
    from src.services import smd_pose
    from src.services.smd_to_obj_service import MeshPart, SmdToObjService

    files = [os.path.basename(p) for p in smds]
    main, *rest = [os.path.join(arms_dir, name) for name in files]
    qc = next(Path(arms_dir).glob("*.qc"), None)
    # Своим списком: рукав, целиком закрытый вещью, в одетом меше не найти
    shown = {m for m in SmdToObjService.scan_material_names([main, *rest]) if m.lower() not in ARMS_PROP_MATERIALS}
    skinning = SmdToObjService._skinning(main, smd_pose.find_pose_smd(str(qc)) if qc else None, False)
    _ok, names = SmdToObjService.convert_parts([MeshPart(main, tuple(rest), skinning, include_mats=shown)],
                                  os.path.join(folder, BARE_OBJ), source_zup=zup)
    Path(folder, _TABLE).write_text(json.dumps(table(native, files)), encoding="utf-8")
    return names


def beside(obj_path: str) -> Optional[Bare]:
    """Голые руки к одетым из `obj_path`. None - в кадре не одетые руки"""
    path = os.path.join(os.path.dirname(obj_path or ""), _TABLE)
    try:
        return _read(path, os.path.getmtime(path)) if obj_path else None
    except (OSError, ValueError):
        return None


@functools.lru_cache(maxsize=4)
def _read(path: str, _mtime: float) -> Bare:
    return Bare(os.path.join(os.path.dirname(path), BARE_OBJ), json.loads(Path(path).read_text(encoding="utf-8")))
