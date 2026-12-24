"""Слой блеска во вьювере (viewer_sheen.js) и общий порядок правок шейдера
(viewer_layers.js), через Node

Кадры, оттенок и формула повторяют игру: 25 кадров в секунду, кадр 0 не
рисуется, радуга - три прокси Sine со сдвигом на треть периода"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "src" / "static" / "js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")

_SCRIPT = """
import { frameOf, rainbowAt, pickFaces, floatsOf, sheenPatch, FPS } from %r;
import { patchShader } from %r;
const out = {};
out.frames = [0, 0.04, 1, 2.39, 2.41, 7.3, 7.45].map((s) => frameOf(s, 60, 5));
out.noRest = frameOf(2.44, 60, 0);
out.rainbow = [0, 1, 2].map((s) => rainbowAt(s, { period: 3, peak: 0.8 }).map((v) => Number(v.toFixed(3))));
out.faces = [...pickFaces(new Float32Array(18).map((_, i) => i), [2, 0])];
out.floats = [...floatsOf(Buffer.from(new Float32Array([0.5, -2]).buffer).toString('base64'))];

const shader = () => ({ uniforms: {}, vertexShader: 'a\\n#include <begin_vertex>\\nb',
                        fragmentShader: 'c\\n#include <opaque_fragment>\\nd' });
const uniforms = { sheenOn: { value: 1 } };
const one = shader();
sheenPatch(uniforms)(one);
out.shader = [one.uniforms.sheenOn === uniforms.sheenOn, one.vertexShader.includes('vSheenUv = sheenUv;'),
  one.fragmentShader.indexOf('outgoingLight = mix') < one.fragmentShader.indexOf('#include <opaque_fragment>'),
  one.fragmentShader.split('#include <opaque_fragment>').length];

const material = { drops: 0, dispose() { this.drops += 1; } };
const calls = [];
const a = () => calls.push('a'), b = () => calls.push('b');
patchShader(material, 'none', null);
out.idle = [material.drops, material.onBeforeCompile === undefined];
patchShader(material, 'sheen', a); patchShader(material, 'fire', b);
const both = material.customProgramCacheKey();
material.onBeforeCompile(shader()); out.both = calls.splice(0);
patchShader(material, 'fire', b); out.same = material.drops;
patchShader(material, 'sheen', null);
material.onBeforeCompile(shader()); out.left = calls.splice(0);
out.key = both !== material.customProgramCacheKey();
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> dict:
    script = tmp_path_factory.mktemp("sheen") / "check.mjs"
    script.write_text(_SCRIPT % ((JS / "viewer_sheen.js").as_uri(), (JS / "viewer_layers.js").as_uri()),
                      encoding="utf-8")
    proc = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_frames_run_and_rest_like_in_the_game(out) -> None:
    assert out["frames"] == [0, 1, 25, 59, 0, 0, 1]
    assert out["noRest"] == 1


def test_rainbow_is_three_shifted_sines(out) -> None:
    first, second, third = out["rainbow"]
    assert first == pytest.approx([0.4, 0.746, 0.054], abs=2e-3)
    # За треть периода каналы меняются местами
    assert second == pytest.approx([first[1], first[2], first[0]], abs=2e-3)
    assert third == pytest.approx([first[2], first[0], first[1]], abs=2e-3)


def test_places_follow_the_split_mesh(out) -> None:
    assert out["faces"] == [12, 13, 14, 15, 16, 17, 0, 1, 2, 3, 4, 5]
    assert out["floats"] == [0.5, -2]


def test_shader_layers_live_side_by_side(out) -> None:
    assert out["shader"] == [True, True, True, 2]
    assert out["idle"] == [0, True]
    assert out["both"] == ["a", "b"] and out["same"] == 2, "тот же слой второй раз пересобирает шейдер"
    assert out["left"] == ["b"] and out["key"]
