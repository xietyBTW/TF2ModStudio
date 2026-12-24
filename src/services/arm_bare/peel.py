"""Снимает перчатку с руки, которая и в игре голая: разведчик, пулемётчик и снайпер

Пальцы, предплечье и движение остаются игровыми. Меняется только место перчатки:
оно садится на кисть, что была под ней (hand), и кожа рисуется прямо в развёртку руки
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, NamedTuple, Tuple

import numpy as np

from src.services.arm_bare import arm
from src.services.arm_bare.mesh import Mesh, normals
from src.services.arm_wear import ink
from src.services.arm_wear.arms import Body, dense, sparse
from src.services.arm_wear.surface import along, islands, nearest, samples, unit

_FINE, _LONG = 0.8, 2.5     # длиннее рёбра у перчатки и на остальном предплечье делятся
_BAND, _FINGER = 1.2, 0.5   # на столько от перчатки родная кожа подвинется, чтобы стык был гладким
_HAND = -0.15               # ближе к пальцам край перчатки уже не манжета, а место от запястья то же
_CUFF = 0.12                # край манжеты толще руки: кисть под перчаткой ищется без него
_NECK = (-0.2, 0.06)        # от края до края запястья: его форма между кистью и предплечьем
_LOOSE = (0.3, 1.2)         # между этими расстояниями от родной кожи место перчатки садится на кисть
_REACH, _STIFF, _PINNED, _ROUNDS, _SPREAD = 2.0, 3.0, 50.0, 6, 3
_BLUR = 0.7                 # на столько вокруг сглаживаются веса ладони
_UNDER, _PALM = 0.05, -0.45  # на столько кожа ниже перчатки, но не у пальцев: там слои рядом
_SHADE = 0.9                # на столько от перчатки на родной коже нарисована её тень
_CLOSE, _BUNCH = 0.2, 256     # почти все точки картинки лежат у самого образца, и так они ищутся вдвое быстрее
_ANGLES = np.linspace(-np.pi, np.pi, 65)[:-1]
_NEAR = 0.12                # радианы: соседи точки сечения
_painting = threading.Lock()  # обычный вид и вид от первого лица просят одну картинку разом
_MARGIN = 12                # пикселей кожи за краем развёртки: дальше в уменьшенной картинке край не виден


@dataclass(eq=False)
class Print:
    """Кожа на месте перчатки в развёртке руки"""
    hand: str                       # материал перчатки
    uv: np.ndarray                  # (T, 3, 2) места на картинке рук
    position: np.ndarray            # (T, 3, 3)
    normal: np.ndarray              # (T, 3, 3)
    share: np.ndarray               # (T, 3) 1 - кожа вся новая, 0 - родная
    spot: np.ndarray                # (T, 3) номера вершин
    pattern: Mesh                   # кисть под перчаткой, она же образец кожи
    _ready: Dict[bytes, np.ndarray] = field(default_factory=dict, repr=False)

    def picture(self, own: np.ndarray, donor: np.ndarray) -> np.ndarray:
        """Картинка рук `own` без перчатки, `donor` - картинка образца"""
        key = own.tobytes()
        with _painting:
            found = self._ready.pop(key, None)
            # У красных и синих своя картинка, а рисуется она секунды
            self._ready = dict([*self._ready.items()][-1:])
            self._ready[key] = self._painted(own, donor) if found is None else found
            return self._ready[key]

    def _painted(self, own: np.ndarray, donor: np.ndarray) -> np.ndarray:
        size = own.shape[1::-1]
        layout = ink.Layout(self.uv, self.uv)
        worn = layout.worn(size)
        point, facing, gain = (layout.spread(v, size, 0.0)[worn] for v in (self.position, self.normal, self._gain(own, donor)))
        share = layout.spread(self.share[..., None], size, 0.0)[worn].clip(0, 1)
        fresh = ink.smooth(donor, self._places(point, unit(facing)))
        # Маска блеска у рук своя, у образца другая
        fresh = np.concatenate([fresh[:, :3] * np.exp(gain[:, :3]), gain[:, 3:]], 1)
        out = own.copy()
        out[worn] = own[worn] * (1 - share) + fresh * share
        return _bled(out, worn)

    def _places(self, point: np.ndarray, facing: np.ndarray) -> np.ndarray:
        """Места точек руки на картинке образца"""
        mesh = self.pattern
        tri, uv = mesh.position[mesh.tri], mesh.uv
        out, lost = np.zeros((len(point), 2)), np.arange(len(point))
        for reach in (_CLOSE, _REACH):
            hit = along(point[lost], facing[lost], tri, mesh.normal[mesh.tri], reach, reach, nearest_layer=True, bunch=_BUNCH)
            found = np.isfinite(hit.height)
            out[lost[found]] = np.einsum("nk,nkc->nc", hit.where, uv[hit.triangle])[found]
            lost = lost[~found]
        if len(lost):
            cloud, _way, there = samples(tri, mesh.normal[mesh.tri], uv)
            out[lost] = there[nearest(point[lost], cloud, 1)[0][:, 0]]
        return out

    def _gain(self, own: np.ndarray, donor: np.ndarray) -> np.ndarray:
        """(T, 3, 4) во сколько раз (ln) кожа руки светлее образца и её альфа. Задано родной
        кожей вокруг, а между её краями переходит плавно"""
        size = self.spot.max() + 1
        corner, first = np.unique(self.spot, return_index=True)
        held = np.zeros(size, bool)
        held[corner] = self.share.reshape(-1)[first] == 0
        value = np.zeros((size, 4))
        at = first[held[corner]]
        look = ink.softened(own)[..., :3]
        here = np.log(np.maximum(ink.sample(look, self.uv.reshape(-1, 2)[at]), 1.0))
        there = self._places(self.position.reshape(-1, 3)[at], unit(self.normal.reshape(-1, 3)[at]))
        value[held, :3] = here - np.log(np.maximum(ink.sample(ink.softened(donor)[..., :3], there), 1.0))
        value[held, 3] = np.median(ink.sample(own, self.uv.reshape(-1, 2)[at])[:, 3])
        return _filled(value, held, self.spot)[self.spot]


class _Skin(NamedTuple):
    """Рука одной сеткой: вершины без повторов"""
    spot: np.ndarray                # (V, 3)
    tri: np.ndarray                 # (T, 3)
    glove: np.ndarray               # (T,)

    @property
    def inner(self) -> np.ndarray:
        out = np.zeros(len(self.spot), bool)
        out[self.tri[self.glove]] = True
        return out

    @property
    def rim(self) -> np.ndarray:
        """Где перчатка сшита с кожей"""
        out = np.zeros(len(self.spot), bool)
        out[self.tri[~self.glove]] = True
        return out & self.inner


def peel(body: Body, mine: Callable[[Body], np.ndarray], native: Callable[[Body], np.ndarray], axis: arm.Line,
         fitted: Callable[[Mesh], Mesh], material: str) -> Print:
    """Правит `body` на месте. `mine` - какие треугольники этой руки, `native` - какие
    из всех кожа, `fitted` - голая кисть под форму перчатки, `material` - имя её кожи"""
    _refine(body, mine, native)
    rows = np.flatnonzero(mine(body))
    skin = _welded(body, rows, native(body))
    place = axis.place(skin.spot)
    cuff = place[skin.rim & (place > _HAND)]
    whole = Mesh(skin.spot, normals(skin.spot, skin.tri), skin.tri, np.zeros((len(skin.tri), 3, 2)),
                 *_weights(body, rows, skin))
    pattern = fitted(whole.only(place[skin.tri].max(1) < cuff.min() - _CUFF))
    where, free = _settled(skin, axis, pattern, (cuff.min() + _NECK[0], cuff.max() + _NECK[1]))
    facing = np.where(free[:, None], normals(where, skin.tri), 0.0)
    soft = skin.inner & (place > _PALM)
    number = {j.name.lower(): b for b, j in body.joints.items()}
    links = sparse(blurred(whole.weight, where, skin.tri), [number[b] for b in whole.bones])
    corner = (3 * rows[:, None] + [0, 1, 2]).ravel()
    for c, v in zip(corner, skin.tri.ravel()):
        if free[v]:
            body.normal[c] = facing[v]
            body.move(int(c), where[v], links[v] if soft[v] else body.links[c])
    share = 1 - _smooth(_shaded(skin, axis, place) / _SHADE)
    fresh = share[skin.tri].max(1) > 0
    hand = body.material[rows[skin.glove][0]]
    for t in rows[fresh]:
        body.material[t] = material
    tri = skin.tri[fresh]
    return Print(hand, body.uv.reshape(-1, 3, 2)[rows[fresh]], where[tri], body.normal.reshape(-1, 3, 3)[rows[fresh]],
                 share[tri], np.unique(tri, return_inverse=True)[1].reshape(-1, 3), pattern)


def _shaded(skin: _Skin, axis: arm.Line, place: np.ndarray) -> np.ndarray:
    """Как далеко родная кожа от края перчатки. Манжета свисает над рукой, и тень под ней вся"""
    gap = nearest(skin.spot, skin.spot[skin.rim], 1)[1][:, 0]
    past = (place - place[skin.inner].max()) * axis.fore
    return np.where(skin.inner, 0.0, np.where(place > _HAND, past.clip(0), gap))


def cloth(body: Body, rows: np.ndarray, native: np.ndarray) -> np.ndarray:
    """Какие из треугольников `rows` перчатка, а не кожа. `native` - где у модели кожа"""
    corner = (3 * rows[:, None] + [0, 1, 2]).ravel()
    chart = islands(np.column_stack([body.position[corner], body.uv[corner]]))[::3]
    order = list(body.joints)
    palm = [body.joints[b].name.lower().startswith("bip_hand") for b in order]
    held = dense([body.links[c] for c in corner], order)[:, palm].sum(1).reshape(-1, 3).mean(1)
    out = np.zeros(len(rows), bool)
    for k in np.unique(chart):
        own = chart == k
        # Кожа в вырезе на тыльной стороне лежит глубже перчатки
        out[own] = native[rows[own]].mean() < 0.5 or held[own].min() > 0.5
    return out


def _refine(body: Body, mine: Callable[[Body], np.ndarray], native: Callable[[Body], np.ndarray]) -> None:
    """Предплечье у разведчика - одна полоса треугольников от запястья до локтя: на ней
    не было бы ни гладкого стыка, ни скрутки"""
    rows = np.flatnonzero(mine(body))
    corner = (3 * rows[:, None] + [0, 1, 2]).reshape(-1, 3)
    glove = cloth(body, rows, native(body))
    inside = np.unique(body.position[corner[glove].ravel()].round(3), axis=0)
    own = np.unique(body.position[corner.ravel()].round(3), axis=0)

    def wanted(start: np.ndarray, end: np.ndarray) -> np.ndarray:
        long = np.linalg.norm(end - start, axis=1)
        out = long > _FINE
        at = np.flatnonzero(out)
        if len(at):
            ends = start[at], end[at]
            mine = np.max([nearest(p, own, 1)[1][:, 0] for p in ends], 0) < 0.01
            gap = np.stack([nearest(p, inside, 1)[1][:, 0] for p in ends])
            out[at] = mine & (gap.max(0) > 0.01) & ((gap.min(0) < _BAND) | (long[at] > _LONG))
        return out

    body.refine(wanted, 5)


def _welded(body: Body, rows: np.ndarray, native: np.ndarray) -> _Skin:
    corner = (3 * rows[:, None] + [0, 1, 2]).ravel()
    spot, back = np.unique(body.position[corner].round(3), axis=0, return_inverse=True)
    return _Skin(spot, back.reshape(-1, 3), cloth(body, rows, native))


def _weights(body: Body, rows: np.ndarray, skin: _Skin) -> Tuple[Tuple[str, ...], np.ndarray]:
    corner = (3 * rows[:, None] + [0, 1, 2]).ravel()
    order = list(body.joints)
    first = np.unique(skin.tri.ravel(), return_index=True)[1]
    weight = dense([body.links[c] for c in corner[first]], order)
    used = weight.any(0)
    return tuple(body.joints[b].name.lower() for b, u in zip(order, used) if u), weight[:, used]


def _settled(skin: _Skin, axis: arm.Line, pattern: Mesh, neck: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """(новые места вершин, какие из них сдвинуты). Перчатка опускается на кисть под ней, а
    запястье между местами `neck` идёт от её сечения к сечению предплечья"""
    inner, spot, tri = skin.inner, skin.spot, skin.tri
    face, facing = pattern.position[pattern.tri], pattern.normal[pattern.tri]
    near = _links(tri, len(spot))
    lap = np.eye(len(spot)) - near / np.maximum(near.sum(1, keepdims=True), 1)
    gap = nearest(spot, spot[skin.rim], 1)[1][:, 0] / np.where(axis.place(spot) > _HAND, _BAND, _FINGER)
    free = inner | (gap < 1)
    own = np.where(inner, 0.0, gap.clip(0, 1) ** 2)
    bare = tri[~skin.glove]
    ends = [_section(axis, at, tris) for at, tris in zip(neck, (face, spot[bare][axis.place(spot[bare].reshape(-1, 3)).reshape(-1, 3).max(1) > 0]))]
    where = _unfolded(skin, axis, face, facing, lap, neck)
    f, h = np.flatnonzero(free), np.flatnonzero(~free)
    stiff = _STIFF * lap.T @ lap
    # Рядов у манжеты втрое больше, чем места под них: вдоль руки они остаются, как легли,
    # иначе гладкая поверхность снова пошла бы складкой
    place, angle = axis.place(where), axis.around(where)
    middle = axis.frame(place)[0]
    share = _smooth((place - neck[0]) / (neck[1] - neck[0]))
    round_ = middle + unit(where - middle) * (ends[0](angle) * (1 - share) + ends[1](angle) * share)[:, None]
    wrist = np.interp(place, (neck[0] - 0.05, neck[0] + 0.05), (0.0, 1.0)) * (place < neck[1] + 0.05)
    shell, outward = spot[tri], normals(spot, tri)[tri]
    for _ in range(_ROUNDS):
        way = normals(where, tri)
        hit = along(where, way, face, facing, _REACH, _REACH, nearest_layer=True)
        found = np.isfinite(hit.height) & inner
        target = np.where(inner[:, None], where + way * np.where(found, hit.height, 0.0)[:, None], spot)
        hold = np.interp(_walk(where, near, ~inner), _LOOSE, (0.0, 1.0)) * found + own
        target += (round_ - target) * wrist[:, None]
        hold += (_PINNED - hold) * wrist
        # Рука не толще того, во что была одета: иначе она торчала бы из перчаток, что надеты поверх
        over = _UNDER - along(target, way, shell, outward, _REACH, _REACH, nearest_layer=True).height
        over = np.where(inner & (place > _PALM), over.clip(0), 0.0)
        # Шов манжеты вдавлен, и без сглаживания он отпечатался бы на запястье
        soft = over
        for _ in range(_SPREAD):
            soft = (soft - 0.5 * lap @ soft) * inner
        over += (soft - over) * wrist
        target -= way * over[:, None]
        hold = np.where(over > 0, np.maximum(hold, _PINNED), hold)
        whole = stiff + np.diag(hold)
        where = spot.copy()
        where[f] = np.linalg.solve(whole[np.ix_(f, f)], hold[f, None] * target[f] - whole[np.ix_(f, h)] @ spot[h])
    return where, free


def _unfolded(skin: _Skin, axis: arm.Line, face: np.ndarray, facing: np.ndarray, lap: np.ndarray,
              neck: Tuple[float, float]) -> np.ndarray:
    """Манжета подвёрнута внутрь и заходит за край руки. Её ряды расправляются между
    кистью и предплечьем, иначе кожа осталась бы сложенной вдвое"""
    way = normals(skin.spot, skin.tri)
    cloud, out = samples(face, facing)
    turned = (way * unit(out)[nearest(skin.spot, cloud, 1)[0][:, 0]]).sum(1) < 0.5
    hit = along(skin.spot, way, face, facing, _REACH, _REACH, nearest_layer=True)
    good = np.isfinite(hit.height) & ~turned & (axis.place(skin.spot) < neck[0])
    where = skin.spot.copy()
    sits = good & skin.inner
    where[sits] += (way * np.where(good, hit.height, 0.0)[:, None])[sits]
    loose = skin.inner & ~good
    where[loose] = np.linalg.solve(lap[np.ix_(loose, loose)], -lap[np.ix_(loose, ~loose)] @ where[~loose])
    return where


def _section(axis: arm.Line, at: float, tris: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """Радиус руки в месте `at` по углу вокруг оси"""
    side = np.linspace(0, 1, 9)
    share = np.array([(a * (1 - b), a * b, 1 - a) for a in side for b in side])
    point = np.einsum("sk,tkc->tsc", share, tris).reshape(-1, 3)
    place = axis.place(point)
    point = point[np.abs(place - at) < 0.03]
    radius = np.linalg.norm(point - axis.frame(axis.place(point))[0], axis=1)
    turn = (axis.around(point) - _ANGLES[:, None] + np.pi) % (2 * np.pi) - np.pi
    close = np.exp(-(turn / _NEAR) ** 2) + 1e-9
    mean = close @ radius / close.sum(1)
    return lambda angle: np.interp(angle, _ANGLES, mean, period=2 * np.pi)


def blurred(weight: np.ndarray, spot: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Веса, сглаженные по поверхности: ряды перчатки сошлись, и там, где большой палец
    переходит в ладонь, соседние вершины держались бы за разные кости ступенькой"""
    way = normals(spot, tri)
    flat = np.linalg.norm(np.cross(spot[tri[:, 1]] - spot[tri[:, 0]], spot[tri[:, 2]] - spot[tri[:, 0]]), axis=1)
    size = np.bincount(tri.ravel(), np.repeat(flat, 3), len(spot))
    away = ((spot[:, None] - spot[None]) ** 2).sum(-1)
    near = np.exp(-away / _BLUR ** 2) * (way @ way.T).clip(0) * size + np.eye(len(spot)) * 1e-6
    return near @ weight / near.sum(1, keepdims=True)


