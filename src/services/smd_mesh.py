"""
Треугольники SMD массивами numpy: один разбор для OBJ и для сцен

Строка вершины: кость  x y z  nx ny nz  u v  [число связей, пары кость-вес].
Хвост со связями необязателен: без него вершина целиком на первой кости
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from itertools import chain
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.services import smd_pose
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

_START = re.compile(r"^[ \t]*triangles\b", re.MULTILINE | re.IGNORECASE)
_END = re.compile(r"^[ \t]*end[ \t\r]*$", re.MULTILINE | re.IGNORECASE)
#: Кость, точка, нормаль и развёртка есть у каждой вершины
_FIXED = 9
#: Связей с костями у одной вершины: движок берёт три самые сильные
_LINKS = 32


@dataclass
class Triangles:
    """Вершины подряд, по три на треугольник"""
    pos: np.ndarray       # (3T, 3)
    nrm: np.ndarray       # (3T, 3)
    uv: np.ndarray        # (3T, 2)
    bones: np.ndarray     # (3T, K) номера костей
    weights: np.ndarray   # (3T, K), у пустой связи 0
    rest: Optional[np.ndarray] = None   # точки до `pose`, None - позы не было

    def __len__(self) -> int:
        """Число треугольников"""
        return len(self.pos) // 3

    def take(self, rows: np.ndarray) -> "Triangles":
        return Triangles(self.pos[rows], self.nrm[rows], self.uv[rows],
                         self.bones[rows], self.weights[rows],
                         None if self.rest is None else self.rest[rows])


def section(text: str) -> Optional[Tuple[int, int]]:
    """Где в тексте SMD лежат треугольники: от слова triangles до строки end"""
    start = _START.search(text)
    end = _END.search(text, start.end()) if start else None
    return (start.end(), end.start()) if end else None


def is_row(line: str) -> bool:
    """Идёт ли строка секции в счёт: пустые и `//` studiomdl пропускает"""
    line = line.lstrip()
    return bool(line) and not line.startswith("//")


def triangle_lines(path: str) -> List[str]:
    """Строки секции triangles: материал и три вершины, по кругу"""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    span = section(text)
    if not span:
        return []
    lines = [row for line in text[slice(*span)].splitlines()
             if (row := line.strip()) and not row.startswith("//")]
    del lines[len(lines) // 4 * 4:]
    return lines


def read(path: str) -> Dict[str, Triangles]:
    """{материал: треугольники} в порядке первого появления"""
    lines = triangle_lines(path)
    if not lines:
        return {}
    names = lines[::4]
    del lines[::4]
    rows = [line.split() for line in lines]
    try:
        mesh = _vertices(rows)
    except ValueError:
        names, rows = _readable(names, rows)
        mesh = _vertices(rows)
    order = {name: n for n, name in enumerate(dict.fromkeys(names))}
    kind = np.repeat([order[name] for name in names], 3)
    out = {name: mesh.take(np.flatnonzero(kind == n)) for name, n in order.items()}
    logger.debug(f"SMD {os.path.basename(path)}: { {n: len(t) for n, t in out.items()} }")
    return out


def join(parts: Sequence[Triangles]) -> Triangles:
    if len(parts) == 1:
        return parts[0]
    wide = max(p.bones.shape[1] for p in parts)

    def padded(a: np.ndarray) -> np.ndarray:
        return np.pad(a, ((0, 0), (0, wide - a.shape[1])))
    return Triangles(*(np.concatenate([getattr(p, name) for p in parts])
                       for name in ("pos", "nrm", "uv")),
                     np.concatenate([padded(p.bones) for p in parts]),
                     np.concatenate([padded(p.weights) for p in parts]),
                     None if all(p.rest is None for p in parts) else
                     np.concatenate([p.pos if p.rest is None else p.rest for p in parts]))


def merge(meshes: Sequence[Dict[str, Triangles]]) -> Dict[str, Triangles]:
    """Меши нескольких SMD вместе: у общего материала треугольники подряд"""
    found: Dict[str, List[Triangles]] = {}
    for mesh in meshes:
        for name, tris in mesh.items():
            found.setdefault(name, []).append(tris)
    return {name: join(parts) for name, parts in found.items()}


def pose(mesh: Dict[str, Triangles], mats: Optional[dict], label: str) -> bool:
    """
    Двигает вершины по матрицам скиннинга (на месте), правила те же, что у
    `smd_pose.apply_to_vertex`

    Моделей в игре тысячи, все не проверить, и на незнакомой поза может
    разъехаться: тогда меш остаётся как был, а ответ - False
    """
    if not mats or not mesh:
        return False
    whole = join(list(mesh.values()))
    pos, nrm = _skinned(whole, mats)
    if not smd_pose.looks_sane(whole.pos, pos):
        logger.warning(f"SMD: поза {label} разъехалась, оставляем как в файле")
        return False
    start = 0
    for tris in mesh.values():
        stop = start + len(tris.pos)
        tris.rest = tris.pos
        tris.pos, tris.nrm = pos[start:stop], nrm[start:stop]
        start = stop
    logger.info(f"SMD: поза {label} применена ({len(pos)} вершин, {len(mats)} костей)")
    return True


def _skinned(tris: Triangles, mats: dict) -> Tuple[np.ndarray, np.ndarray]:
    # Последняя строка - для костей без матрицы: их связи не двигают вершину
    none = max(mats) + 1
    table = np.zeros((none + 1, 12))
    known = np.zeros(none + 1, bool)
    for bone, m in mats.items():
        table[bone], known[bone] = m, True
    bones = np.where((tris.bones < 0) | (tris.bones > none), none, tris.bones)
    weights = np.where(known[bones], tris.weights, 0.0)
    total = weights.sum(1)
    blend = np.einsum("vk,vkm->vm", weights, table[bones])
    blend /= np.where(total > 0, total, 1.0)[:, None]
    blend = blend.reshape(-1, 3, 4)
    pos = np.einsum("vij,vj->vi", blend[:, :, :3], tris.pos) + blend[:, :, 3]
    nrm = np.einsum("vij,vj->vi", blend[:, :, :3], tris.nrm)
    length = np.linalg.norm(nrm, axis=1)
    held = total > 0
    whole = held & (length > 1e-8)
    nrm = np.where(whole[:, None], nrm / np.where(whole, length, 1.0)[:, None], tris.nrm)
    return np.where(held[:, None], pos, tris.pos), nrm


def _readable(names: List[str], rows: List[List[str]]) -> Tuple[List[str], List[List[str]]]:
    """Без треугольников, у которых не прочиталась вершина"""
    fixed = [_repaired(row) for row in rows]
    good = [t for t in range(len(names)) if all(fixed[t * 3:t * 3 + 3])]
    return [names[t] for t in good], [row for t in good for row in fixed[t * 3:t * 3 + 3]]


def _repaired(row: List[str]) -> Optional[List[str]]:
    """Строка вершины без битого хвоста связей, None - битая сама"""
    for part in (row, row[:_FIXED]):
        try:
            if len(part) >= _FIXED and list(map(float, part)):
                return part
        except ValueError:
            continue
    return None


def _vertices(rows: List[List[str]]) -> Triangles:
    counts = np.fromiter(map(len, rows), int, len(rows))
    if counts.min(initial=_FIXED) < _FIXED:
        raise ValueError("short vertex row")
    values = np.array(list(map(float, chain.from_iterable(rows))) + [0.0, 0.0])
    start = np.cumsum(counts) - counts
    fixed = values[start[:, None] + np.arange(_FIXED)] if rows else np.zeros((0, _FIXED))
    last = len(values) - 2

    links = np.where(counts > _FIXED, values[np.minimum(start + _FIXED, last)], 0.0)
    room = (counts - _FIXED - 1) // 2
    links = np.where((links > 0) & (links <= room), links, 0.0).astype(int)
    links = links.clip(max=_LINKS)
    wide = max(1, int(links.max(initial=0)))
    at = np.minimum(start[:, None] + _FIXED + 1 + 2 * np.arange(wide), last)
    weights = np.where(np.arange(wide) < links[:, None], values[at + 1], 0.0).clip(0.0)
    bones = np.where(weights > 0, values[at], 0).astype(int)
    alone = ~weights.any(1)
    bones[alone, 0], weights[alone, 0] = fixed[alone, 0].astype(int), 1.0
    return Triangles(fixed[:, 1:4], fixed[:, 4:7], fixed[:, 7:9], bones, weights)


def parse_vertex(line: str) -> Optional[dict]:
    """Одна строка вершины словарём: для правок SMD, где важен номер строки.
    На целом меше `read` быстрее, на одной строке - наоборот"""
    row = line.split()
    try:
        values = [float(cell) for cell in row[:_FIXED]]
        parent = int(row[0])
    except (ValueError, IndexError):
        return None
    if len(values) < _FIXED:
        return None
    try:
        count = int(row[_FIXED]) if len(row) > _FIXED else 0
        tail = [(int(row[at]), float(row[at + 1]))
                for at in range(_FIXED + 1, _FIXED + 1 + 2 * count, 2)]
    except (ValueError, IndexError):
        tail = []
    return {"pos": tuple(values[1:4]), "nrm": tuple(values[4:7]), "uv": tuple(values[7:9]),
            "links": [link for link in tail if link[1] > 0.0] or [(parent, 1.0)]}
