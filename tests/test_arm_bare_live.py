"""Кожа голых рук, пока её правят: картинку складывает страница, Python даёт, из чего"""

import base64

import numpy as np
import pytest
from PIL import Image

from src.services.arm_bare.looks import brush
from src.services.arm_bare.looks.layers import DRAWN, WHOLE
from src.services.arm_bare.looks.stamp import shaded, stamped
from src.services.arm_wear import skin_kit
from src.services.arm_wear.model import GLOVE, SKIN, SLEEVE, Style
from src.services.arm_wear.skin_art import DOTS, LAYERS, Tattoo
from src.shared import file_utils
from tests.test_arm_bare_sheet import _lay, arms  # noqa: F401 - фикстура


@pytest.fixture
def coat(arms, tmp_path, monkeypatch):  # noqa: F811
    made = iter(range(99))

    def folder(name, keep):
        out = tmp_path / f"{name}{next(made)}"
        out.mkdir()
        return str(out)

    monkeypatch.setattr(file_utils, "make_preview_dir", folder)
    red = np.zeros((64, 64, 4), np.uint8) + np.uint8([190, 130, 100, 255])
    return skin_kit.Coat(_lay(arms), red, red // 2, "soldier")


def _read(path):
    return np.asarray(Image.open(path).convert("RGB"), np.float32)


def test_page_can_put_the_skin_together_as_python_does(coat):
    style = Style(3, 0.6, True, (("veins", 40), ("hair", 70)), (("veins", 2),), (Tattoo("rose", False, 6.0, 20.0, 1.0, 30.0, power=80),))
    kit, sheet = skin_kit.kit(coat, style.seed), coat.sheet
    layers = {name: _read(skin_kit.layer(coat, name, dict(style.shuffle).get(name, 0))) / kit["whole"] for name, _power in style.layers}
    for team, skin in (("red", coat.red), ("blue", coat.blue)):
        side = kit[team]
        out = _read(side["plain"])
        out += (_read(side["drawn"]) - out) * style.power
        out *= 1 + (layers["veins"] - 1) * 0.4
        put, worn = stamped(sheet._spot(), style.tattoos[0]), out[sheet.worn]
        put.on(worn, 0.8, shaded(worn, side["usual"]))
        out[sheet.worn] = worn
        out *= 1 + (layers["hair"] - 1) * 0.7
        assert np.abs(out - sheet.picture(skin, "soldier", style)[..., :3])[sheet.worn].max() < 2


def test_places_of_the_corners_come_once(coat):
    kit = skin_kit.kit(coat, -1)
    assert not kit["red"]["drawn"] and kit["red"]["plain"] != kit["blue"]["plain"]
    uv, place = (np.frombuffer(base64.b64decode(kit[name]), "<f4").reshape(-1, 3, n) for name, n in (("uv", 2), ("place", 5)))
    facing = np.frombuffer(base64.b64decode(kit["facing"]), "<f4").reshape(-1, 3)
    assert np.linalg.norm(facing, axis=1) == pytest.approx(1, abs=1e-3) and len(facing) == len(uv)
    assert uv == pytest.approx(coat.sheet.laid, abs=1e-5) and place == pytest.approx(coat.sheet.spot[..., 3:8], abs=1e-4)
    again = skin_kit.kit(coat, -1, kit["key"])
    assert "uv" not in again and "place" not in again and again["red"] == kit["red"]


def test_only_known_layers_and_sketches_are_given(coat):
    assert skin_kit.layer(coat, "../x", 0) == "" and skin_kit.sprite("../x", coat) == ""
    assert Image.open(skin_kit.sprite("rose", coat)).mode == "RGBA"
    assert set(np.unique(_read(skin_kit.layer(coat, "scars", 0))[~coat.sheet.worn])) == {WHOLE}
    # Крови в пустых местах нет: её слой - сколько её, а не во сколько раз
    assert not _read(skin_kit.layer(coat, "blood", 0))[~coat.sheet.worn].any() and tuple(DRAWN) == LAYERS


def test_page_gets_what_the_brush_draws_with(coat):
    given = skin_kit.pens(coat)
    noise = np.concatenate([_read(path) for path in given["grain"]], -1)
    assert np.array_equal(noise[coat.sheet.worn], coat.sheet.grain)
    assert set(given["pens"]) == {*brush.PENS} and given["most"] == DOTS
    assert skin_kit.pens(coat)["grain"] == given["grain"]


def _session(monkeypatch):
    from src.app.session import AppSession

    session, painted, reloaded = AppSession(), [], []
    session._mode = "medic_hands"
    session._reload_item = lambda lang="ru": reloaded.append(1) or {}
    session._autosave = lambda *a, **k: None
    monkeypatch.setattr(type(session.arms), "_recolor", lambda self, seq, *_: painted.append(seq))
    monkeypatch.setattr(type(session), "tf2_paths", lambda self: {})
    session.arms.add({"model": SLEEVE}, "ru")
    session.arms.add({"model": GLOVE}, "ru")
    session.arms.add({"model": SKIN, "row": 1}, "ru")
    return session, painted


def test_late_edit_is_saved_at_once_and_painted_when_asked(monkeypatch):
    session, painted = _session(monkeypatch)
    before = len(painted)
    for size in (0.5, 0.9, 1.4):
        items = session.arms.update(2, {"tattoos": [{"sketch": "web", "size": size}]}, "ru", late=True)["items"]
    assert items[2]["tattoos"][0]["size"] == session.preview.arm_wear[2]["tattoos"][0]["size"] == 1.4
    assert len(painted) == before
    assert session.arms.paint_skin() == {"painting": True}
    for thread in [t for t in __import__("threading").enumerate() if t.name == "arm-wear"]:
        thread.join()
    assert len(painted) == before + 1


def test_brush_alone_dresses_the_hands_but_saves_nothing(monkeypatch):
    session, _painted = _session(monkeypatch)
    for _ in range(3):
        session.arms.remove(0, "ru")
    game = session.arms.shape()
    session.arms.ready_skin("ru")
    assert session.arms.shape() == [*game, SKIN] and not session.preview.arm_wear and not session.arms.worn()
    assert not session.preview.has_user_edits()
    # Меню закрыли, так ничего и не нарисовав
    session.arms.paint_skin()
    assert session.arms.shape() == game
    session.arms.ready_skin("ru")
    session.preview.begin_item("heavy", "heavy_hands")
    assert not session.preview.arm_extra
