"""Сетки брелка: шнурок, цепь, кольцо и встроенные подвески

Всё строится в осях кости (`world` 4x4 в осях модели), вершина привязана к
костям по ИМЕНАМ: номера узлов знает только запись SMD. Ось кости +Z смотрит
вдоль подвеса вниз, как у jigglebone
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Sequence, Tuple

import numpy as np

Links = List[Tuple[str, float]]
Vertex = Tuple[np.ndarray, np.ndarray, Tuple[float, float], Links]
UV = (0.5, 0.5)     # текстура брелка одноцветная

#: Звено цепи: полукруги радиуса A, прямая S между ними, проволока R (юниты)
LINK_A, LINK_S, LINK_R = 0.13, 0.22, 0.045
LINK_PITCH = LINK_S + 2 * LINK_A - 2 * LINK_R      # центр к центру у сцеплённых
CORD_RADIUS = 0.06
RING_WIRE = 0.06


@dataclass
class Mesh:
    triangles: List[Tuple[str, List[Vertex]]] = field(default_factory=list)

    def add(self, material: str, pts, nrms, links3: Sequence[Links], uvs=(UV, UV, UV)) -> None:
        self.triangles.append((material, [(np.asarray(pts[i], float), np.asarray(nrms[i], float),
                                           tuple(uvs[i]), list(links3[i])) for i in range(3)]))

    def flat(self, material: str, pts, links: Links) -> None:
        p = [np.asarray(x, float) for x in pts]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        n = n / (np.linalg.norm(n) or 1.0)
        self.add(material, p, [n, n, n], [links] * 3)


def _pt(world, local) -> np.ndarray:
    return (world @ np.append(np.asarray(local, float), 1.0))[:3]


def _dir(world, local) -> np.ndarray:
    return world[:3, :3] @ np.asarray(local, float)


def cord(mesh: Mesh, material: str, worlds: Sequence[np.ndarray], bones: Sequence[str],
         end: np.ndarray, sides: int = 8) -> None:
    """Трубка через начала костей до `end`; на сгибе вершины делят две кости"""
    frames = list(worlds) + [end]
    weights = ([[(bones[0], 1.0)]] + [[(a, 0.5), (b, 0.5)] for a, b in zip(bones, bones[1:])]
               + [[(bones[-1], 1.0)]])
    for i in range(len(frames) - 1):
        rings = []
        for w in (frames[i], frames[i + 1]):
            row = []
            for k in range(sides):
                t = 2 * math.pi * k / sides
                d = np.array([math.cos(t), math.sin(t), 0.0])
                row.append((_pt(w, d * CORD_RADIUS), _dir(w, d)))
            rings.append(row)
        l0, l1 = weights[i], weights[i + 1]
        for k in range(sides):
            m = (k + 1) % sides
            (p0, n0), (p1, n1) = rings[0][k], rings[1][k]
            (p2, n2), (p3, n3) = rings[1][m], rings[0][m]
            mesh.add(material, [p0, p1, p2], [n0, n1, n2], [l0, l1, l1])
            mesh.add(material, [p0, p2, p3], [n0, n2, n3], [l0, l1, l0])


def loop(mesh: Mesh, material: str, world: np.ndarray, center_z: float, roll: float,
         links: Links, a: float = LINK_A, s: float = LINK_S, wire: float = LINK_R,
         arc: int = 4, sides: int = 6) -> None:
    """Овальное звено в плоскости оси кости; `roll` - поворот вокруг оси"""
    path = []
    for half, cz in ((0, s / 2), (1, -s / 2)):
        for i in range(arc + 1):
            th = math.pi * half + math.pi * i / arc
            radial = np.array([math.cos(th), 0.0, math.sin(th)])
            path.append((np.array([a * math.cos(th), 0.0, cz + a * math.sin(th)]), radial))
    c, sn = math.cos(roll), math.sin(roll)
    turn = np.array([[c, -sn, 0], [sn, c, 0], [0, 0, 1]])
    rings = []
    for center, radial in path:
        row = []
        for k in range(sides):
            ph = 2 * math.pi * k / sides
            n = math.cos(ph) * radial + math.sin(ph) * np.array([0.0, 1.0, 0.0])
            row.append((_pt(world, turn @ (center + wire * n) + [0, 0, center_z]),
                        _dir(world, turn @ n)))
        rings.append(row)
    for i in range(len(rings)):
        r0, r1 = rings[i], rings[(i + 1) % len(rings)]
        for k in range(sides):
            m = (k + 1) % sides
            mesh.add(material, [r0[k][0], r1[k][0], r1[m][0]],
                     [r0[k][1], r1[k][1], r1[m][1]], [links] * 3)
            mesh.add(material, [r0[k][0], r1[m][0], r0[m][0]],
                     [r0[k][1], r1[m][1], r0[m][1]], [links] * 3)


def chain(mesh: Mesh, material: str, worlds: Sequence[np.ndarray], bones: Sequence[str],
          lengths: Sequence[float]) -> None:
    """Сцеплённые звенья: верхний внутренний край первого - в точке крепления"""
    first = LINK_S / 2 + LINK_A - LINK_R
    index = 0
    for world, bone, ln in zip(worlds, bones, lengths):
        for k in range(max(1, round(ln / LINK_PITCH))):
            loop(mesh, material, world, first + k * LINK_PITCH, (math.pi / 2) * (index % 2),
                 [(bone, 1.0)])
            index += 1


def ring(mesh: Mesh, material: str, world: np.ndarray, bone: str, length: float) -> None:
    """Кольцо-перемычка диаметром во всю длину подвеса"""
    a = max(length / 2, RING_WIRE * 2)
    loop(mesh, material, world, a - RING_WIRE, 0.0, [(bone, 1.0)], a=a, s=0.0,
         wire=RING_WIRE, arc=8, sides=6)


def pendant(mesh: Mesh, material: str, world: np.ndarray, center_z: float, shape: str,
            size: float, links: Links) -> None:
    """Подвеска вокруг точки `center_z` на оси кости"""
    def at(x, y, z):
        return _pt(world, [x, y, z + center_z])
    s = size
    if shape == "octa":
        p = [at(s, 0, 0), at(-s, 0, 0), at(0, s, 0), at(0, -s, 0), at(0, 0, s), at(0, 0, -s)]
        for i, j, k in ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4),
                        (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)):
            mesh.flat(material, [p[i], p[j], p[k]], links)
    elif shape == "cube":
        c = [at(x, y, z) for x in (-s, s) for y in (-s, s) for z in (-s, s)]
        for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            mesh.flat(material, [c[f[0]], c[f[1]], c[f[2]]], links)
            mesh.flat(material, [c[f[0]], c[f[2]], c[f[3]]], links)
    else:   # звезда в плоскости XZ кости, толщиной в четверть
        n = 10
        rim = [at((s if i % 2 == 0 else s * 0.45) * math.cos(2 * math.pi * i / n), 0,
                  (s if i % 2 == 0 else s * 0.45) * math.sin(2 * math.pi * i / n)) for i in range(n)]
        front, back = at(0, s * 0.25, 0), at(0, -s * 0.25, 0)
        for i in range(n):
            j = (i + 1) % n
            mesh.flat(material, [front, rim[i], rim[j]], links)
            mesh.flat(material, [back, rim[j], rim[i]], links)


def model_pendant(mesh: Mesh, materials: dict, pendant, links: Links) -> float:
    """Подвеска-модель (charms.pendants) в своём пространстве: середина в
    нуле, верх в -Z, самая большая полуось 1. Возвращает полувысоту по Z -
    на столько середина ниже точки подвеса. `materials` - имя в модели -> имя в Rig"""
    c = pendant.corners
    half = float(c[:, 2].max()) / 2
    for name, first, count in pendant.groups:
        for t in range(first * 3, (first + count) * 3, 3):
            rows = c[t:t + 3]
            mesh.add(materials[name], [r[0:3] - (0.0, 0.0, half) for r in rows],
                     [r[3:6] / (np.linalg.norm(r[3:6]) or 1.0) for r in rows],
                     [links] * 3, [(r[6], r[7]) for r in rows])
    return half


def bake(mesh: Mesh, part: Mesh, world: np.ndarray) -> None:
    """Треугольники `part` в осях `world` - в общую сетку"""
    turn = world[:3, :3]
    for material, verts in part.triangles:
        mesh.triangles.append((material, [
            (_pt(world, p), turn @ n / (np.linalg.norm(turn @ n) or 1.0), uv, links)
            for p, n, uv, links in verts]))
