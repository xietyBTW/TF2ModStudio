"""Общая геометрия посадки: ближайшие точки, поверхность над точкой, скиннинг"""

from __future__ import annotations

from typing import TYPE_CHECKING, Dict, Iterator, List, Mapping, NamedTuple, Sequence, Set, Tuple, Union

import numpy as np

if TYPE_CHECKING:
    from src.services.arm_wear.arms import Joint


SHOULDERS = ("bip_upperarm_l", "bip_upperarm_r")
_FACING = 0.2
_STEP = 0.7                 # шаг `samples`
_BUNCH = 64
_HAIR = 1e-6
BELL = 6.0                  # дальше стольких ширин exp(-x²) уже ничего не весит


class Hits(NamedTuple):
    """Поверхность над точками: её высота (inf - нет), треугольник и место в нём"""
    height: np.ndarray
    triangle: np.ndarray
    where: np.ndarray           # (N, 3), доли углов


def along(point: np.ndarray, normal: np.ndarray, tri: np.ndarray, tri_normal: np.ndarray,
          below: Union[float, np.ndarray], above: float, nearest_layer: bool = False,
          bunch: int = _BUNCH) -> Hits:
    """Поверхность над точкой вдоль её нормали. Высота меньше нуля - точка
    выступает наружу, у каждой не глубже своего `below`. Слоёв бывает несколько: берётся нижний, а с
    `nearest_layer` ближайший. `bunch` - точек в пачке: густым выгоднее крупные"""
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
    below = np.broadcast_to(below, len(point))
    for rows, middle, spread in _bunches(point, bunch):
        p, n = point[rows], normal[rows]
        reach = spread + max(below[rows].max(), above)
        close = np.flatnonzero(np.linalg.norm(centre - middle, axis=1) < reach + radius)
        if not len(close):
            continue
        det = n @ plane[close].T
        flat = np.abs(det) <= 1e-9
        t = (height0[close] - p @ plane[close].T) / np.where(flat, np.inf, det)
        u = p @ to_u[close].T + t * (n @ to_u[close].T) - u0[close]
        v = p @ to_v[close].T + t * (n @ to_v[close].T) - v0[close]
        hit = (~flat & (u >= -0.01) & (v >= -0.01) & (u + v <= 1.01)
               & (t > -below[rows, None]) & (t < above) & (n @ facing[close].T > _FACING))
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
    for part, middle, radius in _bunches(points):
        far = np.linalg.norm(cloud - middle, axis=1)
        # У точки пачки `count` соседей не дальше этого, если они нашлись у её середины
        close = np.flatnonzero(far <= np.partition(far, count - 1)[count - 1] + 2 * radius + _HAIR)
        d = _squares(points[part] - middle, cloud[close] - middle)
        best = d.argmin(1)[:, None] if count == 1 else np.argpartition(d, count - 1, axis=1)[:, :count]
        rows[part] = close[best]
        gaps[part] = np.sqrt(np.maximum(np.take_along_axis(d, best, 1), 0.0))
    return rows, gaps


def around(points: np.ndarray, reach: float) -> Iterator[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """Квадраты расстояний между точками пачками: (какие точки, до каких,
    таблица). Кто ближе `reach`, в ней есть, остальных может и не быть"""
    for part, middle, radius in _bunches(points):
        close = np.flatnonzero(np.linalg.norm(points - middle, axis=1) <= radius + reach + _HAIR)
        yield part, close, _squares(points[part] - middle, points[close] - middle)


def _bunches(points: np.ndarray, size: int = _BUNCH) -> Iterator[Tuple[np.ndarray, np.ndarray, float]]:
    """Соседи по месту пачками: (номера, середина, радиус). Таблица всех со всеми
    росла квадратом, и несколько курток на пулемётчике считались минутами"""
    stack = [np.arange(len(points))] if len(points) else []
    while stack:
        part = stack.pop()
        own = points[part]
        if len(part) > size:
            half = len(part) // 2
            order = np.argpartition(own[:, np.ptp(own, axis=0).argmax()], half)
            stack += [part[order[:half]], part[order[half:]]]
            continue
        middle = own.mean(0)
        yield part, middle, np.linalg.norm(own - middle, axis=1).max()


def _squares(points: np.ndarray, cloud: np.ndarray) -> np.ndarray:
    # Квадрат разности раскрыт: умножение матриц в разы быстрее попарных разностей
    return (points ** 2).sum(1)[:, None] + (cloud ** 2).sum(1) - 2 * points @ cloud.T


def skinned(mats: np.ndarray, position, normal, bone, weight) -> Tuple[np.ndarray, np.ndarray]:
    own = np.einsum("nk,nkij->nij", weight, mats[bone])
    moved = np.einsum("nij,nj->ni", own[:, :3, :3], position) + own[:, :3, 3]
    turned = np.einsum("nij,nj->ni", own[:, :3, :3], normal)
    return moved, unit(turned)


def unit(way: np.ndarray) -> np.ndarray:
    return way / np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)


def eased(share: np.ndarray) -> np.ndarray:
    """От 0 до 1 плавно с обоих концов"""
    share = share.clip(0, 1)
    return share * share * (3 - 2 * share)


def wrapped(angle: np.ndarray) -> np.ndarray:
    """Тот же угол в пределах от -π до π"""
    return (angle + np.pi) % (2 * np.pi) - np.pi


def corners(rows: np.ndarray) -> np.ndarray:
    """(T, 3) номера углов треугольников `rows`"""
    return 3 * rows[:, None] + [0, 1, 2]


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


