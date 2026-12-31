"""Незаметная замена модели на месте (viewer_swap.js), через Node"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1] / "src" / "static" / "js" / "viewer_swap.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")

_SCRIPT = """
import { createSwap } from %r;
const mesh = (map) => ({ isMesh: true, visible: true, material: { map } });
let parts = null, clock = 0;
const swap = createSwap(() => parts && { traverse: (run) => parts.forEach(run) }, () => clock);
const out = [swap.waits()];
swap.start(); out.push(swap.waits());
parts = [mesh(1), mesh(null)]; out.push(swap.waits());
parts = [mesh(1), mesh(2)]; out.push(swap.waits(), swap.on);
swap.start(); parts = [mesh(null)]; clock = 5000; out.push(swap.waits());
swap.start(); swap.stop(); out.push(swap.waits());
console.log(JSON.stringify(out));
"""


def test_old_frame_stays_until_every_mesh_has_a_picture():
    script = _SCRIPT % MODULE.as_uri()
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    # Не просили, модели нет, раскрашена не вся, вся, больше не ждёт, вышло время, передумали
    assert json.loads(out.stdout) == [False, True, True, False, False, False, False]
