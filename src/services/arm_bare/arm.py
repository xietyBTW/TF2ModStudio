"""Предплечье, локоть и плечо: продолжение кисти до конца руки

Готовой голой руки до плеча в игре нет: под рукавами пусто. Поэтому от края кисти
рука строится кольцами вдоль костей. Сечение у запястья берётся у самой кисти, а
дальше переходит в форму руки: предплечье шире к локтю, сзади локтевая кость, на
плече бицепс и трицепс
"""

from __future__ import annotations

from typing import NamedTuple, Optional, Tuple, Union

import numpy as np

from src.services.arm_bare.hand import Rest
from src.services.arm_bare.mesh import Mesh, loops, normals
from src.services.arm_wear.surface import unit

_STEP = 0.03                # шаг колец в длинах предплечья
_JOIN, _CLOSE = 0.26, (0.12, 0.4)  # размах, на котором стык сглажен, и какие соседи считаются (места, радианы)
_RIM, _FULL = 0.095, 0.6    # рука расширяется от края кисти, где бы он ни был, и к этому месту догоняет обхват
_FADE, _OVAL = 0.35, 0.8    # за сколько от запястья сходят на нет его неровности и его овал
_DOME, _CAP = 0.12, 4       # конец руки закруглён: на какой длине и во сколько колец
GROWN = 8                   # на столько выше по развёртке выросшая рука: рисунок там тот же, а узнать её можно
_EASE = 0.45                # на сколько рисунок самой кисти сжат, чтобы растянуть переход ладони


class Build(NamedTuple):
    """Форма руки. Место от запястья 0 к локтю 1 и дальше к плечу 2"""
    girth: np.ndarray                               # (место, во сколько раз обхват больше запястья)
    muscles: Tuple[Tuple[float, ...], ...]          # (насколько, место, размах, угол, размах угла)
    bend: float                                     # на какой части предплечья от локтя рука скругляется
    strength: float = 1.0                           # насколько рука отличается от прямой трубы, 1 - средняя


#: Живая рука: предплечье полнеет до самого локтя, плечо не тоньше него
FULL = Build(np.array([(0.0, 1.0), (0.1, 1.02), (0.2, 1.09), (0.3, 1.17), (0.4, 1.25), (0.5, 1.32), (0.6, 1.38), (0.7, 1.42),
                       (0.8, 1.43), (0.9, 1.41), (1.0, 1.38), (1.12, 1.36), (1.5, 1.38), (1.9, 1.35), (2.4, 1.28), (3.0, 1.28)]),
             ((0.13, 0.68, 0.32, 60, 55),           # плечелучевая мышца
              (0.09, 0.62, 0.32, -65, 60),          # сгибатели
              (0.06, 1.55, 0.28, 0, 50),            # бицепс
              (0.05, 1.62, 0.30, 180, 55)), 0.45)   # трицепс
#: У руки, что гнётся в локте, плечо сужается: камера к нему вдвое ближе, чем к
#: локтю, и живой толщины оно закрывало бы предплечье
SLIM = Build(np.array([(0.0, 1.0), (0.1, 1.01), (0.2, 1.12), (0.3, 1.24), (0.4, 1.34), (0.5, 1.41), (0.65, 1.45), (0.8, 1.42),
                       (0.9, 1.36), (1.0, 1.3), (1.12, 1.23), (1.5, 1.07), (2.1, 0.7), (3.0, 0.7)]),
             ((0.15, 0.60, 0.30, 60, 55), (0.10, 0.56, 0.30, -65, 60), (0.06, 1.55, 0.28, 0, 50), (0.05, 1.62, 0.30, 180, 55)), 0.2)
_ROUND = np.linspace(-0.12, 0.12, 9)    # на сколько мест вокруг обхват усредняется, чтобы контур был без углов


