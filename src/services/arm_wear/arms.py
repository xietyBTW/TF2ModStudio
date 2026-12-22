"""Меш рук класса: чтение и запись reference SMD с сохранением нетронутых строк"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

import numpy as np

from src.services import smd_pose


Links = List[Tuple[int, float]]
_MAX_LINKS = 3              # studiomdl берёт не больше трёх костей на вершину


@dataclass(frozen=True)
class Joint:
    name: str
    parent: int
    world: np.ndarray       # 4x4 позы покоя


@dataclass
class Body:
    """Один SMD модели рук. Углы треугольников подряд, как в Garment"""
    path: str
    head: str                             # всё до секции triangles
    joints: Dict[int, Joint]
    material: List[str]                   # по треугольникам
    rows: List[str]                       # строка SMD каждого угла
    position: np.ndarray                  # (3T, 3)
    normal: np.ndarray                    # (3T, 3)
    uv: np.ndarray                        # (3T, 2)
    links: List[Links]

    def move(self, corner: int, position: Sequence[float], links: Links) -> None:
        self.position[corner] = position
        self.links[corner] = links
        self.rows[corner] = row(position, self.normal[corner], self.uv[corner], links)

    def refine(self, wanted: Callable[[np.ndarray, np.ndarray], np.ndarray], passes: int = 3) -> None:
        """Делит пополам рёбра, на которые указал `wanted(начала, концы)`

        Решение зависит только от концов ребра, поэтому соседние треугольники
        делятся одинаково и щелей между ними нет
        """
        for _ in range(passes):
            start = np.arange(len(self.rows))
            end = start - start % 3 + (start + 1) % 3
            cut = wanted(self.position[start], self.position[end]).reshape(-1, 3)
            if not cut.any():
                return
            self._split(cut)

    def _split(self, cut: np.ndarray) -> None:
        corners: List[int] = []             # углы новых треугольников: свои и середины
        material: List[str] = []
        halves: List[Tuple[int, int]] = []
        count = len(self.rows)
        for t, sides in enumerate(cut):
            at = [3 * t, 3 * t + 1, 3 * t + 2]
            mid = [-1, -1, -1]
            for k in np.flatnonzero(sides):
                mid[k] = count + len(halves)
                halves.append((at[k], at[(k + 1) % 3]))
            parts = _parts(at, mid)
            corners += [c for part in parts for c in part]
            material += [self.material[t]] * len(parts)
        a, b = np.array(halves).T
        normal = self.normal[a] + self.normal[b]
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
        position = (self.position[a] + self.position[b]) / 2
        uv = (self.uv[a] + self.uv[b]) / 2
        links = [blend_links([(self.links[i], 1.0), (self.links[j], 1.0)]) for i, j in halves]
        rows = self.rows + [row(*p) for p in zip(position, normal, uv, links)]
        every = self.links + links
        self.position = np.concatenate([self.position, position])[corners]
        self.normal = np.concatenate([self.normal, normal])[corners]
        self.uv = np.concatenate([self.uv, uv])[corners]
        self.rows = [rows[c] for c in corners]
        self.links = [every[c] for c in corners]
        self.material = material


def _parts(at: Sequence[int], mid: Sequence[int]) -> List[Tuple[int, int, int]]:
    """Треугольник по разрезанным рёбрам: `mid[k]` - середина ребра k, k+1"""
    count = sum(m >= 0 for m in mid)
    if count == 0:
        return [tuple(at)]
    if count == 3:
        return [(at[0], mid[0], mid[2]), (mid[0], at[1], mid[1]), (mid[2], mid[1], at[2]), tuple(mid)]
    # Поворот, при котором разрезано первое ребро, а целое - последнее
    k = next(k for k in range(3) if mid[k] >= 0 and (count == 1 or mid[(k + 1) % 3] >= 0))
    a, b, c = (at[(k + i) % 3] for i in range(3))
    m, n = mid[k], mid[(k + 1) % 3]
    if count == 1:
        return [(a, m, c), (m, b, c)]
    return [(a, m, c), (m, n, c), (m, b, n)]


def blend_links(pairs: Sequence[Tuple[Links, float]]) -> Links:
    """Веса нескольких вершин одним списком: три главные кости, сумма 1"""
    total: Dict[int, float] = {}
    for links, share in pairs:
        for b, w in links:
            if w * share > 0:
                total[int(b)] = total.get(int(b), 0.0) + float(w * share)
    best = sorted(total.items(), key=lambda p: (-p[1], p[0]))[:_MAX_LINKS]
    whole = sum(w for _b, w in best)
    return [(b, w / whole) for b, w in best]


def row(position, normal, uv, links: Links) -> str:
    """Угол треугольника строкой SMD"""
    values = " ".join(f"{v:.6f}" for v in (*position, *normal, *uv))
    return f"  {links[0][0]} {values} {len(links)} " + " ".join(f"{b} {w:.6f}" for b, w in links)


def read(path: str) -> Body:
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    at = next(i for i, line in enumerate(lines) if line.strip() == "triangles")
    material: List[str] = []
    rows: List[str] = []
    i = at + 1
    while i + 3 < len(lines) and lines[i].strip() != "end":
        material.append(lines[i].strip())
        rows += lines[i + 1:i + 4]
        i += 4
    numbers = [r.split() for r in rows]
    values = np.array([n[1:9] for n in numbers], float).reshape(-1, 8)
    return Body(path=str(path), head="\n".join(lines[:at]) + "\n", joints=_joints(path),
                material=material, rows=rows, position=values[:, :3], normal=values[:, 3:6],
                uv=values[:, 6:], links=[_links(n) for n in numbers])


def write(body: Body, keep: np.ndarray, extra: Sequence[str] = ()) -> None:
    """`keep` - какие треугольники оставить, `extra` - готовые блоки новых"""
    out = [body.head, "triangles\n"]
    for t in np.flatnonzero(keep):
        out.append("\n".join([body.material[t], *body.rows[3 * t:3 * t + 3]]) + "\n")
    out += [block + "\n" for block in extra]
    Path(body.path).write_text("".join([*out, "end\n"]), encoding="utf-8")


def _links(parts: Sequence[str]) -> Links:
    """Без списка весов угол целиком на кости из начала строки"""
    count = int(parts[9]) if len(parts) > 9 else 0
    found = [(int(parts[10 + 2 * k]), float(parts[11 + 2 * k])) for k in range(count)]
    rest = 1.0 - sum(w for _b, w in found)
    if rest > 1e-4:
        found.append((int(parts[0]), rest))
    return found


def _joints(path: str) -> Dict[int, Joint]:
    table = smd_pose.parse_node_table(path)
    worlds = smd_pose.world_matrices({b: p for b, (_n, p) in table.items()}, smd_pose.parse_frame0(path))
    out = {}
    for b, (name, parent) in table.items():
        if b in worlds:
            m = np.eye(4)
            m[:3] = np.array(worlds[b]).reshape(3, 4)
            out[b] = Joint(name, parent, m)
    return out
