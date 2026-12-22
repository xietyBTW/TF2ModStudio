"""Модели, которые недавно вешали брелком: чтобы не искать ту же шапку заново

Фигур здесь нет: их три, и они всегда на первой вкладке
"""

from __future__ import annotations

from typing import Any, Dict, List

from src.config.app_config import AppConfig
from src.services.charms import library

RECENT = 6
RECENT_KEY = "charm_recent"


def items() -> List[Dict[str, str]]:
    """Недавние, последняя первой. Убранных из «Моих» нет: их убрали с глаз"""
    own = {e["model"]: e for e in library.entries()}
    found = []
    for item in _stored():
        if item["model"].startswith("own:"):
            entry = own.get(item["model"])
            if entry is None:
                continue
            item = {"model": entry["model"], "name": entry["name"], "icon": entry["thumb"]}
        found.append(item)
    return found


def remember(charm: Dict[str, Any]) -> None:
    """Модель повешенного брелка - первой в списке"""
    if charm.get("pendant") != "model" or not _known(charm.get("model")):
        return
    item = {"model": charm["model"], "name": charm.get("model_name") or "",
            "icon": charm.get("icon") or ""}
    was = _stored()
    now = [item, *(i for i in was if i["model"] != item["model"])][:RECENT]
    if now != was:
        AppConfig.set(RECENT_KEY, now)


def _known(model: Any) -> bool:
    return isinstance(model, str) and model.startswith(("game:", "weapon:", "own:"))


def _stored() -> List[Dict[str, str]]:
    """Список из конфига без мусора: файл настроек правят и руками"""
    raw = AppConfig.get(RECENT_KEY)
    return [{k: str(i.get(k) or "") for k in ("model", "name", "icon")}
            for i in (raw if isinstance(raw, list) else [])
            if isinstance(i, dict) and _known(i.get("model"))][:RECENT]
