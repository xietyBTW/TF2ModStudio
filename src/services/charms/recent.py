"""Недавние брелки с моделью: их вешают на другое оружие такими же

Помнится весь вид, кроме точки на оружии. Фигур здесь нет: их три, и они
всегда на первой вкладке
"""

from __future__ import annotations

import os
from typing import Any, Dict, List

from src.config.app_config import AppConfig
from src.services.charms import library, model

RECENT = 6
RECENT_KEY = "charm_recent"
#: Относится к месту на оружии, а не к виду брелка
_PLACE = ("anchor", "visible", "id")


def items() -> List[Dict[str, Any]]:
    """Недавние, последний первым. Убранных из «Моих» нет: их убрали с глаз"""
    own = {e["model"]: e for e in library.entries()}
    found = []
    for item in _stored():
        if item["model"].startswith("own:"):
            entry = own.get(item["model"])
            if entry is None:
                continue
            item = {**item, "model_name": entry["name"], "icon": entry["thumb"]}
        # Картинка лежит в работе другого оружия, а работу могли удалить
        item["textures"] = {m: p for m, p in item["textures"].items() if os.path.isfile(p)}
        found.append(item)
    return found


def remember(charm: Dict[str, Any]) -> None:
    """Вид повешенного или поправленного брелка - первым в списке"""
    now = _look(charm)
    if now is None:
        return
    was = _stored()
    fresh = [now, *(i for i in was if i["model"] != now["model"])][:RECENT]
    if fresh != was:
        AppConfig.set(RECENT_KEY, fresh)


def _look(raw: Any) -> Dict[str, Any] | None:
    """Вид без мусора: файл настроек правят и руками"""
    if not isinstance(raw, dict):
        return None
    # Записи до появления вида: только model, name и icon
    charm = model.from_dict({"pendant": "model", "model_name": raw.get("name"), "size": 1.6,
                             **raw, "anchor": (0, 0, 0)})
    if charm is None or not charm.model.startswith(("game:", "weapon:", "own:")):
        return None
    return {k: v for k, v in charm.to_dict().items() if k not in _PLACE}


def _stored() -> List[Dict[str, Any]]:
    raw = AppConfig.get(RECENT_KEY)
    looks = [_look(i) for i in (raw if isinstance(raw, list) else [])]
    return [i for i in looks if i][:RECENT]
