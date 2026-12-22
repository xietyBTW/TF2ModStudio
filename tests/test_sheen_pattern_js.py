"""Состояние узора в конструкторе блеска: история правок и порядок слоёв"""

import json
import subprocess
from pathlib import Path

import numpy as np

from src.services import sheen_builder as sb

MODULE = Path(__file__).resolve().parents[1] / "frontend" / "mockup" / "sheen-pattern.js"

_SCRIPT = """
import { SheenPattern } from %r;
const schema = { max_layers: 8, types: [
  { id: 'stripe', label: 'S', defaults: { type: 'stripe', start: 0, end: 0.9, color: '#ffffff', fill: 'solid', blend: 'max' } },
  { id: 'clouds', label: 'C', defaults: { type: 'clouds', start: 0, end: 0.9, color: '#ffffff', fill: 'solid', blend: 'max', seed: 1 } }] };
const p = new SheenPattern(schema, { name: 'n', layers: [{ type: 'stripe' }], length: 2.5, quality: 'medium' });
const out = { fresh: p.dirty };
p.length = 6; p.quality = 'high'; p.flush();
out.edited = p.dirty;
p.travel(-1);
out.undone = [p.length, p.quality, p.dirty];
p.travel(1);
out.redone = [p.length, p.quality];
p.travel(-1);
p.add('clouds');
out.order = p.layers.map((l) => l.type);
out.selected = p.selected;
p.needs = [[], ['warm']];
out.clash = [p.clashes(true), p.clashes(false)];
p.selected = 1;
out.alone = p.clashes(true);
p.remove(0); p.remove(0);
out.empty = [p.layers.length, p.current === undefined];
p.travel(-1); p.travel(1); p.travel(-1);
out.back = p.selected;
p.dispose();
const q = new SheenPattern(schema, { name: 'q', length: 2, quality: 'low',
  layers: [{ ...schema.types[1].defaults, blend: 'mask' }, { ...schema.types[0].defaults, color: '#2a6bff' }] });
q.add('stripe'); q.add('stripe'); q.add('clouds', 'a.png');
out.added = q.layers.slice(0, 3).map((l) => [l.type, l.color, l.start, l.end, l.seed ?? 0, l.image ?? '']);
out.names = q.layers.map((l, i) => q.layerName(i));
q.dispose();
console.log(JSON.stringify(out));
"""


def test_history_order_and_colour_clash(tmp_path) -> None:
    script = tmp_path / "check.mjs"
    script.write_text(_SCRIPT % MODULE.as_uri(), encoding="utf-8")
    done = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)

    assert (out["fresh"], out["edited"]) == (False, True)
    # Длина и качество отменяются вместе со слоями
    assert out["undone"] == [2.5, "medium", False]
    assert out["redone"] == [6, "high"]
    assert out["order"] == ["clouds", "stripe"] and out["selected"] == 0
    assert out["clash"] == [True, False] and out["alone"] is False
    # Цвет от видимого слоя, а не от маски; второй такой же сдвинут по времени
    assert out["added"] == [["clouds", "#2a6bff", 0.2, 1, 2, "a.png"],
                            ["stripe", "#2a6bff", 0.4, 1, 0, ""],
                            ["stripe", "#2a6bff", 0.2, 1, 0, ""]]
    assert out["names"] == ["C 2", "S 3", "S 2", "C", "S"]
    assert out["empty"] == [0, True] and out["back"] == 0


def test_new_mask_layer_cuts_what_is_below() -> None:
    """Новый слой встаёт первым, и маска там меняет узор"""
    stripe, mask = sb.new_layer("stripe"), {**sb.new_layer("clouds"), "blend": "mask"}
    plain, masked = (np.stack(sb.render({"layers": ls}, 20, 3.0, "low"))
                     for ls in ([stripe], [mask, stripe]))
    assert not np.array_equal(plain, masked)


def test_schema_main_fields_and_colours() -> None:
    from src.app.api.sheen import sheen_builder_schema

    schema = sheen_builder_schema(lang="ru")
    for kind in schema["types"]:
        assert set(kind["main"]) <= {f["key"] for f in kind["fields"]}, kind["id"]
    assert {c["cold"] for c in schema["colours"]} == {True, False}


def test_preview_tells_what_each_layer_needs(tmp_path) -> None:
    white = sb.new_layer("stripe")
    blue = {**sb.new_layer("flash"), "color": "#2a6bff"}
    mask = {**sb.new_layer("clouds"), "blend": "mask"}
    res = sb.preview({"layers": [mask, blue, white], "quality": "low"}, 10, 3.0, tmp_path)
    assert res["needs"] == [[], ["cold"], ["warm"]] and res["lost"] == [1]


