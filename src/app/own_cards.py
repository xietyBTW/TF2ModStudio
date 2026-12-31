"""
Правки карточек своей модели, которую убрали или сменили другой

Картинки, карты и VMT лежат по имени материала. Материала в модели больше нет -
нет и карточки, а сборка положила бы их в мод лишними файлами
"""

from __future__ import annotations

from typing import Iterable, Optional, Set

from src.app import shape_card
from src.domain.preview.material_cards import editable_material_cards
from src.domain.preview.texture_state import SINGLE_TEX_KEY


def covered(host) -> Set[str]:
    """Материалы игрового меша, вместо которого стоит своя модель. Их картинки
    ждут на карточках возврата игровой модели, а в мод не идут"""
    from src.services.smd_service import SMDService

    p = host.preview
    smd = shape_card.game_smd(host)[0] if p.custom_smd_path and p.custom_keep_materials else None
    return set(SMDService.ordered_unique_materials(smd)) - set(p.custom_mesh_materials) if smd else set()


def drop_stale(host, left: Optional[Iterable[str]] = None) -> None:
    """
    ПОД ЗАМКОМ, пока своя модель ещё в состоянии: снимает правки её карточек,
    которых не будет у следующей. `left` - материалы следующей своей модели,
    None - возвращается игровая
    """
    from src.services.mdl_mesh import qc_materials

    p = host.preview
    qc = shape_card.game_smd(host)[1]
    if not p.custom_keep_materials or not (qc or left):
        return
    names = qc_materials(qc) if left is None else list(left)
    cards = {c.name for c in editable_material_cards(names)}
    if left is None and len(cards) < 2:
        cards = {SINGLE_TEX_KEY}
    if left is None:
        host.materials.drop_made_blue()
    own = [m for m in p.textures.material_names if m not in p.textures.part_cards]
    p.drop_part_cards([m for m in own if m not in cards])
    kept = {n.lower() for n in names}
    styles = [p.style_suffix(int(row)) for row in {*p.skin_chosen, *p.textures.skin_overrides} if row]
    for card in own:
        if card.lower() in kept:
            continue
        p.textures.blu_like_red.discard(card)
        for name in (card, f'{card}_blue', *(f'{card}_{style}' for style in styles)):
            p.vmt.texts.pop(name, None)
            p.vmt.origs.pop(name, None)
