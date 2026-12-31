"""Наколки и слои на голой коже: что приходит с диска и куда ложится"""

import io
import os

import numpy as np
import pytest
from PIL import Image, ImageDraw

from src.services.arm_bare.looks import own, sketches
from src.services.arm_bare.looks.layers import DRAWN
from src.services.arm_bare.looks.spot import GIRTH
from src.services.arm_bare.looks.stamp import stamped
from src.services.arm_wear.model import SLEEVE, from_dict
from src.services.arm_wear.skin_art import LAYERS, MOST, Style, Tattoo
from tests.test_arm_bare_sheet import _lay, arms  # noqa: F401

_PLAIN = Style(own=False)


@pytest.fixture
def laid(arms):  # noqa: F811
    return _lay(arms)


@pytest.fixture
def skin():
    return np.full((64, 64, 4), 120, np.float32)


def test_broken_work_gives_only_what_can_be_drawn():
    wear = from_dict({"model": SLEEVE, "shuffle": -3, "layers": {"hair": 400, "veins": "x", "../x": 5, "dirt": 0}, "tattoos": [
        {"sketch": "rose", "left": False, "along": 1e9, "turn": "nan", "size": -1, "color": "red", "power": None},
        {"sketch": "../../x"}, "x", None, *[{"sketch": "web"}] * 40]})
    assert wear.look.layers == (("hair", 100),) and wear.shuffle == () and len(wear.tattoos) == MOST
    assert wear.tattoos[0] == Tattoo("rose", False, 20, 0, 0.3, 0, "", 100)
    assert from_dict(wear.to_dict()) == wear
    assert from_dict({"model": SLEEVE, "layers": [1], "tattoos": 7}).look == _PLAIN
    assert from_dict({"model": SLEEVE, "shuffle": {"hair": 3, "x": 1}}).shuffle == (("hair", 3),)
    # В старых работах расстановка одна на все слои
    assert from_dict({"model": SLEEVE, "shuffle": 2}).shuffle == tuple((name, 2) for name in LAYERS)


@pytest.mark.parametrize("name", sketches.SKETCHES)
def test_sketch_fits_its_tile_and_a_band_meets_itself(name):
    drawn = sketches.resized(name, 40)[..., 3]
    band = sketches.SKETCHES[name].period
    assert drawn.max() == 255 and drawn[:, 0].max() == drawn[:, -1].max() == 0
    if band:
        # Верхний край продолжает нижний не хуже, чем соседние строки друг друга
        steps = np.abs(np.diff(drawn, axis=0)).mean(1)
        assert np.abs(drawn[0] - drawn[-1]).mean() <= steps.max() + 4
    else:
        assert drawn[0].max() == drawn[-1].max() == 0
    assert Image.open(io.BytesIO(sketches.thumb(name))).size == (96, 96)


@pytest.fixture
def library(tmp_path, monkeypatch):
    from src.services import work_store

    monkeypatch.setattr(work_store, "WORK_DIR", tmp_path / "work")
    return tmp_path


def _picture(path, paper, ink, size=(300, 200)):
    """Кольцо краской на бумаге"""
    image = Image.new("RGBA", size, paper)
    ImageDraw.Draw(image).ellipse((60, 20, 220, 180), outline=ink, width=20)
    (image if path.suffix == ".png" else image.convert("RGB")).save(path)
    return str(path)


def test_paper_goes_and_the_picture_inside_stays(library):
    alpha = {}
    for name, paper, ink in (("red.jpg", "white", (200, 30, 30)), ("ink.jpg", "white", (10, 10, 10)),
                             ("night.png", "black", (90, 200, 90)), ("clear.png", (0, 0, 0, 0), (200, 30, 30))):
        drawn = sketches.resized(own.add(_picture(library / name, paper, ink)), 40)
        alpha[name] = drawn[..., 3]
        middle, ring = drawn[88, 88], drawn[88, 10]
        assert drawn[0].max() == drawn[-1].max() == 0 and drawn[4, 4, 3] == 0 and ring[3] > 230, name
        assert np.abs(ring[:3] - ink).max() < 25, name
        # Цветной рисунок закрашен целиком, а чёрная краска внутри прозрачна, как и своя прозрачность
        assert (middle[3] > 250) == (name in ("red.jpg", "night.png")), name
    # Фото без фона остаётся целым
    noise = np.random.default_rng(1).integers(0, 255, (9, 12, 3), np.uint8)
    Image.fromarray(noise).resize((240, 180), Image.BICUBIC).save(library / "photo.png")
    assert (sketches.resized(own.add(str(library / "photo.png")), 40)[..., 3] > 250).mean() > 0.6
    Image.new("RGB", (40, 40), "white").save(library / "empty.png")
    with pytest.raises(own.Empty):
        own.add(str(library / "empty.png"))


