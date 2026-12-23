"""
Карточка своей модели «только форма»

Сборка сливает такую модель в один игровой материал
(smd_service.shape_material). Карточка у неё под именем этого же материала:
краска, что лежала на нём у игровой модели, остаётся на месте
"""

from __future__ import annotations

import os

from src.domain.preview.texture_state import SINGLE_TEX_KEY
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def _game_smd(host) -> tuple:
    """(основной SMD игровой модели, её QC) из кэша разборки"""
    from src.services import decompile_cache, smd_service

    key = host.preview.weapon_key
    qc = decompile_cache.find_cached_qc_for_weapon(key) if key else None
    smd = host.states.main_part() or (
        smd_service.find_reference_smd(os.path.dirname(qc), key) if qc else None)
    return smd, qc


def material(host) -> str:
    """Материал игровой модели, который достанется своей. '' - не разобрана"""
    from src.services import smd_service

    smd, qc = _game_smd(host)
    return smd_service.shape_material(smd, qc) if smd else ''


def adopt_old_work(host) -> None:
    """
    Работы прежних версий держали картинку такой модели на служебной карточке
    (оружие) или на первой карточке шапки: переносит её на нынешнюю
    """
    from src.domain.preview.material_cards import editable_material_cards
    from src.services import smd_mesh

    p, new = host.preview, material(host)
    names = list(smd_mesh.read(_game_smd(host)[0])) if new else []
    if len(names) < 2:
        return
    first = next((c.name for c in editable_material_cards(names)), '')
    old = SINGLE_TEX_KEY if p.part_models else first
    t = p.textures
    slots = [*t.textures.values(), *t.skin_overrides.values(), p.texture_maps, p.texture_overrides]
    if old == new or any(new in s for s in slots) or not any(old in s for s in slots):
        return
    with host._lock:
        for slot in slots:
            if old in slot:
                slot[new] = slot.pop(old)
        if old in p.custom_displaced:
            p.custom_displaced[new] = p.custom_displaced.pop(old)
        host.history.refresh(host.history.pos, host._edit_snapshot())
    logger.info(f"картинка своей модели: карточка {old} теперь {new}")
