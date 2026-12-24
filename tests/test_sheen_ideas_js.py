"""Подборка «Вариантов» конструктора блеска, через Node

Предложение должно открыться тем, что обещала плитка, заметно менять узор и
не трогать направление слоёв"""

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
import { ideasFor } from %r;
const schema = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const kinds = schema.types.map((x) => ({ id: `kind:${x.id}`, spec: { layers: [x.defaults], finish: {} } }));
const out = [...schema.presets, ...kinds].map(({ id, spec }) => {
  const base = { layers: spec.layers, finish: spec.finish || {} };
  const before = JSON.stringify(base);
  const deck = () => ideasFor(base, schema, (i) => `L${i}`, 5);
  const groups = deck();
  return { id, base, groups, same: JSON.stringify(deck()) === JSON.stringify(groups), kept: JSON.stringify(base) === before };
});
const full = { layers: Array(schema.max_layers).fill(schema.types[0].defaults), finish: {} };
console.log(JSON.stringify({ out, full: ideasFor(full, schema, String, 5).map((g) => g.id) }));
"""

#: Их предложения не меняют: перевернуть слой человек может и сам
_AIM = ("angle", "turn", "mirror", "reverse", "way", "at_x", "at_y", "pos_x", "pos_y")


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> dict:
    folder = tmp_path_factory.mktemp("ideas")
    (folder / "schema.json").write_text(json.dumps(sheen_builder_schema(lang="ru")), encoding="utf-8")
    script = folder / "check.mjs"
    script.write_text(_SCRIPT % (MOCKUP / "sheen-ideas.js").as_uri(), encoding="utf-8")
    proc = subprocess.run(["node", str(script), str(folder / "schema.json")],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_ideas_pass_python_unchanged_and_never_turn_a_layer(made) -> None:
    for case in made["out"]:
        assert case["same"] and case["kept"], case["id"]
        for group in case["groups"]:
            for idea in group["items"]:
                where = case["id"], group["id"], idea["label"]
                sent = idea["spec"]
                clean = sb.clean_spec(sent)
                assert len(clean["layers"]) == len(sent["layers"]), where
                for got, layer in zip(clean["layers"], sent["layers"]):
                    assert {k: got[k] for k in layer if k in got} == pytest.approx(
                        {k: v for k, v in layer.items() if k in got}), where
                assert {k: v for k, v in sent["finish"].items() if v} == pytest.approx(clean.get("finish", {})), where
                kept = [x for x in sent["layers"] if any(
                    all(x.get(k) == y.get(k) for k in _AIM) and x["type"] == y["type"] for y in case["base"]["layers"])]
                assert len(kept) >= len(case["base"]["layers"]), where


def test_every_pattern_has_something_to_offer(made) -> None:
    for case in made["out"]:
        sizes = {g["id"]: len(g["items"]) for g in case["groups"]}
        assert {"accent", "look", "mix"} <= set(sizes), (case["id"], sizes)
        # У заливки и кадров игры формы нет, движется у заливки только цвет
        if {x["type"] for x in case["base"]["layers"]} - {"game", "fill"}:
            assert sizes["form"] >= 3 and sizes["move"] >= 3, (case["id"], sizes)
        for group in case["groups"]:
            labels = [x["label"] for x in group["items"]]
            assert all(labels) and len(set(labels)) == len(labels), (case["id"], group["id"], labels)
    assert "accent" not in made["full"], "слоёв больше нельзя, а предложение добавить есть"


def test_shown_ideas_are_visible_and_differ_from_the_pattern(made) -> None:
    """Первые три плитки каждого раздела у каждого шаблона"""
    def frames(spec):
        return np.stack(sb.render({**spec, "quality": "low"}, 17, 4.0)).astype(int)[..., :3]

    weak = []
    # Игровой маски и картинки в тесте нет
    for case in [x for x in made["out"] if x["id"] not in ("game", "kind:game", "kind:image")][::3]:
        base = frames(case["base"])
        for group in case["groups"]:
            for idea in group["items"][:3]:
                pics = frames(idea["spec"])
                changed = (np.abs(pics - base).max(axis=-1) > 24).mean()
                if pics.max() < 90 or changed < 0.004:
                    weak.append((case["id"], idea["label"], int(pics.max()), round(float(changed), 4)))
    assert not weak, weak
