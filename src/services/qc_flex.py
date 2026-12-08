"""
Флексы в QC: вырезать секцию, которую studiomdl не принимает

Crowbar пишет часть флексов так, что обратно они не собираются: имя
контроллера из двух через «+», строка правила без имени («% = ...»), правило
на базис, которого нет. Мод без мимики лучше сорванной сборки
"""

from __future__ import annotations

import re
from typing import List

_CONTROLLER = re.compile(r'^\s*flexcontroller\s+(\S+)', re.IGNORECASE)
_LINE = re.compile(r'^\s*(?:flexcontroller|localvar|%)', re.IGNORECASE)
_FILE = re.compile(r'^\s*flexfile\b', re.IGNORECASE)


def unsafe(lines: List[str]) -> bool:
    """Есть ли контроллер с операторным символом (+ - * /) в имени: studiomdl
    читает его как выражение и падает с «unknown controller»"""
    found = (_CONTROLLER.match(line) for line in lines)
    return any(m and any(ch in m.group(1) for ch in '+-*/') for m in found)


def without(lines: List[str]) -> List[str]:
    """Строки QC без flexfile, flexcontroller, localvar и правил %"""
    out: List[str] = []
    i = 0
    while i < len(lines):
        if _FILE.match(lines[i]):
            i = _after_block(lines, i + 1)
        else:
            if not _LINE.match(lines[i]):
                out.append(lines[i])
            i += 1
    return out


def _after_block(lines: List[str], i: int) -> int:
    """Номер строки за блоком { ... }, если он начинается с `i`"""
    start = i
    while i < len(lines) and (not lines[i].strip() or lines[i].strip().startswith('//')):
        i += 1
    if i >= len(lines) or not lines[i].strip().startswith('{'):
        return start
    depth = 0
    while i < len(lines):
        depth += lines[i].count('{') - lines[i].count('}')
        i += 1
        if depth <= 0:
            break
    return i


def drop(qc_path: str) -> bool:
    """Вырезает флексы из файла. False - вырезать нечего"""
    with open(qc_path, encoding='utf-8') as f:
        lines = f.readlines()
    left = without(lines)
    if left == lines:
        return False
    with open(qc_path, 'w', encoding='utf-8') as f:
        f.writelines(left)
    return True