def test_own_tattoo_outlives_its_file_and_the_list(library, laid):
    path = _picture(library / "Кольцо.png", "white", (30, 60, 200))
    key = own.add(path)
    os.remove(path)
    look = from_dict({"model": SLEEVE, "tattoos": [{"sketch": key}]}).look
    whole = laid.picture(np.full((64, 64, 4), 120, np.float32), style=look)
    own.hide(key)
    assert own.entries() == [own.Entry(key, "Кольцо", True)]
    assert from_dict({"model": SLEEVE, "tattoos": [{"sketch": key}]}).look == look and whole[..., 2].max() > 140
    # Тот же файл возвращает её в список, а не заводит вторую
    assert own.add(_picture(library / "again.png", "white", (30, 60, 200))) == key
    assert own.entries() == [own.Entry(key, "Кольцо", False)]


@pytest.mark.parametrize("sketch", ["own_000000000000", "own_../../../x", "../x", "", None, [], 7])
def test_unknown_sketch_is_not_drawn(library, sketch):
    own.hide(str(sketch))
    assert from_dict({"model": SLEEVE, "tattoos": [{"sketch": sketch}]}).tattoos == ()


def test_hair_ends_before_the_fingers(laid):
    spot = laid._spot()
    wash, = DRAWN["hair"](spot)
    assert not wash.share[spot.along < 0.6 * spot.fingers].any() and wash.share[spot.along > 3].max() > 200


def test_tattoo_lies_where_it_was_put_with_its_top_to_the_hand(laid):
    spot = laid._spot()
    put = stamped(spot, Tattoo("rose", False, 6.0, 40.0, 0.5))
    assert not spot.left[put.at].any()
    middle = np.angle(np.exp(1j * spot.turn[put.at]).mean(), deg=True)
    assert spot.along[put.at].mean() == pytest.approx(6.0, abs=0.35) and middle == pytest.approx(40.0, abs=8)
    # Листья у розы внизу, а низ эскиза дальше от кисти
    green = put.color[:, 1] > put.color[:, 0]
    assert green.any() and spot.along[put.at][green].mean() > spot.along[put.at].mean()


def test_band_goes_all_the_way_round_one_arm(laid):
    spot = laid._spot()
    for size in (0.5, 0.7, 1.3):
        put = stamped(spot, Tattoo("chain", True, 3.0, size=size))
        assert spot.left[put.at].all()
        assert len(np.unique((spot.turn[put.at] / np.pi * 180 // 20))) == 18
        count = 2 * np.pi * GIRTH / sketches.SKETCHES["chain"].period / size
        assert count > 2


@pytest.mark.parametrize("name", LAYERS)
def test_layer_grows_with_its_slider_and_can_be_rearranged(laid, skin, name):
    assert set(DRAWN) == set(LAYERS)
    plain = laid.picture(skin, style=_PLAIN)
    half, full, other = (laid.picture(skin, style=_PLAIN._replace(layers=((name, power),), shuffle=shuffle)).astype(np.float32)
                         for power, shuffle in ((50, ()), (100, ()), (100, ((name, 1),))))
    assert np.abs(full - plain).sum() > 1.4 * np.abs(half - plain).sum() > 0
    assert not np.allclose(full, other) and (laid.picture(skin, style=_PLAIN) == plain).all()
    # Чужая расстановка слой не двигает
    beside = tuple((o, 1) for o in LAYERS if o != name)
    assert (laid.picture(skin, style=_PLAIN._replace(layers=((name, 100),), shuffle=beside)) == full).all()


def test_tattoo_of_no_power_and_ink_colour(laid, skin):
    plain = laid.picture(skin, style=_PLAIN)
    red, faint = (laid.picture(skin, style=_PLAIN._replace(tattoos=(Tattoo("star", color="#c00000", power=power),))) for power in (100, 20))
    moved = np.abs(red - plain).max(2) > 5
    assert (red[moved][:, 0] > red[moved][:, 1]).all() and 0 < np.abs(faint - plain).sum() < 0.4 * np.abs(red - plain).sum()


def test_panel_gets_the_sketches_with_own_ones_first(library):
    from src.app.session import AppSession

    session = AppSession()
    session._mode = "medic_hands"
    session._reload_item = lambda lang="ru": {}
    session._autosave = lambda *a, **k: None
    session.arms.repaint = lambda: None
    shown = session.arms.sketches()
    assert len(shown["items"]) == len(sketches.SKETCHES) and shown["items"][0]["image"].startswith("data:image/png;base64,")
    mine = session.arms.add_sketch(_picture(library / "ring.png", "white", "red"))
    assert mine["items"][0] == {**mine["items"][0], "id": mine["added"], "name": "ring", "kind": "own", "hidden": False}
    assert session.arms.hide_sketch(mine["added"])["items"][0]["hidden"]
    (library / "broken.png").write_bytes(b"no")
    assert "error" in session.arms.add_sketch(str(library / "broken.png")) and "error" in session.arms.add_sketch("")
    assert "error" in session.arms.skin_kit(0, "") and session.arms.skin_layer("hair", 0) == session.arms.skin_sprite("web") == ""
