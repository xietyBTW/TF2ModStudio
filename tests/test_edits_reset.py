"""Правки одного предмета не должны достаться следующему"""

import pytest

from src.domain.preview.session import PreviewSession

#: По непустому значению на каждое поле работы
EDITS = {
    "textures": {"red": {"m": "a.png"}, "blu": {"m": "b.png"}},
    "skin_overrides": {"1": {"m": "c.png"}},
    "skin_chosen": {"1": ["m"]},
    "skin_dropped": {"1": ["n"]},
    "australium_user_tex": "gold.png",
    "force_team": True,
    "blu_like_red": ["m"],
    "variant_source": {"m": "red"},
    "texture_maps": {"m": {"normal": {"image": "n.png"}}},
    "texture_overrides": {"m": {"size": 512}},
    "part_textures": {"m": {"3": [{"path": "p.png"}]}},
    "part_colors": {"m": {"3": {"hex": "#ff0000"}}},
    "part_bases": {"m": "base.png"},
    "part_cuts": {"m": {"1": [[1, 2]]}},
    "part_regions": {"m": [[1, 2]]},
    "part_materials": {"m": [{"name": "m_part", "tris": [1]}]},
    "paintkit_layouts": {"7": {"1": 2}},
    "part_tint": 0.3,
    "part_exact": False,
    "part_edge": 0.02,
    "part_edge_color": "#ffffff",
    "custom_smd_path": "own.smd",
    "edits_model": "c_old",
    "custom_keep_materials": True,
    "custom_displaced": {"m": {"a": 1}},
    "custom_qc_text": "$modelname x",
    "custom_source_path": "own.obj",
    "custom_fit": {"scale": 2},
    "decor_fit": {"xmas": {"scale": 2}},
    "decor_bends": {"xmas": [{"c": [0, 0, 0]}]},
    "decor_models": {"xmas": "d.smd"},
    "decor_wrapped": {"xmas": "w.smd"},
    "decor_baked": "xmas",
    "part_models": {"shell": "s.smd"},
    "charms": [{"pendant": "star"}],
    "arm_wear": [{"id": 1}],
}


@pytest.fixture
def edited():
    s = PreviewSession()
    s.weapon_key, s.weapon_mode = "c_old", "old"
    s.apply_user_edits(EDITS)
    return s


def test_every_field_is_covered(edited):
    clean, now = PreviewSession().user_edits(), edited.user_edits()
    vmt = set(edited.vmt.as_edits())
    assert set(now) - vmt == set(EDITS)
    same = [key for key in EDITS if now[key] == clean[key]]
    assert not same, f"поле не заполнилось, сброс не проверен: {same}"


@pytest.mark.parametrize("leave", [
    lambda s: s.begin_item("c_new", "new"),
    lambda s: s.forget_user_edits(),
])
def test_nothing_moves_on(edited, leave):
    leave(edited)
    assert edited.user_edits() == PreviewSession().user_edits()
