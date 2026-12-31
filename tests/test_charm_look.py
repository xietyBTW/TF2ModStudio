"""VMT брелка: что он берёт у оружия и что у него остаётся своим"""

import pytest

from src.services import vmt_parse
from src.services.charms import look
from src.services.charms.pendants import Material
from src.services.charms.rig import Rig
from tests.test_vmt_effects import run_proxies

_KNIFE = '''"VertexLitGeneric"
{
	"$baseTexture" "models/knife"
	"$bumpmap" "models/knife_normal"
	"$color2" "[1 0 0]"
	"$phong" "1"
	"$phongexponenttexture" "models/knife_exponent"
	"$phongboost" "20"
	"$lightwarptexture" "models/lightwarps/weapon_lightwarp"
	"$glowcolor" "1"
	"$envmap" "env_cubemap"
	"$envmapmask" "models/knife_mask"
	"$sheenmap" "cubemaps/cubemap_sheen001"
	"$sheenmapmask" "Effects/AnimatedSheen/animatedsheen0"
	"Proxies"
	{
		"AnimatedWeaponSheen"
		{
			"animatedtextureframenumvar" "$sheenmapmaskframe"
		}
		"invis"
		{
		}
		"ModelGlowColor"
		{
			"resultVar" "$glowcolor"
		}
		"Equals"
		{
			"srcVar1" "$glowcolor"
			"resultVar" "$color2"
		}
	}
}
'''
_HAT = '''"VertexLitGeneric"
{
	"$baseTexture" "models/hat"
	"$color2" "[0.5 1 1]"
	"$phongexponent" "5"
}
'''


def _params(text):
    return vmt_parse.parse(text).root.params


def test_own_material_takes_the_weapon_without_its_maps_and_paint():
    params = _params(look.own(_KNIFE, "models/tf2sg_charms/card"))
    assert params["basetexture"] == "models/tf2sg_charms/card"
    assert params["color2"] == "[1 1 1]" and float(params["phongboost"]) == 3
    assert params["lightwarptexture"] == "models/lightwarps/weapon_lightwarp"
    assert not {"bumpmap", "phongexponenttexture", "envmapmask", "envmap"} & params.keys()
    assert "AnimatedWeaponSheen" in look.own(_KNIFE, "x") and "ModelGlowColor" in look.own(_KNIFE, "x")


def test_war_paint_of_the_weapon_stays_on_the_weapon():
    skinned = _KNIFE.replace('\t\t"invis"', '\t\t"WeaponSkin"\n\t\t{\n\t\t}\n\t\t"invis"')
    rig = Rig(materials={"a": ("metal", "#ffffff")}, models={"b": Material(vmt=skinned)})
    for name in ("a", "b"):
        text = look.vmt(rig, name, skinned, "x")
        assert "WeaponSkin" not in text and "invis" in text


def test_cord_does_not_shine():
    assert float(_params(look.own(_KNIFE, "x", "cord"))["phongboost"]) < 1


def test_without_a_weapon_vmt_there_is_still_a_material():
    assert _params(look.own("", "models/a"))["basetexture"] == "models/a"


def test_game_item_keeps_its_look_and_gets_sheen_invisibility_and_crit():
    text = look.borrow(_HAT, _KNIFE)
    params = _params(text)
    assert params["basetexture"] == "models/hat" and params["phongexponent"] == "5"
    assert params["sheenmap"] and "AnimatedWeaponSheen" in text and "invis" in text
    assert run_proxies(text, {"ModelGlowColor": [80.0, 8.0, 5.0], "AnimatedWeaponSheen": 0.0,
                              "invis": 0.0})["$color2"] == pytest.approx([40, 8, 5])
    assert look.borrow(text, _KNIFE).count("AnimatedWeaponSheen") == 1


@pytest.mark.parametrize("masked", ["1", "0"])
def test_own_picture_of_a_painted_item_is_not_tinted_but_glows(masked):
    hat = """"VertexLitGeneric"
{
	"$first" "0"
	"$basetexture" "models/hat"
	"$blendtintbybasealpha" "%s"
	"$colortint_base" "{ 124 48 164 }"
	"$color2" "{ 124 48 164 }"
	"$colortint_tmp" "[0 0 0]"
	"$glowcolor" "1"
	"$yellow" "0"
	"Proxies"
	{
		"SelectFirstIfNonZero"
		{
			"srcVar1" "$colortint_tmp"
			"srcVar2" "$colortint_base"
			"resultVar" "$color2"
		}
		"YellowLevel"
		{
			"resultVar" "$yellow"
		}
		"Multiply"
		{
			"srcVar1" "$color2"
			"srcVar2" "$yellow"
			"resultVar" "$color2"
		}
	}
}
""" % masked
    text = look.vmt(Rig(models={"b": Material(vmt=hat)}), "b", _KNIFE, "x", pictured=True)
    params = _params(text)
    assert params.get("blendtintbybasealpha", "0") == "0" or params["colortint_base"] == "{ 255 255 255 }"
    assert params["color2"] == params["tf2sg_tint"] == "[1 1 1]"
    # Крит обязан остаться: краску снимают до него
    assert text.index('"ModelGlowColor"') < text.rindex('"Multiply"') and "$glowcolor" in text[text.rindex('"Multiply"'):]
    assert "124 48 164" in look.vmt(Rig(models={"b": Material(vmt=hat)}), "b", _KNIFE, "x")


def test_weapon_edit_is_found_under_the_name_of_an_own_model_material(monkeypatch):
    from src.services import edited_vmt_service, vmt_source_service

    monkeypatch.setattr(vmt_source_service, "main_material", lambda key: "c_gun")
    monkeypatch.setattr(vmt_source_service, "original_content", lambda *a: "game")
    monkeypatch.setattr(edited_vmt_service.EditedVMTService, "get_text", staticmethod({"Barrel": "mine"}.get))
    assert look.weapon_texts("m", "k", "r") == ("game", "game")
    assert look.weapon_texts("m", "k", "r", "Barrel") == ("mine", "game")


def test_item_of_another_shader_is_left_alone():
    unlit = _HAT.replace("VertexLitGeneric", "UnlitGeneric")
    assert look.borrow(unlit, _KNIFE) == unlit