def _links(tri: np.ndarray, count: int) -> np.ndarray:
    out = np.zeros((count, count))
    for k in range(3):
        out[tri[:, k], tri[:, (k + 1) % 3]] = out[tri[:, (k + 1) % 3], tri[:, k]] = 1
    return out


def _walk(spot: np.ndarray, near: np.ndarray, start: np.ndarray) -> np.ndarray:
    """Расстояние до вершин `start` по рёбрам, дальше _LOOSE точность ни к чему"""
    a, b = np.nonzero(near)
    long = np.linalg.norm(spot[a] - spot[b], axis=1)
    out = np.where(start, 0.0, _LOOSE[1])
    for _ in range(40):
        fresh = out.copy()
        np.minimum.at(fresh, a, out[b] + long)
        if np.array_equal(fresh, out):
            break
        out = fresh
    return out


def _filled(value: np.ndarray, held: np.ndarray, tri: np.ndarray) -> np.ndarray:
    """Значения остальных вершин плавно между заданными"""
    near = _links(tri, len(value))
    lap = np.diag(near.sum(1)) - near
    out = value.copy()
    out[~held] = np.linalg.solve(lap[np.ix_(~held, ~held)], -lap[np.ix_(~held, held)] @ value[held])
    return out


def _bled(picture: np.ndarray, known: np.ndarray) -> np.ndarray:
    """Цвет развёртки за её краем: рядом в картинке рук осталась перчатка"""
    out = picture.copy()
    for _ in range(_MARGIN):
        for step in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            fresh = np.roll(known, step, (0, 1)) & ~known
            out[fresh] = np.roll(out, step, (0, 1))[fresh]
            known = known | fresh
    return out


def _smooth(share: np.ndarray) -> np.ndarray:
    share = share.clip(0, 1)
    return share * share * (3 - 2 * share)
