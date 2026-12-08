"""
Строки скина у косметики: чем предмет на общей модели отличается от соседей

У стиля шапки бывает не своя модель, а своя строка таблицы скинов: галстук в
горошек и в полоску - одна геометрия. А несколько предметов делят одну модель
и берут каждый свою строку: бронзовый значок «Наёмник» - строка 2 модели, где
строка 0 - золотой. В QC об этом ничего нет, знает только items_game
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from src.data.item_skin_styles import _blocks, _own_skin_block

_SKIN = re.compile(r'"skin"\s+"(\d+)"')
_STYLE_SKIN = re.compile(r'"skin(?:_red)?"\s+"(\d+)"')
_NAME = re.compile(r'"name"\s+"([^"]+)"')
_SKIN_OVERRIDE = re.compile(r'"player_skin_override"')


def fields(game, block: str, localization: Dict[str, str]) -> dict:
    """Поля HatItem про скины: skin, skin_styles, class_bodygroups, zombie"""
    visuals = game.inherited_block(block, "visuals") or ""
    skin = (_SKIN.search(_own_skin_block(visuals))
            or _SKIN.search(game.inherited_block(block, "visuals_red") or ""))
    return {
        "skin": int(skin.group(1)) if skin else 0,
        "skin_styles": _styles(visuals, localization),
        # Часть модели по классу носящего: на значке - эмблема его класса
        "class_bodygroups": '"use_per_class_bodygroups"' in game.merged_block(block, "visuals"),
        # Проклятая душа: игра переодевает и самого игрока в зомби
        "zombie": bool(_SKIN_OVERRIDE.search(game.merged_block(block, "attributes"))),
    }


def _styles(visuals: str, localization: Dict[str, str]) -> List[list]:
    """[[имя, строка]] стилей, которые отличаются строкой скина

    Модели стилей переключает своя полоса, у стилей с одной и той же строкой
    (каска есть или нет) текстура общая. У «ДетКепи» есть и то и другое: две
    модели, и у каждой обычная строка и клоунская
    """
    found: List[list] = []
    for name, body in _blocks(visuals):
        if name.lower() != "styles":
            continue
        for index, style in _blocks(body):
            row = _STYLE_SKIN.search(style)
            token = _NAME.search(style)
            key = (token.group(1) if token else '').lstrip('#')
            title = localization.get(key) or localization.get(key.lower()) or f"Style {index}"
            number = int(row.group(1)) if row else 0
            same = next((f for f in found if f[1] == number), None)
            if same is None:
                found.append([title, number])
            elif '"model_player' in style:
                # Та же строка у другой модели: в игре это свой стиль
                same[0] += f", {title}"
    return found if len(found) > 1 else []


def skin_info(info: dict, item, name: str = '') -> dict:
    """
    Стили скина предмета поверх разбора QC (SkinDetectWorker)

    base - что за строка 0: имя стиля, '' - обычная, None - строка чужого
    предмета и кнопки у неё нет
    """
    rows = info.get('rows') or []
    known = [(str(t), int(r)) for t, r in (getattr(item, 'skin_styles', None) or ())
             if int(r) < len(rows)]
    own = int(getattr(item, 'skin', 0) or 0)
    if own and own < len(rows) and all(r != own for _t, r in known):
        return {**info, 'styles': [(name or getattr(item, 'name', ''), own)], 'base': None}
    if not known:
        return info
    base = next((t for t, r in known if r == 0), None)
    return {**info, 'styles': [(t, r) for t, r in known if r], 'base': base}


def start_row(item) -> int:
    """Строка, на которой открыть предмет: своя, иначе первого стиля - у части
    предметов он начинается не с нуля (Duck Journal)"""
    styles = getattr(item, 'skin_styles', None) or ()
    return int(getattr(item, 'skin', 0) or 0) or (int(styles[0][1]) if styles else 0)


def style_rows(item) -> List[int]:
    """Строки, чьи игровые текстуры нужны карточкам стилей"""
    rows = {int(r) for _t, r in (getattr(item, 'skin_styles', None) or ())}
    return sorted((rows | {int(getattr(item, 'skin', 0) or 0)}) - {0})


def zombie_row(rows: List[List[str]]) -> Optional[List[str]]:
    """Строка скина персонажа, в которую игру переодевает проклятая душа (RED):
    первая, где зомби, но не под убером"""
    return next((row for row in rows
                 if row and 'zombie' in row[0].lower() and 'invun' not in row[0].lower()), None)
