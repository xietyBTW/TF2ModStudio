"""Кожа голых рук, пока её правят: картинку складывает страница, Python даёт, из чего"""

import base64

import numpy as np
import pytest
from PIL import Image

from src.services.arm_bare.looks.layers import DRAWN, WHOLE
from src.services.arm_bare.looks.stamp import shaded, stamped
from src.services.arm_wear import skin_kit
from src.services.arm_wear.model import GLOVE, SLEEVE, Style
from src.services.arm_wear.skin_art import Tattoo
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
    style = Style(3, 0.6, True, (("veins", 40), ("hair", 70)), 2, (Tattoo("rose", False, 6.0, 20.0, 1.0, 30.0, power=80),))
    kit, sheet = skin_kit.kit(coat, style.seed), coat.sheet
    layers = {name: _read(skin_kit.layer(coat, name, style.shuffle)) / kit["whole"] for name, _power in style.layers}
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
    assert uv == pytest.approx(coat.sheet.laid, abs=1e-5) and place == pytest.approx(coat.sheet.spot[..., 3:8], abs=1e-4)
    again = skin_kit.kit(coat, -1, kit["key"])
    assert "uv" not in again and "place" not in again and again["red"] == kit["red"]


def test_only_known_layers_and_sketches_are_given(coat):
    assert skin_kit.layer(coat, "../x", 0) == "" and skin_kit.sprite("../x", coat) == ""
    assert Image.open(skin_kit.sprite("rose", coat)).mode == "RGBA"
    assert set(np.unique(_read(skin_kit.layer(coat, "scars", 0))[~coat.sheet.worn])) == {WHOLE} and len(DRAWN) == 6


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
    return session, painted


def test_late_edit_is_saved_at_once_and_painted_when_asked(monkeypatch):
    session, painted = _session(monkeypatch)
    before = len(painted)
    for size in (0.5, 0.9, 1.4):
        items = session.arms.update(0, {"tattoos": [{"sketch": "web", "size": size}]}, "ru", late=True)["items"]
    assert items[1]["tattoos"][0]["size"] == 1.4 and session.preview.arm_wear[0]["tattoos"][0]["size"] == 1.4
    assert len(painted) == before
    assert session.arms.paint_skin()
    for thread in [t for t in __import__("threading").enumerate() if t.name == "arm-wear"]:
        thread.join()
    assert len(painted) == before + 1
