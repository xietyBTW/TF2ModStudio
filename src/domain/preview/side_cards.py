"""
Карточки геометрии, которая не принадлежит самому предмету

Гирлянда поверх оружия, брелки на нём и косметика на руках от первого лица.
Стилей у них нет, в сборку предмета они не идут: их пишет свой шаг (decor_build,
baked_cards). Игровой оригинал лежит в `PreviewTextureState.decor_stock`, а не в
картах модели предмета: те пересобираются с каждой её загрузкой
"""

import copy
from typing import Callable, Dict, Iterable, Optional, Tuple

from src.domain.preview import part_specs
from src.shared.constants import Team

#: Гирлянда: `deco:<вид>/<материал>`
DECOR_PREFIX = 'deco:'
#: Материал косметики в модели рук (arm_wear.materials.names)
WEAR_PREFIX = 'tf2sg_arm_'
#: Материал брелка в модели оружия (charms.model.Charm.cards)
CHARM_PREFIX = 'tf2sg_charm_'


def is_decor(mat: Optional[str]) -> bool:
    """Любая из них"""
    return bool(mat) and str(mat).startswith((DECOR_PREFIX, WEAR_PREFIX, CHARM_PREFIX))


def is_garland(mat: Optional[str]) -> bool:
    return bool(mat) and str(mat).startswith(DECOR_PREFIX)


def is_wear(mat: Optional[str]) -> bool:
    return bool(mat) and str(mat).startswith(WEAR_PREFIX)


def is_charm(mat: Optional[str]) -> bool:
    return bool(mat) and str(mat).startswith(CHARM_PREFIX)


def is_baked(mat: Optional[str]) -> bool:
    """Материал того, что вшивается в модель предмета: пишет его baked_cards"""
    return is_wear(mat) or is_charm(mat)


def show(p, mine: Callable[[str], bool], cards: Iterable[str], red: dict, blu: dict) -> None:
    """Карточки одного владельца в PreviewSession `p`: гирлянда и брелки бывают на
    оружии вместе"""
    stock = p.textures.decor_stock
    p.decor_cards = [c for c in p.decor_cards if not mine(c)] + list(cards)
    p.textures.decor_stock = {
        side: {**{c: png for c, png in stock.get(side, {}).items() if not mine(c)}, **pictures}
        for side, pictures in ((Team.RED, red), (Team.BLU, blu))}


def pictures(p, cards: Iterable[str]) -> Dict[str, Dict[str, str]]:
    """{карточка: {команда: своя картинка}}. Общая лежит у обеих команд копией"""
    found = {card: {team: png for team in (Team.RED, Team.BLU) if (png := p.textures.laid(card, team))}
             for card in cards}
    return {card: own for card, own in found.items() if own}


def _stores(p) -> list:
    """Где лежат правки карточек, по их именам"""
    return [*p.textures.textures.values(), p.texture_maps, p.texture_overrides, p.part_textures, p.part_colors,
            p.part_bases, p.part_regions, p.part_cuts, p.vmt.texts, p.vmt.origs]


def edited(p, start: str) -> bool:
    """Есть ли правки у карточек, чьи имена начинаются со `start`"""
    return any(key.startswith(start) for store in _stores(p) for key in store)


def forget(p, mine: Callable[[str], bool], kept: Tuple[str, ...]) -> None:
    """Правки снятых вещей. `kept` - начала имён карточек тех, что остались"""
    for store in _stores(p):
        for key in [k for k in store if mine(k) and not k.startswith(kept)]:
            del store[key]


def copy_edits(p, start: str, to: str) -> None:
    """Правки карточек, чьи имена начинаются со `start`, - таким же с `to`"""
    for store in _stores(p):
        for key in [k for k in store if k.startswith(start)]:
            store[to + key[len(start):]] = copy.deepcopy(store[key])


def restock(p, mine: Callable[[str], bool], cards: Iterable[str], red: dict, blu: dict) -> None:
    """`show` вещей, у которых краска и стиль делают общую для команд командной и
    обратно, а мазки и правки лежат по командам"""
    t = p.textures
    show(p, mine, cards, red, blu)
    for card in red:
        if t.is_team_material(card) or t.force_team:
            _split(p, card)
        elif (part_specs.slot_key(card, blu=True) in p.part_bases
              or (card in t.textures.get(Team.RED, {})) != (card in t.textures.get(Team.BLU, {}))):
            _join(p, card)


def force_team(p, on: bool) -> None:
    """«Сделать командным» и его отмена у вшитого. Игровой синей у него нет, поэтому
    картинка сначала остаётся у обеих команд"""
    for card in filter(is_baked, p.decor_cards):
        if on:
            _split(p, card)
        elif not p.textures.is_team_material(card):
            _join(p, card)


def _strokes(p) -> tuple:
    return p.part_colors, p.part_textures, p.part_bases


def _split(p, card: str) -> None:
    """Команды правят порознь: склейка общей вещи лежит у обеих одна"""
    blue = part_specs.slot_key(card, blu=True)
    red, blu = (p.textures.textures.get(side, {}).get(card) for side in (Team.RED, Team.BLU))
    if card in p.part_bases and blue not in p.part_bases and red == blu:
        for store in _strokes(p):
            if card in store:
                store[blue] = copy.deepcopy(store[card])


def _join(p, card: str) -> None:
    """Снова одна на всех: остаётся красная, а нет её - синяя"""
    ours, theirs = (p.textures.textures.setdefault(side, {}) for side in (Team.RED, Team.BLU))
    first = card in ours or card in p.part_bases
    for store in _strokes(p):
        spare = store.pop(part_specs.slot_key(card, blu=True), None)
        if not first and spare is not None:
            store[card] = spare
    picture = (ours if first else theirs).get(card)
    if picture:
        ours[card] = theirs[card] = picture