def from_axis(point: np.ndarray, owner: np.ndarray, joints: Mapping[int, Joint]) -> np.ndarray:
    """От оси кости к вершине. Ось идёт к середине следующих суставов, у
    последней фаланги продолжает предыдущую"""
    out = np.zeros_like(point)
    children: Dict[int, List[int]] = {}
    for b, joint in joints.items():
        children.setdefault(joint.parent, []).append(b)
    for b in np.unique(owner):
        start, rows = joints[b].world[:3, 3], owner == b
        # Кости скрутки стоят в том же суставе, что и своя кость, и ось у них её
        while b not in children and joints[b].parent in joints and np.allclose(joints[joints[b].parent].world[:3, 3], start):
            b = joints[b].parent
        ends = [joints[c].world[:3, 3] for c in children.get(int(b), [])]
        if not ends and joints[b].parent in joints:
            ends = [2 * start - joints[joints[b].parent].world[:3, 3]]
        axis = np.mean(ends, axis=0) - start if ends else np.zeros(3)
        away = point[rows] - start
        length = np.linalg.norm(axis)
        if length > 1e-6:
            axis /= length
            away -= (away @ axis)[:, None] * axis
        out[rows] = away
    return out


def halve(cut: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Режет треугольники по отмеченным рёбрам: `cut[t, k]` - ребро k, k+1.
    Угол нового треугольника - середина старых углов a и b (a == b - сам угол),
    третьим идёт номер исходного треугольника"""
    ends = np.array([(0, 0), (1, 1), (2, 2), (0, 1), (1, 2), (2, 0)])
    code = cut @ np.array([1, 2, 4])
    a, b, parent = [], [], []
    for mask in np.unique(code):
        rows = np.flatnonzero(code == mask)
        mid = [3 + k if mask >> k & 1 else -1 for k in range(3)]
        corner = ends[np.array(_parts((0, 1, 2), mid)).reshape(-1)]
        a.append((3 * rows[:, None] + corner[:, 0]).reshape(-1))
        b.append((3 * rows[:, None] + corner[:, 1]).reshape(-1))
        parent.append(np.repeat(rows, len(corner) // 3))
    return np.concatenate(a), np.concatenate(b), np.concatenate(parent)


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


def distinct(rows: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(строки без повторов по порядку, номер первой такой, какая из них каждая). То же, что
    np.unique по строкам, но втрое быстрее: сортирует столбцы, а не записи"""
    order = np.lexsort(rows.T[::-1])
    ready = rows[order]
    fresh = np.ones(len(rows), bool)
    fresh[1:] = (ready[1:] != ready[:-1]).any(1)
    back = np.empty(len(rows), int)
    back[order] = np.cumsum(fresh) - 1
    return ready[fresh], order[fresh], back


def samples(position: np.ndarray, normal: np.ndarray, *rest: np.ndarray) -> List[np.ndarray]:
    """Точки по всей поверхности, а не только вершины: треугольники рукава
    длиной с предплечье"""
    longest = np.linalg.norm(position - np.roll(position, 1, 1), axis=2).max(1)
    steps = np.ceil(longest / _STEP).clip(1, 40).astype(int)
    out = []
    for count in np.unique(steps):
        u, v = np.mgrid[:count + 1, :count + 1].reshape(2, -1)
        u, v = u[u + v <= count] / count, v[u + v <= count] / count
        where = np.stack([1.0 - u - v, u, v], 1)
        out.append([np.einsum("sk,tkc->tsc", where, a[steps == count]).reshape(-1, a.shape[2])
                    for a in (position, normal, *rest)])
    position, normal, *rest = (np.concatenate(a) for a in zip(*out))
    first = distinct(np.column_stack([position / _STEP * 2, normal]).round())[1]
    return [a[first] for a in (position, normal, *rest)]


def sections(joints: Mapping[int, Joint]) -> Dict[int, str]:
    """{кость руки: её участок} - рука до запястья или кисть с пальцами. Плечо
    отдельно не считается: в локте вещь гнётся как модель рук, а не как персонаж"""
    roots = {f"bip_{part}_{side}": f"{name}_{side}" for side in "lr"
             for part, name in (("upperarm", "arm"), ("lowerarm", "arm"), ("hand", "hand"))}
    out: Dict[int, str] = {}
    for b in joints:
        at = b
        while at in joints and joints[at].name.lower() not in roots:
            at = joints[at].parent
        if at in joints:
            out[b] = roots[joints[at].name.lower()]
    return out


def islands(position: np.ndarray) -> np.ndarray:
    """Номер связного куска у каждого угла"""
    point = distinct(position.round(3))[2]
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


def border(position: np.ndarray) -> np.ndarray:
    """(N, 2) углы открытых краёв, в порядке обхода своего треугольника"""
    spot = np.unique(position.round(3), axis=0, return_inverse=True)[1].reshape(-1)
    start = np.arange(len(position))
    end = start - start % 3 + (start + 1) % 3
    count = spot.max(initial=0) + 1
    way, back = spot[start] * count + spot[end], spot[end] * count + spot[start]
    open_ = ~np.isin(way, back) & (spot[start] != spot[end])
    return np.column_stack([start, end])[open_]


def rims(edge: np.ndarray) -> np.ndarray:
    """Номер кромки у каждого края: (N, 2, 3) их концы"""
    spot = np.unique(edge.reshape(-1, 3).round(3), axis=0, return_inverse=True)[1].reshape(-1, 2)
    owner = np.arange(spot.max() + 1)
    while True:
        fresh = owner.copy()
        np.minimum.at(fresh, spot.reshape(-1), np.repeat(owner[spot].min(1), 2))
        if (fresh == owner).all():
            return owner[spot[:, 0]]
        owner = fresh
