"""Бегущая текстура (viewer_scroll.js) через Node. Пропускается без node"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path("src/static/js/viewer_scroll.js").resolve()

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")


def _offset(rate, angle, sec):
    code = (f"import {{ scrollOffset }} from '{MODULE.as_uri()}';"
            f"console.log(JSON.stringify(scrollOffset([{rate}, {angle}], {sec})))")
    out = subprocess.run(["node", "--input-type=module", "-e", code],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_scroll_wraps_and_follows_the_angle():
    along_u = _offset(0.5, 0, 3)
    assert round(along_u["u"], 6) == 0.5 and round(along_u["v"], 6) == 0
    # V у three.js смотрит вверх, у Source вниз
    assert round(_offset(0.25, 90, 1)["v"], 6) == 0.75
    assert 0 <= _offset(-0.3, 45, 1234.5)["u"] < 1
