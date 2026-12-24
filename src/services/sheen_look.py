"""
Что игра нарисует блеском Killstreak по тексту VMT - для 3D-превью

Формула прохода - weapon_sheen_pass_ps2x.fxc из Source SDK 2013, раскладка
маски и цвета купленного блеска - CProxyAnimatedWeaponSheen (c_tf_player.cpp):

  env   = кубмапа(отражение) x оттенок x 10
  цвет  = env x маска.rgb
  альфа = max(env) x маска.r
  на австралии ($sheenindex 1) всё ярче в 1.8 раза

Маска ложится по исходным вершинам модели, до поз и скелета, поэтому блеск не
ползёт по оружию, когда его двигают. Здесь путь без HDR: кубмапа и маска
читаются как sRGB. Рисует это js/viewer_sheen.js
"""

from __future__ import annotations

import re
from typing import Any, Callable, Dict, Optional

import numpy as np

from src.services import sheen_game_mask, sheen_palette, sheen_patterns, vmt_parse
from src.services.vmt_effects import MARK

#: Столько секунд между проходами без серии убийств
GAME_PAUSE = 5.0
AUSTRALIUM_GAIN = 1.8
ENV_SCALE = 10.0


def _linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


#: Отражение ровной кубмапы: одно и то же в любую сторону
FLAT_LEVEL = _linear(sheen_patterns.FLAT_GREY / 255)


def look_of(text: str, bounds: Optional[dict], bought: Optional[tuple] = None,
            australium: bool = False,
            packed: Optional[Callable[[str], bool]] = None) -> Optional[Dict[str, Any]]:
    """
    Блеск материала или None, когда игра его не нарисует

    `bounds` - vmt_effects.sheen_mask_params, `bought` - цвет купленного
    блеска 0…1 (None - не куплен): без него виден только блеск своего VMT.
    `packed` - лежит ли маска готовой в моде: узор в библиотеке могли сменить
    или удалить, а игра покажет то, что в моде.

    mask, cube - текстуры (cube None - ровная), drawn - маску рисует приложение, а
    не берут из мода или игры, gain - множитель после
    кубмапы, tint - оттенок или rainbow {period, peak}, layout - раскладка
    маски, pause - секунды между проходами
    """
    doc = vmt_parse.parse(text or "")
    streak = any(vmt_parse.blocks_named(doc.root, "AnimatedWeaponSheen"))
    mine = _own_effect(doc)
    if not (streak or doc.flag("$sheenpassenabled")) or (bought is None and mine is None):
        return None
    mask = doc.path("$sheenmapmask") or sheen_game_mask.TEXTURE
    short = "" if packed and packed(mask) else _short(mask)
    tint, rainbow = bought or (1.0, 1.0, 1.0), None
    if mine and not mine["game_tint"]:
        tint, rainbow = mine["tint"], mine["rainbow"]
        palette = sheen_patterns.palette_now(short) if short else None
        if palette:
            tint, short = sheen_palette.tint(palette, mine["bright"]), sheen_patterns.named_now(short, palette)
    layout = _layout(doc) if (mine and mine["layout"]) or not streak else bounds
    if not layout or not layout["scale_x"] or not layout["scale_y"]:
        return None
    cube = doc.path("$sheenmap") or sheen_patterns.STOCK_CUBE
    # На оружии с блеском индекс каждый кадр ставит прокси, на прочем - VMT
    bright = australium if streak else doc.number("$sheenindex", 0) == 1
    return {
        "mask": short or mask,
        "drawn": bool(short),
        "cube": None if sheen_patterns.is_flat_cube(cube) else cube,
        "gain": ENV_SCALE * (AUSTRALIUM_GAIN if bright else 1.0),
        "tint": [float(c) for c in tint],
        "rainbow": rainbow,
        "layout": {k: layout[k] for k in ("scale_x", "scale_y", "offset_x", "offset_y", "direction")},
        "pause": mine["pause"] if mine and mine["pause"] is not None else GAME_PAUSE,
        "own": mine is not None,
    }


def _own_effect(doc) -> Optional[dict]:
    """Блеск, поставленный редактором VMT (vmt_effects._sheen), None - его нет"""
    tint = doc.get(MARK + "sheen")
    if tint is None:
        return None
    channels = [float(x) for x in re.findall(r"[-+]?\d*\.?\d+(?:e[-+]?\d+)?", tint)][:3]
    rainbow = None
    for sine in vmt_parse.blocks_named(doc.root, "Sine"):
        if (sine.get("resultvar") or "").strip().lower() == MARK + "sheen[0]":
            rainbow = {"period": _number(sine.get("sineperiod"), 3.0) or 3.0,
                       "peak": _number(sine.get("sinemax"), 1.0)}
    return {"tint": tuple(channels) if len(channels) == 3 else (1.0, 1.0, 1.0), "rainbow": rainbow,
            "bright": doc.number(MARK + "sheenbright", 1.0), "game_tint": doc.get(MARK + "sheengame") is not None,
            "layout": doc.get(MARK + "sheenmx") is not None, "pause": doc.number(MARK + "sheenpause")}


def _number(raw: Optional[str], default: float) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _short(mask: str) -> str:
    """Имя маски конструктора без папки-обхода, пусто - маска не его"""
    at = mask.lower().find(sheen_patterns.PREFIX)
    short = mask[at:].lower() if at >= 0 else ""
    return short if sheen_patterns.parse_custom(short) or sheen_patterns.parse(short) else ""


def _layout(doc) -> dict:
    """Раскладка маски, записанная в самом VMT"""
    return {"scale_x": doc.number("$sheenmapmaskscalex", 1.0), "scale_y": doc.number("$sheenmapmaskscaley", 1.0),
            "offset_x": doc.number("$sheenmapmaskoffsetx", 0.0),
            "offset_y": doc.number("$sheenmapmaskoffsety", 0.0),
            "direction": int(doc.number("$sheenmapmaskdirection", 0))}


def _axes(layout: dict) -> tuple:
    """Оси точки вдоль и поперёк маски: направление выбирает вершинный шейдер
    weapon_sheen_pass"""
    return {1: (2, 0), 2: (1, 0)}.get(layout["direction"], (2, 1))


def depth(pos: np.ndarray, layout: dict) -> np.ndarray:
    """Глубина точек к тому, кто видит маску незеркальной, в долях её высоты"""
    across, up = _axes(layout)
    # Правая тройка: вдоль x вверх смотрит на зрителя
    sign = 1 if (across, up) == (2, 0) else -1
    return sign * pos[:, 3 - across - up] / layout["scale_y"]


def mask_uv(pos: np.ndarray, layout: dict) -> np.ndarray:
    """Место вершин в маске (n, 2) по их исходным точкам (n, 3), v сверху вниз"""
    across, up = _axes(layout)
    u = (pos[:, across] - layout["offset_x"]) / layout["scale_x"]
    v = 1 - (pos[:, up] - layout["offset_y"]) / layout["scale_y"]
    return np.stack([u, v], axis=1).astype(np.float32)
