"""Имена, которых в модуле нет. Python находит их только при вызове: снимок
обложки мода падал на `Path`, а страница молча оставалась без него"""

import builtins
import symtable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KNOWN = set(dir(builtins)) | {'__file__', '__path__', '__class__'}


def _undefined(source: str, name: str) -> set:
    top = symtable.symtable(source, name, 'exec')
    found, scopes = set(), [top]
    defined = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported()}
    while scopes:
        scope = scopes.pop()
        scopes += scope.get_children()
        # `global x` с присваиванием внутри функции заводит имя модуля
        defined |= {s.get_name() for s in scope.get_symbols()
                    if s.is_declared_global() and s.is_assigned()}
        found |= {s.get_name() for s in scope.get_symbols()
                  if s.is_referenced() and s.is_global() and not s.is_local()}
    return found - defined - KNOWN


def test_the_check_sees_a_missing_import():
    assert _undefined('def f():\n    return Path("x")\n', 'm') == {'Path'}
    assert _undefined('from pathlib import Path\ndef f():\n    return Path("x")\n', 'm') == set()


def test_no_undefined_names_in_the_app():
    bad = {}
    for path in [*ROOT.glob('src/**/*.py'), *ROOT.glob('frontend/*.py'), ROOT / 'main.py']:
        source = path.read_text(encoding='utf-8-sig')
        names = _undefined(source, str(path)) if 'import *' not in source else set()
        if names:
            bad[path.relative_to(ROOT).as_posix()] = sorted(names)
    assert not bad