class Line(NamedTuple):
    """Ось руки: запястье, локоть, плечо"""
    wrist: np.ndarray
    elbow: np.ndarray
    shoulder: np.ndarray
    bend: float = 0.2               # см. Build
    hinge: Optional[np.ndarray] = None      # ось сгиба, когда по самой руке её не найти: она прямая

    @property
    def fore(self) -> float:
        return float(np.linalg.norm(self.elbow - self.wrist))

    @property
    def upper(self) -> float:
        return float(np.linalg.norm(self.shoulder - self.elbow))

    @property
    def side(self) -> np.ndarray:
        """Ось сгиба локтя"""
        return self.hinge if self.hinge is not None else unit(np.cross(self.wrist - self.elbow, self.shoulder - self.elbow)[None])[0]

    def place(self, points: np.ndarray) -> np.ndarray:
        """Место точки вдоль руки: 0 запястье, 1 локоть, 2 плечо, меньше нуля - кисть"""
        down, up = (self.wrist - self.elbow) / self.fore, (self.shoulder - self.elbow) / self.upper
        off = points - self.elbow
        # Граница между предплечьем и плечом идёт по биссектрисе локтя
        above = off @ (up - down) > 0
        return np.where(above, 1 + off @ up / self.upper, 1 - off @ down / self.fore)

    def frame(self, place: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(середина, вдоль, внутрь сгиба) на оси, скруглённой у локтя"""
        down, up = self.wrist - self.elbow, self.shoulder - self.elbow
        bend = self.bend * self.fore
        a, b = self.elbow + down / self.fore * bend, self.elbow + up / self.upper * bend
        way = np.where(place < 1, (place - 1) * self.fore, (place - 1) * self.upper)
        t = ((way + bend) / (2 * bend)).clip(0, 1)[:, None]
        middle = (1 - t) ** 2 * a + 2 * t * (1 - t) * self.elbow + t ** 2 * b
        along = unit((1 - t) * (self.elbow - a) + t * (b - self.elbow))
        middle = middle + np.where(way < -bend, way + bend, np.where(way > bend, way - bend, 0.0))[:, None] * along
        return middle, along, unit(np.cross(along, self.side))

    def ring(self, points: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """(место, угол) кольца, на котором стоит точка. Место здесь по скруглённой оси: `place`
        в локте скачет, и соседние кольца заходили бы друг на друга"""
        place = self.place(points)
        for _ in range(8):
            middle, along, front = self.frame(place)
            off = points - middle
            place = place + (off * along).sum(1) / np.where(place < 1, self.fore, self.upper)
        return place, np.arctan2(off @ self.side, (off * front).sum(1))

    def straightened(self, points: np.ndarray, normal: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Точки и нормали руки, разогнутой в локте"""
        place = self.ring(points)[0]
        way = unit((self.elbow - self.wrist)[None])[0]
        (was, *before), (now, *after) = (axis.frame(place) for axis in (
            self, self._replace(shoulder=self.elbow + way * self.upper, hinge=self.side)))
        off, out = np.stack([points - was, normal]), np.stack([now, np.zeros_like(now)])
        for a, b in zip((*before, np.tile(self.side, (len(points), 1))), (*after, np.tile(self.side, (len(points), 1)))):
            out += (off * a).sum(-1, keepdims=True) * b
        return out[0], out[1]

    def around(self, points: np.ndarray) -> np.ndarray:
        """Угол точки вокруг оси: 0 - внутрь сгиба локтя, 90 - наружу"""
        middle, _along, front = self.frame(self.place(points))
        off = points - middle
        return np.arctan2(off @ self.side, (off * front).sum(1))


def line(at: Rest) -> Line:
    return Line(*(at.at(f"bip_{part}") for part in ("hand", "lowerarm", "upperarm")))


def _bump(place, angle, at: float, wide: float, way: float, spread: float) -> np.ndarray:
    turn = (angle - np.radians(way) + np.pi) % (2 * np.pi) - np.pi
    return np.exp(-((place - at) / wide) ** 2 - (turn / np.radians(spread)) ** 2)


def section(place: np.ndarray, angle: np.ndarray, build: Build) -> np.ndarray:
    """Радиус руки в долях запястья. Угол 0 - внутрь сгиба локтя, 90 - наружу"""
    girth = np.mean([np.interp(place + near, *build.girth.T) for near in _ROUND], 0)
    size = 1 + (girth - 1) * build.strength
    fore = np.interp(place, (0.6, 1.0, 1.25), (0.0, 0.7, 0.0))
    upper = np.interp(place, (1.1, 1.5), (0.0, 1.0))
    shape = 1 - 0.07 * fore * np.cos(2 * angle) + 0.05 * upper * np.cos(2 * angle)
    shape += build.strength * sum(much * _bump(place, angle, *spot) for much, *spot in build.muscles)
    shape += 0.13 * _bump(place, angle, 1.03, 0.09, 180, 30)                # локтевая кость
    shape -= 0.05 * _bump(place, angle, 1.02, 0.10, 0, 45)                  # локтевая ямка
    return size * shape


class Paper(NamedTuple):
    """Картинка на руке: как развёртка идёт от края кисти вверх. На длине `size`
    (в местах вдоль руки) кожа чистая, дальше рисунок отражается обратно"""
    way: Tuple[float, float]        # на единицу места
    size: float
    waist: Tuple[float, float] = (0.0, 0.0)     # кусок развёртки сужается: к какому u и на сколько за единицу места

    def eased(self, uv: np.ndarray) -> np.ndarray:
        return uv

    def at(self, uv: np.ndarray, far: np.ndarray, _turn: np.ndarray) -> np.ndarray:
        way = _wave(far, self.size)[..., None]
        return uv + way * np.array(self.way) + way * self.waist[1] * ([self.waist[0], 0] - uv * [1, 0])


class Palm(NamedTuple):
    """Светлая ладонь, что у запястья темнеет: на голой руке этот переход был бы резкой
    прямой чертой. Посередине ладони он растянут, а к её краям, где рядом уже тёмная
    тыльная сторона, остаётся как был"""
    sides: Tuple[float, float]      # u краёв ладони
    fade: Tuple[float, float]       # v, где она начинает темнеть и где уже тёмная
    length: float                   # докуда за краем кисти тянется переход, в местах

    def share(self, uv: np.ndarray) -> np.ndarray:
        way = ((uv[..., 0] - self.sides[0]) / (self.sides[1] - self.sides[0])).clip(0, 1)
        return np.sin(np.pi * way) * (uv[..., 1] < self.fade[0])


class Patch(NamedTuple):
    """Картинка на руке, когда сразу за кистью на развёртке уже другой рисунок: рука
    берёт чистую кожу из `box` (u, v от, u, v до). Край, что лежит с ней вровень,
    до неё дотекает, а от остальных до неё пальцы, и там цвет уже тот же"""
    box: Tuple[float, float, float, float]
    size: float
    palm: Optional[Palm] = None

    def eased(self, uv: np.ndarray) -> np.ndarray:
        """Развёртка самой кисти"""
        if not self.palm:
            return uv
        top = self.palm.fade[0]
        return np.stack([uv[..., 0], top + (uv[..., 1] - top) * (1 - _EASE * self.palm.share(uv))], -1)

    def at(self, uv: np.ndarray, far: np.ndarray, turn: np.ndarray) -> np.ndarray:
        """`turn` - доля оборота. Вокруг руки рисунок отражается, чтобы сойтись без шва"""
        low, high = np.array(self.box[:2]), np.array(self.box[2:])
        clean = low + (high - low) * np.stack(np.broadcast_arrays(2 * _wave(turn, 0.5), _wave(far, self.size) / self.size), -1)
        if self.palm:
            # За переходом кожа ровная, и дальше она держится одного места
            way = (far / (self.palm.length * self.palm.share(uv)).clip(1e-6)).clip(0, 1)
            down = np.stack(np.broadcast_arrays(uv[..., 0], uv[..., 1] + way * (self.palm.fade[1] - uv[..., 1])), -1)
            clean = np.where((uv[..., :1] > self.palm.sides[0]) & (uv[..., 1:] < high[1]), down, clean)
        return np.where((far[..., None] > 0) | (uv[..., 1:] > high[1]), clean, uv)


def _wave(way: np.ndarray, size: float) -> np.ndarray:
    return size - np.abs(way % (2 * size) - size)


def grow(hand: Mesh, at: Rest, end: float, build: Build, paper: Union[Paper, Patch]) -> Mesh:
    """Кисть вместе с рукой до места `end`, вся рука держится за предплечье. Конец
    закрыт: бывает, что плечо смотрит им в камеру, и в него было бы видно насквозь"""
    axis = line(at)._replace(bend=build.bend)
    ring = max(loops(hand.tri), key=lambda r: axis.place(hand.position[r]).mean())
    start = axis.place(hand.position[ring])
    first = start.mean()
    count, size = int(np.ceil((end - first) / _STEP)), len(ring)
    # Край кисти неровный, кольца выравниваются за несколько шагов
    step = np.arange(1, count + 1)[:, None]
    place = first + (end - first) * step / count + (start - first) * (1 - step / 4).clip(0)
    turn = np.linspace(0, np.pi / 2, _CAP + 1)[1:, None]
    place = np.concatenate([place, np.repeat(end + _DOME * np.sin(turn), size, 1)])
    thin = np.concatenate([np.ones((count, 1)), np.cos(turn).clip(0.001)])
    position = _rings(hand.position[ring], first, axis, place, build, thin)
    number = np.concatenate([ring, len(hand.position) + np.arange(place.size)]).reshape(-1, size)
    # Край обходят против соседа, поэтому новая полоса идёт в обратную сторону
    tri = _strip(number, np.roll(number, -1, 1))
    near, after = _rim_uv(hand, ring)
    far = np.concatenate([np.zeros((1, size)), place - start])
    turn = np.arange(size + 1) / size
    uv = _strip(paper.at(near[None], far, turn[None, :-1]), paper.at(after[None], np.roll(far, -1, 1), turn[None, 1:]))
    uv = uv + [0, GROWN]
    names = tuple(dict.fromkeys([*hand.bones, f"bip_lowerarm_{at.side}"]))
    weight = np.zeros((place.size, len(names)))
    weight[:, names.index(f"bip_lowerarm_{at.side}")] = 1
    old = np.pad(hand.weight, ((0, 0), (0, len(names) - len(hand.bones))))
    position, tri = np.concatenate([hand.position, position]), np.concatenate([hand.tri, tri.reshape(-1, 3)])
    position = _eased(position, axis, first, len(hand.position) if first > _FULL else 0)
    return Mesh(position, normals(position, tri), tri, np.concatenate([hand.uv, uv.reshape(-1, 3, 2)]), names,
                np.concatenate([old, weight]))


def _strip(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Треугольники между соседними кольцами"""
    return np.stack([np.stack([b[:-1], a[:-1], a[1:]], 2), np.stack([b[:-1], a[1:], b[1:]], 2)], 1)


def _eased(position: np.ndarray, axis: Line, first: float, native: int) -> np.ndarray:
    """Стык без уступа: кисть к запястью сужается, а рука за ним сразу шире. Радиус
    у края кисти берётся по соседям, поэтому впадина скругляется, но не углубляется.
    `native` - сколько первых вершин у настоящей руки игры: сдвинь их, и на стыке
    с ней осталась бы щель"""
    past = axis.place(position) - first
    near = np.flatnonzero(np.abs(past) < 3 * _JOIN)
    off = position[near] - axis.frame(past[near] + first)[0]
    radius, angle = np.linalg.norm(off, axis=1), axis.around(position[near])
    way, turn = past[near] - past[near, None], angle - angle[:, None]
    turn = (turn + np.pi) % (2 * np.pi) - np.pi
    share = np.exp(-(way / _CLOSE[0]) ** 2 - (turn / _CLOSE[1]) ** 2)
    # Ряды у кисти реже, чем у руки: без наклона среднее съезжало бы к густым
    plane = np.stack([np.ones_like(way), way, turn], -1)
    held = plane * share[..., None]
    flat = np.linalg.solve(np.swapaxes(held, 1, 2) @ plane, np.einsum("nkc,k->nc", held, radius)[..., None])[:, 0, 0]
    soft = np.exp(-(past[near] / _JOIN) ** 2) * (_smooth(past[near] / _CLOSE[0]) if native else 1.0)
    soft[near < native] = 0
    out = position.copy()
    out[near] += off * (soft * (flat / radius - 1))[:, None]
    return out


def _rings(rim: np.ndarray, first: float, axis: Line, place: np.ndarray, build: Build, thin: np.ndarray) -> np.ndarray:
    middle, _along, front = (v[0] for v in axis.frame(np.array([first])))
    centre = rim.mean(0)
    off = rim - centre
    off -= (off @ _along)[:, None] * _along
    angle, radius = np.arctan2(off @ axis.side, off @ front), np.linalg.norm(off, axis=1)
    own = section(np.full(len(rim), _RIM if first < _FULL else first), angle, build)
    size = np.median(radius / own)
    # Дальше от запястья столбцы расходятся поровну
    turn = np.unwrap(angle)
    even = np.linspace(0, np.sign(turn[-1] - turn[0]) * 2 * np.pi, len(rim), endpoint=False)
    even += (turn - even).mean()
    fade, slow = (_smooth((place - first) / length) for length in (_FADE, _OVAL))
    # Овал уходит медленнее неровностей: сойди он сразу, рука за запястьем сужалась бы
    rough = radius / own / size - 1
    oval = np.linalg.lstsq(_twice(angle), rough, rcond=None)[0]
    rough = rough - _twice(angle) @ oval
    angle = turn + (even - turn) * fade
    shaped = place - (first - _RIM) * (1 - (place - first) / (_FULL - first)).clip(0, 1) if first < _FULL else place
    radius = thin * size * section(shaped, angle, build) * (1 + _twice(angle) @ oval * (1 - slow) + rough * (1 - fade))
    shape = place.shape
    at, _along, front = (v.reshape(*shape, 3) for v in axis.frame(place.reshape(-1)))
    return (at + (1 - fade)[..., None] * (centre - middle - ((centre - middle) @ _along[0, 0]) * _along[0, 0])
            + radius[..., None] * (np.cos(angle)[..., None] * front + np.sin(angle)[..., None] * axis.side)).reshape(-1, 3)


def _smooth(share: np.ndarray) -> np.ndarray:
    share = share.clip(0, 1)
    return share * share * (3 - 2 * share)


def _twice(angle: np.ndarray) -> np.ndarray:
    return np.stack([np.cos(2 * angle), np.sin(2 * angle)], -1)


def _rim_uv(hand: Mesh, ring: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Развёртка концов каждого края, как в его треугольнике"""
    corner = {(int(t[k]), int(t[(k + 1) % 3])): (n, k) for n, t in enumerate(hand.tri) for k in range(3)}
    cell = [corner[int(a), int(b)] for a, b in zip(ring, np.roll(ring, -1))]
    return (np.array([hand.uv[n, k] for n, k in cell]), np.array([hand.uv[n, (k + 1) % 3] for n, k in cell]))
