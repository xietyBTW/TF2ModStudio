"""Наколка ложится туда, где кожу видно: клетки руки (arm_bare/room.py) и выбор места на странице"""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.services.arm_bare import room, strip
from src.services.arm_bare.looks.sketches import SPAN
from src.services.arm_bare.looks.spot import GIRTH
from src.services.arm_wear import model
from tests.test_arm_bare_classes import _body

PAGE = Path(__file__).resolve().parents[1] / "frontend" / "mockup" / "arm-skin-room.js"

_SCRIPT = """
import { SPAN, GIRTH, seen, isCovered, placeFor } from %r;
const [short, bare, hand] = %s;
const low = { left: true, along: 2, turn: 0, size: 0.8 }, high = { ...low, along: 9 };
const placed = (room, band) => {
  const worn = [];
  for (let i = 0; i < 3; i += 1) worn.push(placeFor(room, worn, band));
  return worn;
};
console.log(JSON.stringify({
  sizes: [SPAN, GIRTH], low: seen(short, low), high: seen(short, high), both: [isCovered(short, low), isCovered(short, high)],
  ring: [seen(short, low, true), isCovered(short, high, true)], other: seen(short, { ...low, left: false }), unknown: seen(null, high),
  bare: placed(bare), short: placed(short), band: placed(bare, true)[0], hand: placed(hand)[0], early: placed(null)[0],
}));
"""


def _room(path, sleeve):
    """Клетки левой руки, на которой рукав от плеча до `sleeve`. Запястье на 20"""
    body = _body(path, (2.0, 0.0, 30.0, "skin"), (2.6, 0.0, sleeve, "sleeve"))
    skin = np.array(body.material) == "skin"
    return room.room([body], [skin], [np.ones(len(skin), bool)], [], strip.build("soldier"))


@pytest.fixture(scope="module")
def rooms(tmp_path_factory):
    path = tmp_path_factory.mktemp("room")
    short, bare = _room(path / "short.smd", 15.0), _room(path / "bare.smd", 0.1)
    hand = _room(path / "hand.smd", 20.0)
    hand["left"]["back"] = 120.0
    return short, bare, hand


def _open(found):
    """Доля открытых клеток на каждом месте вдоль руки"""
    cells = np.array(list(found["left"]["open"]), int).reshape(-1, found["round"])
    along = found["from"] + (np.arange(len(cells)) + 0.5) * found["step"]
    return along, cells.mean(1)


def test_skin_is_closed_under_the_sleeve_and_open_before_it(rooms):
    along, share = _open(rooms[0])
    assert (share[(along > -3) & (along < 4)] == 1).all() and not share[along > 6].any()
    along, share = _open(rooms[1])
    assert (share[(along > -3) & (along < 9)] == 1).all()
    # Второй руки в модели нет
    assert set(rooms[0]["right"]["open"]) == {"0"} and rooms[0]["right"]["back"] is None


@pytest.fixture(scope="module")
def got(rooms):
    if shutil.which("node") is None:
        pytest.skip("node недоступен")
    run = subprocess.run(["node", "--input-type=module", "-e", _SCRIPT % (PAGE.as_uri(), json.dumps(rooms))],
                         capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_page_sees_which_tattoo_is_under_the_clothes(got):
    assert got["sizes"] == [SPAN, GIRTH]
    assert got["low"] > 0.95 and got["high"] == 0 and got["both"] == [False, True]
    assert got["ring"][0] > 0.95 and got["ring"][1] and got["other"] == 0
    assert got["unknown"] == 1


def test_new_tattoo_goes_where_the_skin_is_seen(got):
    # Места вдоль руки разные, пока они есть, и только на той руке, что открыта
    assert all(place["left"] for place in got["bare"]) and len({place["along"] for place in got["bare"]}) == 3
    assert got["short"][0]["left"] and got["short"][0]["along"] == 2
    assert got["band"]["left"] and got["band"]["along"] == 2
    assert (got["hand"]["along"], got["hand"]["turn"]) == (-2.5, 120)
    assert got["early"] == {"left": False, "along": 5.5, "turn": 0, "size": 0.8}


_ROSE = {"sketch": "rose"}


def test_old_work_keeps_its_drawing_apart_from_the_buttons():
    old = [{"model": model.SLEEVE, "row": 1, "seed": 5, "layers": {"hair": 30}, "tattoos": [_ROSE]},
           {"model": "models/a/coat.mdl", "row": 3},
           {"model": model.GLOVE, "row": 1, "seed": 5, "layers": {"hair": 30}, "tattoos": [_ROSE]}]
    found = model.load_all(old)
    assert [(w.model, w.drawn or w.row > 0) for w in found] == [
        (model.SLEEVE, False), ("models/a/coat.mdl", True), (model.GLOVE, False), (model.SKIN, True)]
    skin = found[-1]
    assert (skin.seed, skin.layers, skin.tattoos[0].sketch) == (5, (("hair", 30),), "rose")
    assert model.load_all([w.to_dict() for w in found]) == found
    # В кадр и в мод идёт то же, что и раньше
    assert model.shown(old) == [w for w in map(model.from_dict, old)]


def test_drawing_reaches_the_hands_whatever_is_taken_off():
    skin = {"model": model.SKIN, "tattoos": [_ROSE]}
    assert [w.model for w in model.shown([skin])] == [model.SKIN]
    worn, = model.shown([skin, {"model": model.GLOVE}])
    assert worn.model == model.GLOVE and worn.tattoos[0].sketch == "rose"
    assert [w.model for w in model.shown([skin, {"model": model.GLOVE, "visible": False}])] == [model.SKIN]