def test_game_layer_repeats_the_game_mask(monkeypatch) -> None:
    """60 кадров прохода - те же кадры, что у маски игры, байт в байт"""
    from src.services import sheen_game_mask

    film = np.random.default_rng(1).integers(0, 217, (60, 128, 128), np.uint8)
    film[0] = 0
    monkeypatch.setattr(sheen_game_mask, "_film", film)
    out = np.stack(sb.render(sb.GAME_PRESET["spec"], 60, 1.0, "medium"))
    assert out.shape[1:3] == (128, 128)
    assert np.abs(out[..., 0].astype(int) - film).max() <= 1


def _gif(path, times=(200, 200, 400)):
    """Кадр k - белый столбец в k-й четверти"""
    from PIL import Image

    pics = []
    for k in range(len(times)):
        arr = np.zeros((32, 128, 3), np.uint8)
        arr[:, k * 32:(k + 1) * 32] = 255
        pics.append(Image.fromarray(arr))
    pics[0].save(path, save_all=True, append_images=pics[1:], duration=list(times), loop=0)
    return str(path)


def _columns(spec, count):
    """Какой столбец светится в каждом кадре маски"""
    frames = sb.render({"layers": [spec]}, count, 4.0, "low")[1:]
    return [int(f[..., 0].sum(0).argmax()) * 4 // f.shape[1] for f in frames]


def test_gif_plays_at_its_own_speed(tmp_path) -> None:
    layer = {**sb.new_layer("image"), "image": _gif(tmp_path / "a.gif"),
             "mode": "still", "fade": 0, "end": 1.0}
    # 2 с прохода по 25 кадров, круг гифки 0.8 с: 5 + 5 + 10 кадров
    cols = _columns(layer, 52)
    assert cols[:21] == [0] * 5 + [1] * 5 + [2] * 10 + [0]
    span = _columns({**layer, "play": "span"}, 42)
    assert (span[0], span[-1]) == (0, 2) and span == sorted(span)


def test_preview_tells_which_pictures_move(tmp_path) -> None:
    from PIL import Image

    Image.new("RGB", (8, 8), "white").save(tmp_path / "b.gif")
    layers = [{**sb.new_layer("image"), "image": image}
              for image in (_gif(tmp_path / "a.gif"), str(tmp_path / "b.gif"), "")]
    res = sb.preview({"layers": [*layers, sb.new_layer("stripe")], "quality": "low"},
                     6, 3.0, tmp_path / "out")
    assert res["moving"] == [True, False, False, False]


_RESIZE = """
import { resizeFrame } from %r;
const g = { cx: 150, cy: 50, hw: 60, hh: 20, a: 0, W: 300, H: 100 };
const at = (f, [sx, sy], a = 0) => [f.cx + sx * f.hw * Math.cos(a) - sy * f.hh * Math.sin(a),
                                    f.cy + sx * f.hw * Math.sin(a) + sy * f.hh * Math.cos(a)];
const out = { side: resizeFrame(g, [1, 0], 40, 30), corner: resizeFrame(g, [-1, -1], -20, -10) };
out.keep = resizeFrame(g, [1, 1], 60, 0, true);
out.tiny = resizeFrame(g, [1, 0], -900, 0);
const r = { ...g, a: 0.7 };
out.fixed = [[1, 0], [0, -1], [1, 1], [-1, 1]].flatMap((s) => [[25, -14], [-400, 300], [900, 900]].map(([x, y]) => {
  const to = resizeFrame(r, s, x, y);
  const [a, b] = [r, to].map((f) => at(f, [-s[0], -s[1]], 0.7));
  return [Math.hypot(a[0] - b[0], a[1] - b[1]), to.cx >= -1e-6 && to.cx <= 300.001 && to.cy >= -1e-6 && to.cy <= 100.001];
}));
console.log(JSON.stringify(out));
"""


def test_frame_resize_keeps_the_opposite_side(tmp_path) -> None:
    script = tmp_path / "check.mjs"
    script.write_text(_RESIZE % MODULE.with_name("sheen-resize.js").as_uri(), encoding="utf-8")
    done = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["side"] == {"cx": 170, "cy": 50, "hw": 80, "hh": 20}
    assert out["corner"] == {"cx": 140, "cy": 45, "hw": 70, "hh": 25}
    assert out["keep"]["hw"] / out["keep"]["hh"] == 3 and out["keep"]["hw"] == 90
    assert out["tiny"]["hw"] == 4
    assert all(gap < 1e-6 and inside for gap, inside in out["fixed"])


def test_picture_width_and_height_apart(tmp_path) -> None:
    from PIL import Image

    Image.new("RGB", (40, 40), "white").save(tmp_path / "a.png")
    layer = {**sb.new_layer("image"), "image": str(tmp_path / "a.png"),
             "mode": "still", "fade": 0, "end": 1.0}

    def size(**kw):
        lit = sb.render({"layers": [{**layer, **kw}]}, 4, 4.0, "low")[1][..., 0] > 100
        return int(lit.any(0).sum()), int(lit.any(1).sum())

    assert size() == (64, 64)                       # маска 256x64
    assert size(wide=2.0) == (128, 64)
    assert size(tall=0.5) == (64, 32)
