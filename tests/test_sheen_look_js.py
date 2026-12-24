"""
Цвет блеска в форме эффекта

Один ряд «Цвет» заменяет три поля эффекта. Ошибка в переводе молчит: форма
выглядит верно, а в материал уходит другой цвет
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.services import sheen_palette as pal

MOCKUP = Path("frontend/mockup").resolve()

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")

_SCRIPT = """
import { colorMode, colorModes, lookOf, setColorMode } from %r;
import { blendSheen } from %r;
const out = { trip: {}, stale: [] };
const base = { tint: 'own', dark: 'off', color_mode: 'solid', color: '#ff8000', bright: 1, speed: 3 };
for (const [kind, pattern] of [['game', 'game'], ['ready', 'p_two'], ['own', 'u0123abcd']]) {
  out.trip[kind] = colorModes(kind).map((mode) => {
    const values = { ...base, pattern };
    setColorMode(values, mode);
    return [mode, colorMode(values)];
  });
}
// Режим остался от прошлого узора, а у этого такого выбора нет
out.stale.push(colorMode({ ...base, pattern: 'game', dark: 'on' }));
out.stale.push(colorMode({ ...base, pattern: 'u0123abcd', color_mode: 'rainbow' }));
const px = (look) => { const d = [200, 100, 50, 255]; blendSheen(d, look); return d; };
out.color = px(lookOf({ ...base, pattern: 'p_two', color: '#ff8000' }, [1, 1, 1], 0));
out.black = px(lookOf({ ...base, pattern: 'p_two', dark: 'on' }, [1, 1, 1], 0));
out.cold = px(lookOf({ ...base, pattern: 'u0123abcd' }, [0, 1, 1], 0));
out.mixed = px(lookOf({ ...base, pattern: 'u0123abcd', bright: 0.5 }, [1, 20, 1], 0));
console.log(JSON.stringify(out));
"""


def test_color_row_round_trips_and_paints(tmp_path) -> None:
    script = tmp_path / "check.mjs"
    script.write_text(_SCRIPT % ((MOCKUP / "sheen-look.js").as_uri(),
                                 (MOCKUP / "sheen-frames.js").as_uri()), encoding="utf-8")
    done = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)

    for kind, pairs in out["trip"].items():
        assert all(want == got for want, got in pairs), (kind, pairs)
    assert [m for m, _ in out["trip"]["game"]] == ["solid", "rainbow", "bought"]
    assert out["stale"] == ["solid", "solid"]
    half = float(pal.linear(np.float32(128 / 255)))
    for name, tint, cover in (("color", (1, half, 0), 1), ("black", (0, 0, 0), 1),
                              ("cold", (0, 1, 1), 1), ("mixed", (0.5, 10, 0.5), 10)):
        light = pal.linear(np.float32([200, 100, 50]) / 255)
        alpha = min(1.0, light[0] * cover)
        want = pal.srgb(np.float32(alpha * np.minimum(1, light * tint) + (1 - alpha) * 0.05))
        # Холст кладёт цвет поверх оружия в sRGB
        got = (np.clip(out[name][:3], 0, 255) / 255 * alpha
               + float(pal.srgb(np.float32(0.05))) * (1 - alpha))
        assert out[name][3] == pytest.approx(alpha * 255, abs=1), name
        assert got == pytest.approx(want, abs=0.01), name
