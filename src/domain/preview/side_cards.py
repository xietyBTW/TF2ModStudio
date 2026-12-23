"""
Карточки геометрии, которая не принадлежит самому предмету

Гирлянда поверх оружия и косметика на руках от первого лица. Стилей у них нет,
в сборку предмета они не идут: их пишет свой шаг (decor_build, arm_wear.cards).
Игровой оригинал лежит в `PreviewTextureState.decor_stock`, а не в картах модели
предмета: те пересобираются с каждой её загрузкой
"""

import copy
from typing import Optional

from src.domain.preview import part_specs
from src.shared.constants import Team

#: Гирлянда: `deco:<вид>/<материал>`
DECOR_PREFIX = 'deco:'
#: Материал косметики в модели рук (arm_wear.materials.names)
WEAR_PREFIX = 'tf2sg_arm_'


def is_decor(mat: Optional[str]) -> bool:
    """Любая из них"""
    return bool(mat) and str(mat).startswith((DECOR_PREFIX, WEAR_PREFIX))


def is_garland(mat: Optional[str]) -> bool:
    return bool(mat) and str(mat).startswith(DECOR_PREFIX)


def is_wear(mat: Optional[str]) -> bool:
    return bool(mat) and str(mat).startswith(WEAR_PREFIX)


def restock(p, red: dict, blu: dict) -> None:
    """Игровые картинки вещей в PreviewSession `p`. Краска и стиль делают вещь,
    общую для команд, командной и обратно, а мазки и правки лежат по командам"""
    t = p.textures
    t.decor_stock = {Team.RED: dict(red), Team.BLU: dict(blu)} if red else {}
    ours, theirs = (t.textures.setdefault(side, {}) for side in (Team.RED, Team.BLU))
    strokes = p.part_colors, p.part_textures, p.part_bases
    for card in red:
        blue = part_specs.slot_key(card, blu=True)
        if t.is_team_material(card):
            # Склейка общей вещи лежит у обеих команд одна
            if card in p.part_bases and blue not in p.part_bases and ours.get(card) == theirs.get(card):
                for store in strokes:
                    if card in store:
                        store[blue] = copy.deepcopy(store[card])
        elif blue in p.part_bases or (card in ours) != (card in theirs):
            # Снова одна на всех: остаётся красная, а нет её - синяя
            first = card in ours or card in p.part_bases
            for store in strokes:
                spare = store.pop(blue, None)
                if not first and spare is not None:
                    store[card] = spare
            picture = (ours if first else theirs).get(card)
            if picture:
                ours[card] = theirs[card] = picture
