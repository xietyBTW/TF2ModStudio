"""Каждый модуль страницы и вьювера разбирается: одна лишняя скобка - и
окно открывается пустым, а остальные тесты этого не видят"""

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted([*(ROOT / "frontend/mockup").glob("*.js"), *(ROOT / "src/static/js").glob("viewer_*.js")])


@pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")
def test_every_module_parses():
    def check(path):
        r = subprocess.run(["node", "--check", "--input-type=module"], input=path.read_bytes(),
                           capture_output=True)
        return f"{path.name}: {r.stderr.decode('utf-8', 'replace')[:400]}" if r.returncode else ""

    assert FILES
    with ThreadPoolExecutor(4) as pool:
        assert not [bad for bad in pool.map(check, FILES) if bad]
