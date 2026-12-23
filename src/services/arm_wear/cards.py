"""Правки карточек вещей в моде: своя картинка, VMT, карты, рельеф

Материалы вещей лежат в своей папке, и общий конвейер рук их не видит
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Mapping, NamedTuple, Optional, Set, Tuple

from src.domain.preview.side_cards import is_wear
from src.services.edited_vmt_service import EditedVMTService
from src.services.part_materials import overlay_vmt
from src.services.vmt_spread import set_key
from src.shared.constants import Team

#: {карточка: {команда: своя картинка}}
Pictures = Mapping[str, Mapping[str, str]]


class Place(NamedTuple):
    out: Path               # папка материалов вещей в моде
    folder: str             # она же для VMT
    root: Path              # корень мода
    misc_vpk: str
    textures_vpk: str


def split(pictures: Pictures) -> Set[str]:
    """Карточки, которым нужен свой синий материал, даже если в игре он один"""
    return {card for card, own in pictures.items() if own.get(Team.RED) != own.get(Team.BLU)}


def own_only(store: Optional[Mapping]) -> Dict:
    return {card: value for card, value in (store or {}).items() if is_wear(card)}


def edited(card: str, text: str, game: str) -> str:
    """VMT стороны с правкой человека. `game` - красный: правка у команд одна"""
    mine = EditedVMTService.get_text(card)
    return overlay_vmt(text, EditedVMTService.read_original_backup(card) or game, mine) if mine else text


def finish(r, pairs: List[Tuple[str, str]], place: Place) -> None:
    """Поверх уже записанных VMT. `pairs` - (карточка, её синий материал)"""
    from src.services.build_context import MaterialSlots
    from src.services.texture_build import game_source, material_maps
    from src.services.texture_build.relief import Relief

    pictures = r.arm_cards or {}
    blues = dict(pairs)
    for card, blue in pairs:
        own = pictures.get(card) or {}
        for name, team in [(card, Team.RED), (blue, Team.BLU)][:1 + (blue != card)]:
            if own.get(team):
                _picture(r, card, name, own[team], place)

    def blue_vmt(card: str) -> Optional[Path]:
        return None if blues[card] == card else place.out / f"{blues[card]}.vmt"

    slots = MaterialSlots(place.out, place.out / "none.vmt", place.folder,
                          tf2_textures_vpk=place.textures_vpk, tf2_misc_vpk=place.misc_vpk)
    here = {card: sides for card, sides in own_only(r.relief).items() if card in blues}
    Relief(here, "", slots, r.vtf_for, True, str, blue_vmt).apply()
    unlit = material_maps.build_material_maps(
        {card: maps for card, maps in own_only(r.material_maps).items() if card in blues},
        place.out, "", slots.vmt_path, place.folder, r.size,
        panel_extra_textures={card: own.get(Team.RED) for card, own in pictures.items()},
        read_texture=game_source.texture_reader(place.root, [place.textures_vpk, place.misc_vpk]),
        blue_of={card: blue for card, blue in pairs if blue != card})
    if unlit:
        from src.services import build_notes
        build_notes.warn(f"Карты не добавлены, этот материал игра рисует без света: {', '.join(unlit)}")


def _picture(r, card: str, name: str, image: str, place: Place) -> None:
    from src.services import vmt_tint
    from src.services.texture_build.panel_extras import render_extra_texture
    from src.services.vmt_service import VMTService

    vmt = place.out / f"{name}.vmt"
    # Картинку человек видит как есть, краска игры легла бы на неё целиком
    if vmt_tint.parse_tint(vmt.read_text(encoding="utf-8")):
        VMTService.remove_paint_proxies(str(vmt))
    vmt.write_text(set_key(vmt.read_text(encoding="utf-8"), "$basetexture", f'"{place.folder}/{name}"'),
                   encoding="utf-8")
    size, fmt, flags, options = r.vtf_for(card)
    if not render_extra_texture(name, image, place.out, vmt, place.folder, size, fmt, flags, options):
        raise RuntimeError(f"Текстура материала {name} не собрана: {image}")
