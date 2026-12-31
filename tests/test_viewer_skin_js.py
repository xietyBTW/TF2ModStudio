"""Рамка наколки, сложенная кожа и кисть во вьювере (viewer_skin*.js), через Node"""

import json
import math
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.services.arm_bare.looks.sketches import SKETCHES, SPAN
from src.services.arm_bare.looks.spot import GIRTH
from src.services.arm_bare.looks.stamp import _FINE, _FRESH
from src.services.arm_bare.sheet import _OVER
from src.services.arm_bare.skin import NAME
from src.services.arm_wear.ink import _MARGIN
from src.services.arm_wear.skin_art import DOTS, LAYERS

ROOT = Path(__file__).resolve().parents[1]
JS, PAGE = ROOT / "src" / "static" / "js", ROOT / "frontend" / "mockup"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")

_SCRIPT = """
import { offset, covers, plane, opened } from %r;
import { SPAN, GIRTH, bandOf } from %r;
const rose = { left: false, along: 6, turn: 170, size: 1.5, angle: 0, period: 0 };
const chain = { ...rose, period: %r, size: 0.7 };
const half = [1, 2];
const points = [];
// Плоскость, у которой известны середина и оба шага
for (const [a, b] of [[0, 0], [1, 0], [0, 1], [-1, 2], [2, 2]]) points.push([1, a, b, 5 + 2 * a, 6 - b, 7 + a + 3 * b]);
const flat = opened([[10, 0], [0.5, 0.5]]);
console.log(JSON.stringify({
  sizes: [SPAN, GIRTH], band: bandOf(chain), plain: bandOf(rose),
  offset: offset(rose, [7, -170, 2]),
  covers: [[6, 170, 2, false], [6, 170, 2, true], [8.9, 170, 2, false], [9.1, 170, 2, false], [6, 125, 2, false]].map((at) => covers(rose, at, half)),
  turned: covers({ ...rose, angle: 90 }, [8.9, 170, 2, false], half),
  around: covers(chain, [6.3, -10, 2, false], half),
  plane: plane(points), line: plane(points.slice(0, 2)),
  same: opened([[4, 1], [-1, 4]]), flat, long: Math.hypot(...flat[0]),
}));
"""


@pytest.fixture(scope="module")
def got():
    script = _SCRIPT % ((JS / "viewer_skin_frame.js").as_uri(), (JS / "viewer_skin_live.js").as_uri(), SKETCHES["chain"].period)
    run = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_page_measures_the_arm_as_python_does(got):
    assert got["sizes"] == [SPAN, GIRTH]
    count = max(round(2 * math.pi * GIRTH / (SKETCHES["chain"].period * 0.7)), 1)
    assert got["band"] == {"count": count, "size": pytest.approx(2 * math.pi * GIRTH / count / SKETCHES["chain"].period)}
    assert got["plain"]["size"] == 1.5
    # Числа шейдера те же, что у stamp.py и ink.py
    text = (JS / "viewer_skin_live.js").read_text(encoding="utf-8")
    assert all(f"const {name} = {value};" in text for name, value in (("FINE", _FINE), ("FRESH", _FRESH), ("MARGIN", _MARGIN)))


def test_page_and_viewer_lay_the_same_layers_on_the_same_material():
    live, page, panel, html = (path.read_text(encoding="utf-8") for path in (
        JS / "viewer_skin_live.js", PAGE / "arm-skin-live.js", PAGE / "arm-skin.js", PAGE / "index.html"))
    under, over, laid = (tuple(re.findall(r"'(\w+)'", re.search(rf"^(?:export )?const {name} = (.*);$", text, re.M)[1]))
                         for name, text in (("UNDER", live), ("OVER", live), ("LAYERS", page)))
    assert under + over == laid == LAYERS and over == _OVER
    # Живость - сама кожа, она в другой группе
    assert tuple(re.findall(r'data-coat="(\w+)"', html)) == LAYERS[1:]
    assert f"const DOTS = {DOTS};" in panel
    assert f"const MATERIAL = '{NAME}';" in panel
    assert f"material: '{NAME}'" in (JS / "viewer_skin.js").read_text(encoding="utf-8")


def test_click_finds_the_tattoo_under_it(got):
    # Обход замыкается: от 170 до -170 двадцать градусов
    assert got["offset"] == [pytest.approx(-math.radians(20) * 2), 1]
    assert got["covers"] == [True, False, True, False, False]
    assert got["turned"] is False and got["around"] is True


def test_frame_lies_on_the_arm_and_can_be_grabbed_edge_on(got):
    middle, right, down = got["plane"]
    assert middle == pytest.approx([5, 6, 7]) and right == pytest.approx([2, 0, 1]) and down == pytest.approx([0, -1, 3])
    assert got["line"] is None
    assert got["same"] == [[4, 1], [-1, 4]]
    (a, c), (b, d) = got["flat"]
    assert np.linalg.svd([[a, c], [b, d]])[1][1] == pytest.approx(0.3 * np.linalg.svd([[10, 0], [0.5, 0.5]])[1][0], rel=0.02)
