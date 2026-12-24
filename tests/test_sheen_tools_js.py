"""Правки узора целиком и черновик конструктора блеска, через Node

Схема настоящая: случайный узор обязан состоять из слоёв, которые
Python примет без поправок, иначе плитка обещает не то, что откроется"""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.app.api.sheen import sheen_builder_schema
from src.services import sheen_builder as sb

MOCKUP = Path(__file__).resolve().parents[1] / "frontend" / "mockup"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")

_SCRIPT = """
import { readFileSync } from 'node:fs';
import * as T from %r;
import { SheenPattern } from %r;
globalThis.localStorage = { box: {}, getItem(k) { return this.box[k] ?? null; },
  setItem(k, v) { this.box[k] = v; }, removeItem(k) { delete this.box[k]; } };
const { keepDraft, dropDraft, leftDraft } = await import(%r);
const schema = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const out = {};
const fresh = (type, more) => ({ ...structuredClone(schema.types.find((x) => x.id === type).defaults), ...more });
const spans = (ls) => ls.map((l) => [l.start, l.end]);
const three = [fresh('stripe', { color: '#ff0000' }), fresh('rings', { color: '#00ff00' }), fresh('rays', { color: '#0000ff' })];
const before = JSON.stringify(three);

const rand = T.random(7);
out.random = Array.from({ length: 60 }, () => T.randomPattern(schema, rand).layers);
out.again = JSON.stringify(T.randomPattern(schema, T.random(3))) === JSON.stringify(T.randomPattern(schema, T.random(3)));

out.hue = [T.turnHue('#ff0000', 120), T.turnHue('#ff0000', -120), T.turnHue('#808080', 90), T.turnHue('#2a6bff', 360)];
out.recolour = T.recolour([...three, fresh('fill', { blend: 'mask' })], ['#111111', '#222222']).map((l) => l.color);
out.rotate = T.rotateColours(three).map((l) => l.color);
out.stagger = spans(T.stagger(three));
out.turn = spans(T.inTurn(three));
out.one = [spans(T.stagger(three.slice(0, 1))), spans(T.inTurn(three.slice(0, 1)))];
out.none = [T.stagger([]), T.inTurn([]), T.rotateColours([])];
out.back = T.backwards([fresh('stripe', { start: 0.1, end: 0.4 })]).map((l) => [l.start, l.end, l.reverse]);
out.twice = JSON.stringify(T.backwards(T.backwards([fresh('stripe', { start: 0.1, end: 0.4 })])))
  === JSON.stringify([fresh('stripe', { start: 0.1, end: 0.4 })]);
out.snap = [T.snapTo(0.41, [0, 0.4, 1], 0.02), T.snapTo(0.45, [0, 0.4, 1], 0.02)];
out.beats = [T.beatsOf(120, 2), T.beatsOf(0, 2)];
out.tap = [T.tapTempo([0, 500, 1000]), T.tapTempo([0, 5000, 5400, 5800]), T.tapTempo([5])];
out.untouched = JSON.stringify(three) === before;

const p = new SheenPattern(schema, { id: 'u1', name: 'n', layers: three, length: 3, quality: 'low' });
p.setLayers(T.wholePass(p.layers)); p.finish.bloom = 0.5; p.flush();
p.was = true;
out.was = p.preview('low').spec.finish.bloom;
p.was = false;
keepDraft(p);
const left = leftDraft(schema);
out.draft = [left.id, left.name, left.length, left.finish.bloom, spans(left.layers)];
// Черновик прежней версии: поля, которого тогда не было, и вид, которого уже нет
const old = JSON.parse(localStorage.box['sheen-draft']);
delete old.layers[0].glow;
localStorage.setItem('sheen-draft', JSON.stringify(old));
out.filled = leftDraft(schema).layers[0].glow;
old.layers[0].type = 'нет такого';
localStorage.setItem('sheen-draft', JSON.stringify(old));
out.foreign = leftDraft(schema);
localStorage.setItem('sheen-draft', '{сломан');
out.broken = leftDraft(schema);
dropDraft();
out.dropped = leftDraft(schema);

// Сохранить и остаться, правки во время сохранения, удаление из списка
const shot = p.shot();
p.markSaved('u2', shot);
out.saved = [p.id, p.dirty];
p.layers[0].start = 0.2;
out.edited = p.dirty;
p.markSaved('u2', p.shot());
p.rename('m');
out.renamed = p.dirty;
p.detach();
out.detached = [p.id, p.dirty];
out.pasted = [p.paste(Array(schema.max_layers + 4).fill(fresh('fire'))), p.layers.length, p.full];
p.dispose();
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> dict:
    folder = tmp_path_factory.mktemp("tools")
    (folder / "schema.json").write_text(json.dumps(sheen_builder_schema(lang="ru")), encoding="utf-8")
    script = folder / "check.mjs"
    script.write_text(_SCRIPT % tuple((MOCKUP / f"{m}.js").as_uri() for m in
                                      ("sheen-tools", "sheen-pattern", "sheen-draft")), encoding="utf-8")
    proc = subprocess.run(["node", str(script), str(folder / "schema.json")],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_random_layers_pass_python_unchanged(out) -> None:
    for layers in out["random"]:
        clean = sb.clean_spec({"layers": layers})["layers"]
        assert len(clean) == len(layers) > 0
        for got, sent in zip(clean, layers):
            assert {k: got[k] for k in sent if k in got} == pytest.approx({k: v for k, v in sent.items() if k in got})
    assert len({json.dumps(x) for x in out["random"]}) == len(out["random"])
    assert out["again"], "одно зерно - один узор"


def test_random_pattern_is_never_blank(out) -> None:
    for layers in out["random"]:
        pics = np.stack(sb.render({"layers": layers, "quality": "low"}, 13, 4.0))[..., :3]
        assert pics.max() > 90, [(x["type"], x["fill"], x["color"]) for x in layers]


def test_colours_and_timing_of_the_whole_pattern(out) -> None:
    assert out["hue"] == ["#00ff00", "#0000ff", "#808080", "#2a6bff"]
    assert out["recolour"] == ["#111111", "#222222", "#111111", "#ffffff"]      # маска цвета не берёт
    assert out["rotate"] == ["#00ff00", "#0000ff", "#ff0000"]
    assert out["stagger"] == [[0.5, 1], [0.25, 0.75], [0, 0.5]]
    assert out["turn"] == [[0.667, 1], [0.333, 0.667], [0, 0.333]]
    assert out["one"] == [[[0, 1]], [[0, 1]]] and out["none"] == [[], [], []]
    assert out["back"] == [[0.6, 0.9, "yes"]] and out["twice"]
    assert out["snap"] == [0.4, 0.45]
    assert out["beats"] == [[0, 0.25, 0.5, 0.75, 1], []]
    assert out["tap"] == [120, 150, 0]
    assert out["untouched"], "правка меняет слои на месте: отмена вернёт не то"


def test_draft_survives_and_foreign_one_is_ignored(out) -> None:
    assert out["draft"] == ["u1", "n", 3, 0.5, [[0, 1]] * 3]
    assert out["was"] == 0 and out["filled"] == 0
    assert out["foreign"] is None and out["broken"] is None and out["dropped"] is None


def test_saved_state_follows_the_library(out) -> None:
    assert out["saved"] == ["u2", False] and out["edited"] and not out["renamed"]
    assert out["detached"] == ["", True]
    assert out["pasted"] == [sb.MAX_LAYERS - 3, sb.MAX_LAYERS, True]
