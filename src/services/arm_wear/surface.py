"""Общая геометрия посадки: ближайшие точки, поверхность над точкой, скиннинг"""

from __future__ import annotations

from typing import Mapping, NamedTuple, Sequence, Set, Tuple

import numpy as np

from src.services.arm_wear.arms import Joint

SHOULDERS = ("bip_upperarm_l", "bip_upperarm_r")
_FACING = 0.2


class Hits(NamedTuple):
    """Поверхность над точками: её высота (inf - нет), треугольник и место в нём"""
    height: np.ndarray
    triangle: np.ndarray
    where: np.ndarray           # (N, 3), доли углов


def along(point: np.ndarray, normal: np.ndarray, tri: np.ndarray, tri_normal: np.ndarray,
          below: float, above: float, nearest_layer: bool = False) -> Hits:
    """Поверхность над точкой вдоль её нормали. Высота меньше нуля - точка
    выступает наружу. Слоёв бывает несколько: берётся нижний, а с
    `nearest_layer` ближайший"""
    out = Hits(np.full(len(point), np.inf), np.zeros(len(point), int), np.zeros((len(point), 3)))
    edge1, edge2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    plane = np.cross(edge1, edge2)
    area = (plane ** 2).sum(1)
    known = area > 1e-12
    tri, edge1, edge2, plane = tri[known], edge1[known], edge2[known], plane[known]
    # Доли углов у точки плоскости - её проекции на эти два вектора
    to_u = np.cross(edge2, plane) / area[known, None]
    to_v = np.cross(plane, edge1) / area[known, None]
    number = np.flatnonzero(known)
    start = tri[:, 0]
    centre = tri.mean(1)
    radius = np.linalg.norm(tri - centre[:, None], axis=2).max(1)
    facing = tri_normal[known].mean(1)
    height0, u0, v0 = ((start * way).sum(1) for way in (plane, to_u, to_v))
    order = np.lexsort(point.T)
    for at in range(0, len(order), 64):
        rows = order[at:at + 64]
        p, n = point[rows], normal[rows]
        middle = p.mean(0)
        reach = np.linalg.norm(p - middle, axis=1).max() + max(below, above)
        close = np.flatnonzero(np.linalg.norm(centre - middle, axis=1) < reach + radius)
        if not len(close):
            continue
        det = n @ plane[close].T
        flat = np.abs(det) <= 1e-9
        t = (height0[close] - p @ plane[close].T) / np.where(flat, np.inf, det)
        u = p @ to_u[close].T + t * (n @ to_u[close].T) - u0[close]
        v = p @ to_v[close].T + t * (n @ to_v[close].T) - v0[close]
        hit = (~flat & (u >= -0.01) & (v >= -0.01) & (u + v <= 1.01)
               & (t > -below) & (t < above) & (n @ facing[close].T > _FACING))
        best = np.where(hit, np.abs(t) if nearest_layer else t, np.inf).argmin(1)
        found = hit.any(1)
        cell = found, best[found]
        out.height[rows[found]] = t[cell]
        out.triangle[rows[found]] = number[close[best[found]]]
        out.where[rows[found]] = np.clip(np.stack([1 - u[cell] - v[cell], u[cell], v[cell]], 1), 0, 1)
    return out


def nearest(points: np.ndarray, cloud: np.ndarray, count: int) -> Tuple[np.ndarray, np.ndarray]:
    """(номера, расстояния) `count` ближайших точек облака"""
    count = min(count, len(cloud))
    rows = np.empty((len(points), count), int)
    gaps = np.empty((len(points), count))
    # Квадрат разности раскрыт: умножение матриц в разы быстрее попарных
    # разностей. От середины облака, иначе теряется точность
    middle = cloud.mean(0)
    points, cloud = points - middle, cloud - middle
    size = (cloud ** 2).sum(1)
    for at in range(0, len(points), 1024):
        part = points[at:at + 1024]
        d = (part ** 2).sum(1)[:, None] + size - 2 * part @ cloud.T
        best = d.argmin(1)[:, None] if count == 1 else np.argpartition(d, count - 1, axis=1)[:, :count]
        rows[at:at + 1024] = best
        gaps[at:at + 1024] = np.sqrt(np.maximum(np.take_along_axis(d, best, 1), 0.0))
    return rows, gaps


def skinned(mats: np.ndarray, position, normal, bone, weight) -> Tuple[np.ndarray, np.ndarray]:
    own = np.einsum("nk,nkij->nij", weight, mats[bone])
    moved = np.einsum("nij,nj->ni", own[:, :3, :3], position) + own[:, :3, 3]
    turned = np.einsum("nij,nj->ni", own[:, :3, :3], normal)
    return moved, unit(turned)


def unit(way: np.ndarray) -> np.ndarray:
    return way / np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)


def below(joints: Mapping[int, Joint], roots: Sequence[str]) -> Set[int]:
    """Кости с именами `roots` и всё, что на них висит"""
    out = set()
    for b in joints:
        at = b
        while at in joints:
            if joints[at].name.lower() in roots:
                out.add(b)
                break
            at = joints[at].parent
    return out


def islands(position: np.ndarray) -> np.ndarray:
    """Номер связного куска у каждого угла"""
    _points, point = np.unique(position.round(3), axis=0, return_inverse=True)
    point = point.reshape(-1)
    island = np.arange(point.max() + 1)
    tri = point.reshape(-1, 3)
    while True:
        low = island[tri].min(1)
        fresh = island.copy()
        np.minimum.at(fresh, tri.reshape(-1), np.repeat(low, 3))
        if (fresh == island).all():
            break
        island = fresh
    return island[point]
