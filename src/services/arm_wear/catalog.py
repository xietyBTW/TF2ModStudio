"""Какая косметика закрывает руки класса

В items_game об этом ничего нет, поэтому смотрятся сами модели: сначала кости
MDL (быстро), у подошедших - сколько треугольников лежит на предплечье и кисти.
Ответ запоминается на диске до обновления игры
"""

from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.services.arm_wear import garment
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

_VERSION = 1
#: Плечо от первого лица почти не видно: вещь должна доставать до предплечья
_SHOWN = ("bip_lowerarm_", "bip_hand_", "hlp_forearm_", "bip_thumb_", "bip_index_",
          "bip_middle_", "bip_ring_", "bip_pinky_", "bip_wrist_", "prp_wrist")
_MIN_TRIANGLES = 6
_lock = threading.Lock()
_memory: Dict[tuple, List[dict]] = {}


def items(tf2_class: str, tf2_root: str, misc_vpk: str, lang: str = "en") -> List[Dict[str, Any]]:
    """[{key, name, en, icon, styles: [{name, model, row, paint}]}] по имени предмета"""
    from src.data.hats_parser import parse_hats

    worn = {h.mdl_path: h for h in reversed(parse_hats(tf2_root, lang))}
    english = {h.defindex: h.name for h in parse_hats(tf2_root, "en")} if lang != "en" else {}
    out = []
    for key, styles in _covering(tf2_class, tf2_root, misc_vpk):
        hat = worn.get(key)
        if hat is None:
            continue
        names = dict(enumerate(_looks(hat, tf2_class)))
        shown = [{"name": names[i][0], "model": names[i][1], "row": names[i][2], "paint": paint}
                 for i, paint in styles if i in names]
        if shown:
            out.append({"key": key, "name": hat.name, "en": english.get(hat.defindex, ""),
                        "icon": hat.icon, "styles": shown})
    return sorted(out, key=lambda row: row["name"].lower())


def classes(key: str, tf2_root: str, misc_vpk: str) -> List[str]:
    """На руки каких классов ложится шапка каталога"""
    from src.data.hats_parser import parse_hats
    from src.data.viewmodel_anims import CLASS_MODEL_STEM
    from src.services.game_vpk_reader import GameVpkReader

    hat = next((h for h in parse_hats(tf2_root, "en") if h.mdl_path == key), None)
    if hat is None or hat.is_medal or hat.zombie:
        return []
    with GameVpkReader([misc_vpk]) as reader:
        return [c for c in CLASS_MODEL_STEM
                if any(covers(reader, model) is not None for _name, model, _row in _looks(hat, c))]


def _looks(hat, tf2_class: str) -> List[Tuple[str, str, int]]:
    """Все виды предмета на этом классе: (имя стиля, MDL, строка скина)"""
    if hat.classes and tf2_class not in [c.lower() for c in hat.classes]:
        return []
    models = [("", dict(hat.per_class_models or {}))]
    if hat.styles:
        models = [(s["name"], dict(s.get("per_class_models") or {})) for s in hat.styles]
    rows = [(str(n), int(r)) for n, r in hat.skin_styles or ()] or [("", int(hat.skin or 0))]
    out = []
    for style, by_class in models:
        path = (by_class.get(tf2_class) or hat.mdl_path or "").replace("\\", "/").lower()
        if not path or "%s" in path:
            continue
        for skin, row in rows:
            out.append((", ".join(filter(None, (style, skin))), path, row))
    return list(dict.fromkeys(out))


def _covering(tf2_class: str, tf2_root: str, misc_vpk: str) -> Sequence[Tuple[str, list]]:
    """[(ключ шапки, [[номер вида, красится ли]])] с диска или свежим просмотром"""
    from src.shared.paths import data_dir

    stamp = [_VERSION, *_stamp(misc_vpk), *_stamp(os.path.join(
        tf2_root, "tf", "scripts", "items", "items_game.txt"))]
    with _lock:
        known = _memory.get((tf2_class, *stamp))
        if known is not None:
            return known
        path = data_dir() / "cache" / "arm_wear" / f"{tf2_class}.json"
        found = _load(path, stamp)
        if found is None:
            found = _scan(tf2_class, tf2_root, misc_vpk)
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"stamp": stamp, "items": found}), encoding="utf-8")
            except OSError as e:
                logger.warning(f"[руки] список косметики не записан: {e}")
        _memory[(tf2_class, *stamp)] = found
        return found


def _stamp(path: str) -> Tuple[int, int]:
    try:
        info = os.stat(path)
    except OSError:
        return 0, 0
    return int(info.st_mtime), info.st_size


def _load(path, stamp: list) -> Optional[list]:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        return saved["items"] if saved.get("stamp") == stamp else None
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def _scan(tf2_class: str, tf2_root: str, misc_vpk: str) -> list:
    from src.data.hats_parser import parse_hats
    from src.services.game_vpk_reader import GameVpkReader

    seen: Dict[str, Optional[bool]] = {}
    done = set()
    out = []
    with GameVpkReader([misc_vpk]) as reader:
        for hat in parse_hats(tf2_root, "en"):
            # Медали носят на груди. Проклятая душа переодевает всего
            # персонажа, и одного рукава от неё мало
            if hat.is_medal or hat.zombie or hat.mdl_path in done:
                continue
            done.add(hat.mdl_path)
            styles = []
            for i, (_name, model, _row) in enumerate(_looks(hat, tf2_class)):
                if model not in seen:
                    seen[model] = covers(reader, model)
                if seen[model] is not None:
                    styles.append([i, seen[model]])
            if styles:
                out.append([hat.mdl_path, styles])
    logger.info(f"[руки] {tf2_class}: косметики на руках {len(out)}, моделей просмотрено {len(seen)}")
    return out


def covers(reader, model: str) -> Optional[bool]:
    """None - рук не касается, иначе красится ли то, что на них лежит"""
    raw = reader.read(model)
    try:
        bones = garment.bones(raw) if raw else ()
        if not any(b.used and _on_show(b.name) for b in bones):
            return None
        cloth = garment.read(reader, model)
    except (garment.GarmentError, ValueError, IndexError, ArithmeticError) as e:
        logger.warning(f"[руки] {model}: {e}")
        return None
    except Exception:  # noqa: BLE001 - одна битая модель не должна прятать остальные
        logger.exception(f"[руки] {model}")
        return None
    shown = [_on_show(b.name) for b in cloth.bones]
    weight = (cloth.weight * [[shown[b] for b in corner] for corner in cloth.bone]).sum(1)
    tris = (weight.reshape(-1, 3) >= 0.5).all(1)
    if tris.sum() < _MIN_TRIANGLES:
        return None
    return _paintable(reader, cloth, {cloth.materials[m] for m in cloth.material[tris]})


def _on_show(bone: str) -> bool:
    return bone.lower().startswith(_SHOWN)


def _paintable(reader, cloth: garment.Garment, used) -> bool:
    from src.services import item_paint
    from src.services.arm_wear import materials
    from src.services.material_resolver import MaterialResolver

    resolver = MaterialResolver(reader, "")
    return any(item_paint.paintable(materials.source_vmt(resolver, reader, cloth, name))
               for name in used)
