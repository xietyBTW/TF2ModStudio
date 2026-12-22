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

import pytest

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
out.color = px(lookOf({ ...base, pattern: 'p_two', color: '#ff0000' }, 'warm', 0));
out.black = px(lookOf({ ...base, pattern: 'p_two', dark: 'on' }, 'warm', 0));
out.cold = px(lookOf({ ...base, pattern: 'u0123abcd' }, 'cold', 0));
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
    # Непрозрачность - красный канал маски, цвет - маска на оттенок
    assert out["color"] == [200, 0, 0, 200]
    assert out["black"] == [0, 0, 0, 200]
    assert out["cold"] == [0, 100, 50, 200]
