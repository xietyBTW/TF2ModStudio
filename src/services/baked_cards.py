"""Правки карточек того, что вшито в модель (косметика на руках, брелки): своя
картинка, VMT, карты, рельеф

Эти материалы лежат в своей папке, и общий конвейер предмета их не видит
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Mapping, NamedTuple, Optional, Set, Tuple

from src.domain.preview.side_cards import is_baked
from src.services.edited_vmt_service import EditedVMTService
from src.services.item_paint import unpainted
from src.services.part_materials import overlay_vmt
from src.services.vmt_spread import set_key
from src.shared.constants import Team

#: {карточка: {команда: своя картинка}}
Pictures = Mapping[str, Mapping[str, str]]


class Place(NamedTuple):
    out: Path               # папка материалов в моде
    folder: str             # она же для VMT
    root: Path              # корень мода
    misc_vpk: str
    textures_vpk: str


def split(pictures: Pictures) -> Set[str]:
    """Карточки, которым нужен свой синий материал, даже если в игре он один"""
    return {card for card, own in pictures.items() if own.get(Team.RED) != own.get(Team.BLU)}


def sides(card: str, blue: str, pictures: Pictures) -> List[Tuple[str, bool]]:
    """[(материал, своя ли на нём картинка)]: красный и, если он отдельный, синий"""
    own = pictures.get(card) or {}
    return [(card, bool(own.get(Team.RED))), (blue, bool(own.get(Team.BLU)))][:1 + (blue != card)]


def own_only(store: Optional[Mapping]) -> Dict:
    return {card: value for card, value in (store or {}).items() if is_baked(card)}


def edited(card: str, text: str, game: str) -> str:
    """VMT стороны с правкой человека. `game` - красный: правка у команд одна"""
    mine = EditedVMTService.get_text(card)
    return overlay_vmt(text, EditedVMTService.read_original_backup(card) or game, mine) if mine else text


def write(out: Path, pairs: List[Tuple[str, str]], vmts: Mapping[str, str], pictures: Pictures) -> None:
    """VMT игровых вещей с правками человека, под своей картинкой - без краски игры"""
    for card, blue in pairs:
        for name, pictured in sides(card, blue, pictures):
            if name in vmts:
                text = unpainted(vmts[name]) if pictured else vmts[name]
                (out / f"{name}.vmt").write_text(edited(card, text, vmts[card]), encoding="utf-8")


def finish(r, pairs: List[Tuple[str, str]], place: Place) -> None:
    """Поверх уже записанных VMT. `pairs` - (карточка, её синий материал)"""
    from src.services.build_context import MaterialSlots
    from src.services.texture_build import game_source, material_maps
    from src.services.texture_build.relief import Relief

    pictures = r.side_cards or {}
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
    from src.services.texture_build.panel_extras import render_extra_texture

    vmt = place.out / f"{name}.vmt"
    vmt.write_text(set_key(vmt.read_text(encoding="utf-8"), "$basetexture", f'"{place.folder}/{name}"'),
                   encoding="utf-8")
    size, fmt, flags, options = r.vtf_for(card)
    if not render_extra_texture(name, image, place.out, vmt, place.folder, size, fmt, flags, options):
        raise RuntimeError(f"Текстура материала {name} не собрана: {image}")
