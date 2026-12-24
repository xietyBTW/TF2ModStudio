"""Блеск на 3D-модели: что нарисует игра по VMT и где маска лежит на вершинах"""

import base64

import numpy as np
import pytest
from PIL import Image

from src.services import sheen_look, sheen_patterns, sheen_shape
from src.services import vmt_effects as fx

from tests.test_sheen_patterns import BOUNDS, STOCK

BOUNDS = {**BOUNDS, "stencil": {"scale_x": 10.0, "offset_x": 0.0, "scale_y": 5.0, "offset_y": 0.0,
                                "direction": 0, "rotate": False, "aspect": 2.0}}


def _applied(**values) -> str:
    return fx.apply(fx.SHEEN, values, STOCK, "", BOUNDS)["text"]


def test_stock_weapon_shines_only_when_bought() -> None:
    assert sheen_look.look_of(STOCK, BOUNDS) is None
    look = sheen_look.look_of(STOCK, BOUNDS, bought=(1.0, 0.5, 0.0))
    assert look["tint"] == [1.0, 0.5, 0.0] and not look["own"]
    assert (look["gain"], look["pause"]) == (10.0, 5.0)
    gold = sheen_look.look_of(STOCK, BOUNDS, bought=(1.0, 0.5, 0.0), australium=True)
    assert gold["gain"] == pytest.approx(18.0)
    assert sheen_look.look_of('"VertexLitGeneric" { "$basetexture" "a" }', BOUNDS, bought=(1, 1, 1)) is None


def test_own_sheen_shines_without_a_bought_one() -> None:
    look = sheen_look.look_of(_applied(color="#ffffff", pattern="p_pulse", when="always"), BOUNDS)
    assert look["own"] and look["cube"] is None and look["mask"].startswith(sheen_patterns.PREFIX)
    # Свой узор ложится трафаретом сбоку, а не раскладкой игры
    assert look["layout"] == {k: BOUNDS["stencil"][k] for k in
                              ("scale_x", "scale_y", "offset_x", "offset_y", "direction")}
    rainbow = sheen_look.look_of(_applied(rainbow=True, speed=4, pattern="p_pulse"), BOUNDS)
    assert rainbow["rainbow"] is None or rainbow["rainbow"]["period"] > 0


def test_mask_packed_in_the_mod_beats_the_library() -> None:
    """Мод собрали на другом компьютере: узора в библиотеке нет, маска в VPK"""
    text = _applied(color="#ffffff", pattern="p_pulse", when="always").replace(
        "tf2sg/sheen/p_pulse", "console/a_mod/tf2sg/sheen/uf417f2e4_h1234abcd")
    name = text.lower().split('"$sheenmapmask"')[1].split('"')[1]
    asked = []
    look = sheen_look.look_of(text, BOUNDS, packed=lambda m: asked.append(m) or True)
    assert asked == [name] and look["mask"] == name and not look["drawn"]
    assert look["tint"] == sheen_look.look_of(text, BOUNDS, packed=lambda _: True)["tint"]
    drawn = sheen_look.look_of(_applied(color="#ffffff", pattern="p_pulse"), BOUNDS, packed=lambda _: False)
    assert drawn["drawn"] and drawn["mask"].startswith(sheen_patterns.PREFIX)
    assert not sheen_look.look_of(STOCK, BOUNDS, bought=(1, 1, 1))["drawn"]


def test_broken_vmt_does_not_shine() -> None:
    for text in ("", "{", '"a" { "$sheenpassenabled" "1"', "\x00\xff"):
        assert sheen_look.look_of(text, BOUNDS) is None


@pytest.mark.parametrize("direction, u, v", [(0, 0.3, 0.8), (1, 0.3, 0.9), (2, 0.2, 0.9)])
def test_mask_axes_follow_the_shader(direction, u, v) -> None:
    layout = {"scale_x": 10, "offset_x": 0, "scale_y": 10, "offset_y": 0, "direction": direction}
    assert np.allclose(sheen_look.mask_uv(np.float32([[1, 2, 3]]), layout), [[u, v]])


def test_depth_and_mask_make_a_right_handed_frame() -> None:
    """Иначе оружие под плиткой показало бы другой бок"""
    for direction in (0, 1, 2):
        layout = {"scale_x": 1, "offset_x": 0, "scale_y": 1, "offset_y": 0, "direction": direction}
        basis = np.eye(3, dtype=np.float32)
        zero = np.zeros((1, 3), np.float32)
        uv = sheen_look.mask_uv(basis, layout) - sheen_look.mask_uv(zero, layout)
        frame = np.column_stack([uv[:, 0], -uv[:, 1], sheen_look.depth(basis, layout)])
        assert np.linalg.det(frame) == pytest.approx(1)


def test_turned_mask_lands_where_the_mod_puts_it() -> None:
    from src.app.sheen_view import SheenView

    tile = np.random.default_rng(1).random((40, 120, 3))
    mask = sheen_patterns.along_height(tile)
    uv = np.random.default_rng(2).random((200, 2))
    at = SheenView._tile(uv, {"rotate": True})
    got = tile[(at[:, 1] * 40).astype(int), np.minimum((at[:, 0] * 120).astype(int), 119)]
    want = mask[np.minimum((uv[:, 1] * 120).astype(int), 119), (uv[:, 0] * 40).astype(int)]
    assert (np.abs(got - want).max(axis=1) < 1e-9).mean() > 0.97      # края клеток округляются


def test_points_come_back_to_model_axes_and_rest_wins(tmp_path) -> None:
    rest = np.float32([[9, 9, 9], [8, 8, 8], [7, 7, 7]])
    obj = tmp_path / "a.obj"
    obj.write_text("g one\nv 1 3 -2\nv 4 6 -5\nv 7 9 -8\nf 1 2 3\ng two\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 4 5 6\n"
                   f"# Rest: {base64.b64encode(rest.tobytes()).decode()} two\n", encoding="utf-8")
    got = sheen_shape.points(str(obj))
    assert got["one"].tolist() == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    assert np.array_equal(got["two"], rest)
    assert sheen_shape.points(str(tmp_path / "нет.obj")) == {}


def test_ghost_of_the_original_does_not_shine(monkeypatch) -> None:
    from types import SimpleNamespace

    from src.app.sheen_view import SheenView

    monkeypatch.setattr(sheen_shape, "points", lambda *_: {"ghost:gun": 1, "gun": 2})
    host = SimpleNamespace(_obj_path="a.obj", preview=SimpleNamespace(custom_fit=None, custom_source_path="b.obj"))
    assert SheenView(host)._points() == {"gun": 2}


def test_side_view_fills_only_the_weapon(tmp_path) -> None:
    left = np.float32([[0, 0, 0], [0.5, 0, 0], [0, 1, 0], [0.5, 0, 0], [0.5, 1, 0], [0, 1, 0]])
    with Image.open(sheen_shape.side_view([left], 2.0, tmp_path / "s" / "a.png", 50)) as img:
        alpha = np.asarray(img)[..., 3]
    assert alpha.shape == (50, 100)
    assert alpha[:, 5:45].min() > 200 and alpha[:, 55:].max() == 0
