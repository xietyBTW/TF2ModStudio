"""Кисть по голой коже: что копится, как стирается и так ли считает её вьювер"""

import base64
import inspect
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.services.arm_bare.looks import brush
from src.services.arm_wear import skin_art
from src.services.arm_wear.model import SKIN, Style, from_dict
from src.services.arm_wear.skin_art import DOTS, LAYERS, Stroke
from tests.test_arm_bare_sheet import _lay, arms  # noqa: F401 - фикстура

JS = Path(__file__).resolve().parents[1] / "src" / "static" / "js"
#: Блеск, которого в кадре нет: формула вьювера без этих чисел
_GLOSS = {"scarred": {1.6}, "dirty": {0.7}, "bloody": {0.6, 2.2}}


def _dots(*path):
    return base64.b64encode((np.array(path) * skin_art._SCALE).round().astype("<i2").tobytes()).decode()


@pytest.fixture
def sheet(arms):  # noqa: F811
    return _lay(arms)


@pytest.fixture
def drawn(sheet):
    """(мазок по коже левой руки у первого треугольника посередине, где он лёг)"""
    spot = sheet._spot()
    middle = np.flatnonzero(spot.left & (np.abs(spot.along - 6) < 0.05))[0]
    place = [spot.along[middle], spot.turn[middle], spot.far[middle]]
    out = [0.0, np.cos(place[1]), np.sin(place[1])]

    def stroke(layer="blood", times=6.0, inward=False, **more):
        around = np.arctan2(out[2], out[1]) + (np.pi if inward else 0)
        path = [[place[0] + step, place[1], place[2], 0.0, around, times] for step in ((0,) if layer not in brush.LINES else (-0.5, 0, 0.5))]
        return Stroke(layer, _dots(*path), size=0.6, **more)
    return stroke, middle


def test_strokes_survive_saving_and_garbage_does_not():
    good = {"layer": "bruises", "dots": _dots([5, 1, 2, 0, 1, 1], [6, 1, 2, 0, 1, 2.5]), "left": False, "size": 0.7, "power": 40, "kind": 2.0, "erase": False}
    wear = from_dict({"model": SKIN, "strokes": [good, None, {**good, "layer": "alive"}, {**good, "dots": "??"}, {**good, "dots": "AAAA"},
                                                 {**good, "size": 99, "power": 900, "kind": -4}]})
    first, second = wear.strokes
    assert first._asdict() == good and first.path[1].tolist() == [6, 1, 2, 0, 1, 2.5]
    assert (second.size, second.power, second.kind) == (2, 100, 0)
    assert from_dict(wear.to_dict()) == wear
    many = {**good, "dots": _dots(*[[5, 1, 2, 0, 1, 1]] * 3000)}
    assert len(skin_art.strokes([many] * 5)) == DOTS // 3000


def test_passes_add_up_to_the_limit_and_the_eraser_takes_them_off(sheet, drawn):
    stroke, at = drawn

    def much(*strokes):
        return sheet._brushed(strokes)["blood"][at]

    one, two, many = (much(*[stroke(times=1.0)] * n)[0] for n in (1, 2, 40))
    assert 0 < one < two < many == pytest.approx(brush.PENS["blood"].top(0.7))
    assert much(stroke(times=9, power=100))[0] > many
    # Слабая кисть сильное не осветляет, а давность берёт свою
    weak = much(stroke(times=40, kind=0.0), stroke(times=40, power=10, kind=3.0))
    assert weak[0] == pytest.approx(many) and weak[1] == pytest.approx(3, abs=0.05)
    gone = much(stroke(times=9), stroke(times=9, power=100, erase=True))
    assert gone[0] == 0 and gone[3] == 0


def test_brush_does_not_paint_the_other_side_of_a_finger(sheet, drawn):
    stroke, at = drawn
    assert sheet._brushed((stroke(inward=True),))["blood"][at][0] == 0
    other = sheet._brushed((stroke(),))["blood"][~sheet._spot().left]
    assert not other[:, 0].any()


