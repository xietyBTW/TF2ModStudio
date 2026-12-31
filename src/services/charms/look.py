"""VMT материалов брелка

Подвес, фигуры и свои модели берут VMT оружия, на котором висят: свои у них только
картинка и цвет. Игровой предмет остаётся собой и перенимает то, что игра делает с
оружием целиком: блеск киллстрика, свечение крита и невидимость
"""

from __future__ import annotations

from typing import Callable, Tuple

from src.services import item_paint, vmt_parse
from src.services import vmt_effects as fx
from src.services.part_materials import without_uv_maps
from src.services.vmt_spread import drop_key, set_key

#: Без маски блик ложится на весь брелок, и сильный заливает его белым
_BOOST = 3.0
#: Верёвка не блестит, каким бы ни было оружие
_CORD = {"$phongexponent": "6", "$phongboost": "0.3", "$rimlight": "0"}
#: Когда VMT оружия не нашёлся
_PLAIN = '''"VertexLitGeneric"
{
	"$basetexture" ""
	"$bumpmap" "models/player/shared/shared_normal"
	"$lightwarptexture" "models/lightwarps/weapon_lightwarp"
	"$phong" "1"
	"$phongexponent" "30"
	"$phongboost" "3"
	"$phongfresnelranges" "[.3 1 8]"
	"$rimlight" "1"
	"$rimlightexponent" "4"
	"$rimlightboost" "1"
}
'''


def weapon_texts(mode: str, weapon_key: str, tf2_root: str, leader: str = "") -> Tuple[str, str]:
    """VMT главного материала оружия: (с правкой человека, игровой). `leader` - под
    каким именем лежит правка, если не под игровым"""
    from src.services import vmt_source_service as source
    from src.services.edited_vmt_service import EditedVMTService

    name = source.main_material(weapon_key) or weapon_key
    game = source.original_content(mode, weapon_key, tf2_root, name) or ""
    return EditedVMTService.get_text(leader or name) or game, game


def vmt(rig, name: str, weapon: str, base: str, pictured: bool = False) -> str:
    """VMT материала `name` из Rig до правок человека. `pictured` - картинка на нём
    своя, а не игровая"""
    found = rig.models.get(name)
    text = (borrow(item_paint.unpainted(found.vmt) if pictured else found.vmt, weapon)
            if found is not None and found.vmt
            else own(weapon, base, rig.materials.get(name, ("metal",))[0]))
    # Раскраска War Paint сделана по развёртке оружия
    return _without(text, lambda name, _chunk: name == "weaponskin")


def own(weapon: str, base: str, finish: str = "metal") -> str:
    """VMT материала, которому своего взять неоткуда. `base` - его текстура"""
    text = without_uv_maps(weapon) if weapon else _PLAIN
    had = vmt_parse.parse(weapon or _PLAIN).root.params
    # Оба читают маску из текстур оружия, без неё светился бы и отражал весь брелок
    if "selfillum" in had and "selfillumfresnel" not in had:
        text = drop_key(text, "$selfillum")
    text = item_paint.white(text)       # краска оружия на брелок не переходит
    if {"envmapmask", "normalmapalphaenvmapmask"} & had.keys() or finish == "cord":
        text = drop_key(text, "$envmap")
    if _number(had.get("phongboost")) > _BOOST:
        text = set_key(text, "$phongboost", f'"{_BOOST:g}"')
    if finish == "cord":
        for key, value in _CORD.items():
            text = set_key(text, key, f'"{value}"')
    return set_key(text, "$basetexture", f'"{base}"')


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def borrow(item: str, weapon: str) -> str:
    """VMT игрового предмета с тем, что на оружии рисует игра"""
    if not weapon or vmt_parse.parse(item).shader.lower() != "vertexlitgeneric":
        return item
    def ours(text: str, *start: str) -> str:
        for key, value in vmt_parse.parse(weapon).root.params.items():
            if key.startswith(start):
                text = fx._set_key(text, f"${key}", value)
        return text

    text, head, tail = item, "", ""
    if sheen := _pick(weapon, _is_sheen):
        # Блеск у оружия-подвески может быть и свой, с другим узором
        text, tail = ours(_without(text, _is_sheen), "sheen", "tf2sg_sheen"), sheen
    if not fx._has_invis(text) and (invis := _pick(weapon, lambda name, _chunk: name.endswith("invis"))):
        text = fx._set_key(text, "$cloakpassenabled", "1")
        tail += invis
    glow, crit = (_pick(weapon, rule) for rule in (lambda name, _chunk: name == "modelglowcolor", _is_crit))
    if glow:
        text = ours(fx._set_key(text, "$glowcolor", "[1 1 1]"), "tf2sg_crit")
    if glow and fx._has_proxy(text, "ModelGlowColor"):
        text = fx._insert_after_proxy(_without(text, _is_crit), "ModelGlowColor", crit)
    elif glow:
        # Свечение умножается на краску предмета. Она каждый кадр ставится заново,
        # иначе крит копился бы кадр за кадром
        tint = vmt_parse.parse(item).root.params.get("color2", "[1 1 1]")
        text = fx._set_key(fx._set_key(text, "$color2", tint), "$tf2sg_tint", tint)
        head = fx._proxy("Equals", [("srcVar1", "$tf2sg_tint"), ("resultVar", "$color2")])
        tail += glow + crit + fx._proxy(
            "Multiply", [("srcVar1", "$color2"), ("srcVar2", "$glowcolor"), ("resultVar", "$color2")])
    return fx._add_proxies(text, head, tail) if head or tail else text


def _is_sheen(name: str, chunk: str) -> bool:
    return name == "animatedweaponsheen" or fx.marked(chunk, fx._SHEEN_MARK)


def _is_crit(_name: str, chunk: str) -> bool:
    return fx.marked(chunk, fx._CRIT_MARK)


def _pick(text: str, wanted: Callable[[str, str], bool]) -> str:
    return "".join(chunk for name, chunk in fx.split_proxies(text)[1] if name and wanted(name, chunk))


def _without(text: str, unwanted: Callable[[str, str], bool]) -> str:
    head, chunks, rest = fx.split_proxies(text)
    return head + "".join(chunk for name, chunk in chunks if not (name and unwanted(name, chunk))) + rest