@pytest.mark.parametrize("layer", LAYERS[1:])
def test_every_layer_can_be_drawn_and_its_own_marks_erased(sheet, drawn, layer):
    stroke, at = drawn
    flat = np.zeros((*sheet.worn.shape, 4), np.uint8) + np.uint8([190, 130, 100, 255])

    def skin(**style):
        return sheet.picture(flat, "", Style(own=False, **style)).astype(float)[sheet.worn]

    plain = skin()
    near = np.abs(skin(strokes=(stroke(layer, times=20.0, power=100),)) - plain).max(1) > 2
    spot = sheet._spot()
    place = brush.unrolled(spot.along, spot.turn, spot.far)
    reach = np.linalg.norm(place - place[at], axis=1) + 99 * ~spot.left
    assert near.any() and reach[near].max() < 3
    rubber = stroke("blood", times=30.0, power=100, erase=True)._replace(layer=layer)
    marked, wiped = skin(layers=((layer, 100),)), skin(layers=((layer, 100),), strokes=(rubber,))
    assert wiped[at] == pytest.approx(plain[at], abs=1)
    far = reach > 3
    assert np.abs(wiped[far] - marked[far]).max() < 0.01


def test_viewer_has_the_same_numbers_in_the_formulas():
    text = (JS / "viewer_skin_brush.js").read_text(encoding="utf-8")

    def numbers(code):
        return {float(v) for v in re.findall(r"(?<![\w.])\d+\.\d+", code)} - {0.0, 1.0, 3.0, 0.003}

    for draw in brush._COLORS.values():
        name = draw.__name__[1:]
        body = re.search(rf"vec3 {name}\(.*?\n}}", text, re.S)[0]
        assert numbers(inspect.getsource(draw)) - numbers(body) == _GLOSS.get(name, set()), name
        assert not numbers(body) - numbers(inspect.getsource(draw)), name


_SCRIPT = """
import { LINES, packed, unpacked, unrolled, rolled, widths } from %r;
const path = %s, places = path.map(unrolled);
console.log(JSON.stringify({ LINES, dots: packed(path), path: unpacked(packed(path)), places, back: places.map(rolled),
  scars: widths({ layer: 'scars', size: 0.7, power: 60 }, places), veins: widths({ layer: 'veins', size: 0.7, power: 60 }, places) }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")
def test_viewer_packs_and_measures_strokes_as_python_does():
    path = [[5, 1, 2, 0.1, 1, 1], [5.5, 1.2, 2.1, 0, -1.5, 2.25], [6.4, -3.1, 1.9, -0.7, 3, 0.4]]
    run = subprocess.run(["node", "--input-type=module", "-e", _SCRIPT % ((JS / "viewer_skin_brush.js").as_uri(), json.dumps(path))],
                         capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    got = json.loads(run.stdout)
    assert tuple(got["LINES"]) == brush.LINES and got["dots"] == _dots(*path)
    stroke = Stroke("scars", got["dots"], size=0.7, power=60)
    assert np.array(got["path"]) == pytest.approx(stroke.path)
    place = brush.unrolled(*np.array(path)[:, :3].T)
    assert np.array(got["places"]) == pytest.approx(place, abs=1e-5) and np.array(got["back"]) == pytest.approx(np.array(path)[:, :3])
    for layer in brush.LINES:
        assert got[layer] == pytest.approx(brush.widths(stroke._replace(layer=layer), place), abs=1e-5)


def test_hair_can_be_drawn_up_to_the_shoulder(sheet):
    spot = sheet._spot()
    for start in range(3, int(spot.along.max()), 3):
        near = (spot.along >= start) & (spot.along < start + 3)
        assert (sheet.grain[near, brush._HAIR] > 90).mean() > 0.08, start
