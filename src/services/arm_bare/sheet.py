"""Картинка голых рук: у левой и правой своя половина, и рука на ней без повторов

У игры обе руки на одном месте картинки, а продолжение руки отражало её же. Поэтому
наклейка с левой руки выходила и на правой, и ещё раз выше по той же. Здесь кисть
лежит, как в игре, а рука, что за ней выросла, отдельной полосой под ней. Там же и родное
предплечье, которое на картинке игры сжато
"""

from __future__ import annotations

import threading
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property
from typing import Callable, Dict, Mapping, NamedTuple, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from src.services.arm_bare import arm, hand
from src.services.arm_bare.looks import brush
from src.services.arm_bare.looks.classes import LOOKS
from src.services.arm_bare.looks.layers import DRAWN, WHOLE, folded
from src.services.arm_bare.looks.spot import Spot, marks
from src.services.arm_bare.looks.stamp import Print, faded, shaded, stamped, usual
from src.services.arm_bare.strip import sides
from src.services.arm_wear import ink
from src.services.arm_wear.arms import Body
from src.services.arm_wear.skin_art import LAYERS, Stroke, Style, Tattoo
from src.services.arm_wear.surface import corners

_CELL = 1024                # пикселей на картинку рук игры
_GAP = 0.02                 # от картинки игры до полосы
_DIM, _BLOCK = 0.8, 8       # где руки нет, картинка темнее, но не ближе такой клетки к коже
_EDGE, _PAST = 2, 6         # пикселей внутрь от края развёртки и наружу: там у картинки игры тёмный фон
_CUT = np.pi                # по какому углу полоса разрезана: снизу, от камеры дальше всего
_FLAT = np.pi / 2           # шире бывает только треугольник среза в конце плеча
_OVER = "hair", "dirt", "blood"     # слои поверх наколок
_AT_ONCE = 4                # слоёв разом: каждому нужны сотни мегабайт
_warm: "weakref.WeakSet[Sheet]" = weakref.WeakSet()


class Strip(NamedTuple):
    """Полоса руки под кистью, меры в картинках рук. Числа у класса одни: его руки бывают и в
    модели часов, и там полоса должна лечь туда же"""
    top: float                  # где она начинается, вниз от картинки игры меньше нуля
    start: float                # от какого места руки
    long: float                 # длина предплечья
    wide: float                 # обхват запястья
    upper: float = 1.08         # во сколько раз плечо длиннее предплечья
    native: bool = False        # предплечье родное, но у локтя на пиксель игры приходится сразу много кожи


_STRIPS: Dict[str, Strip] = {
    "pyro": Strip(0.40, 0.2, 0.48, 0.65), "medic": Strip(0.40, 0.2, 0.48, 0.65), "spy": Strip(0.415, 0.07, 0.58, 0.58),
    "soldier": Strip(0.0, 0.17, 0.385, 0.60), "demoman": Strip(0.0, 0.17, 0.385, 0.60),
    "engineer": Strip(0.0, 0.75, 0.46, 0.56), "scout": Strip(0.0, 0.1, 0.46, 0.50, native=True),
    # У этих край кисти на картинке игры сжат почти в линию, поэтому полоса берёт и его
    "heavy": Strip(0.0, -0.2, 0.40, 0.66, native=True), "sniper": Strip(0.0, -0.2, 0.41, 0.56, 0.85, native=True)}


@dataclass(eq=False)
class Sheet:
    """Что где лежит: одни и те же треугольники на картинке игры и на своей"""
    own: np.ndarray             # (T, 3, 2)
    laid: np.ndarray            # (T, 3, 2)
    spot: np.ndarray            # (T, 3, 9) место на руке, см. looks.spot.marks
    size: Tuple[int, int]
    room: Mapping[str, object] = field(default_factory=dict)       # где кожу видно, см. room.room
    _ready: Dict[tuple, np.ndarray] = field(default_factory=dict, repr=False)
    _layers: Dict[Tuple[str, int], np.ndarray] = field(default_factory=dict, repr=False)
    _prints: Dict[Tattoo, Print] = field(default_factory=dict, repr=False)
    _strokes: Tuple[Tuple[Stroke, ...], Dict[str, np.ndarray]] = field(default=((), {}), repr=False)    # мазки и что вышло
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    _each: Dict[str, threading.Lock] = field(default_factory=lambda: {name: threading.Lock() for name in DRAWN}, repr=False)

    def picture(self, skin: np.ndarray, look: str = "", style: Style = Style()) -> np.ndarray:
        """`skin` - картинка кожи на развёртке игры, `look` - чей вид кожи поверх, см. LOOKS"""
        with self._lock:
            out = plain = self.plain(skin)
            if look and style.power:
                drawn = self.drawn(skin, look, style.seed)
                out = drawn if style.power == 1 else plain + (drawn.astype(np.float32) - plain) * np.float32(style.power)
            return self._dressed(out, style, self.usual(plain)) if style.layers or style.tattoos or style.strokes else out

    def plain(self, skin: np.ndarray) -> np.ndarray:
        """Одна кожа, без своего вида, слоёв и наколок"""
        with self._lock:
            return self._kept((hash(skin.tobytes()),), lambda: self._painted(np.asarray(skin, np.float32)))

    def drawn(self, skin: np.ndarray, look: str, seed: int) -> np.ndarray:
        """Кожа со своим видом в полную силу"""
        with self._lock:
            return self._kept((hash(skin.tobytes()), look, seed), lambda: self._drawn(self.plain(skin), look, seed))

    def usual(self, plain: np.ndarray) -> float:
        return usual(plain, self.worn)

    def layer(self, name: str, shuffle: int) -> np.ndarray:
        """(N, 4) по пикселям `worn`, см. layers.folded"""
        with self._lock:
            arms = self._spot()
        return self._layer(arms, name, shuffle)

    def _layer(self, arms: Spot, name: str, shuffle: int) -> np.ndarray:
        # Слой считается долго: разные рисуются одновременно
        with self._each[name]:
            found = self._layers.get((name, shuffle))
            if found is None:
                found = folded(name, arms.again(shuffle))
                self._layers.pop(next((k for k in list(self._layers) if k[0] == name), None), None)
                self._layers[name, shuffle] = found
            return found

    @cached_property
    def grain(self) -> np.ndarray:
        """(N, 6) по пикселям `worn`, см. brush.grain"""
        with self._lock:
            return brush.grain(self._spot())

    def _brushed(self, strokes: Tuple[Stroke, ...]) -> Dict[str, np.ndarray]:
        if self._strokes[0] != strokes:
            faces = np.repeat(brush.facing(self.spot)[:, None], 3, 1)
            canvas = brush.Canvas(self._spot(), self.grain, self._layout.on(faces, self.size))
            self._strokes = strokes, canvas.painted(strokes)
        return self._strokes[1]

    def faded(self) -> np.ndarray:
        """(N,) по пикселям `worn`, см. stamp.faded"""
        with self._lock:
            return faded(self._spot())

    @property
    def worn(self) -> np.ndarray:
        """(H, W) где на картинке рука"""
        with self._lock:
            return self._spot().worn

    def _dressed(self, picture: np.ndarray, style: Style, usual: float) -> np.ndarray:
        """Слои, нарисованное кистью и наколки поверх. Волосы, грязь и кровь ложатся и на наколки"""
        arms, out = self._spot(), picture.astype(np.float32)
        skin = out[arms.worn]
        order = dict(style.shuffle)
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            drawn = dict(pool.map(lambda own: (own[0], self._layer(arms, own[0], order.get(own[0], 0))), style.layers))

        powers, brushed = dict(style.layers), self._brushed(style.strokes) if style.strokes else {}
        usual_state = np.broadcast_to(np.float32([0, 0, 0, 1]), skin.shape)

        def lay(over: bool) -> None:
            for name in LAYERS:
                power = powers.get(name, 0)
                if (name in _OVER) != over or not power and name not in brushed:
                    continue
                if name in brushed or name == "blood":
                    brush.lay(skin, name, power / 100, drawn.get(name), brushed.get(name, usual_state), self.grain)
                else:
                    skin[:] *= drawn[name] * np.float32(power / 100 / WHOLE) + np.float32(1 - power / 100)

        lay(False)
        whole = [t._replace(power=100) for t in style.tattoos]
        self._prints = {t: self._prints.get(t) or stamped(arms, t) for t in whole}
        shade = shaded(skin, usual) if whole else None
        for t, own in zip(whole, style.tattoos):
            self._prints[t].on(skin, own.power / 100, shade)
        lay(True)
        out[arms.worn] = skin
        return out

    @cached_property
    def _layout(self) -> ink.Layout:
        # Готовые места пикселей занимают сотни мегабайт: держит их только один лист
        for other in list(_warm):
            if other is not self and other._lock.acquire(blocking=False):
                other.__dict__.pop("_layout", None)
                other.__dict__.pop("_arms", None)
                other.__dict__.pop("grain", None)
                other._strokes = (), {}
                other._layers.clear()
                other._prints.clear()
                _warm.discard(other)
                other._lock.release()
        _warm.add(self)
        return ink.Layout(self.own, self.laid)

    @cached_property
    def _arms(self) -> Spot:
        return Spot(self._layout.on(self.spot, self.size), self._layout.worn(self.size))

    def _spot(self) -> Spot:
        return self._arms

    def _kept(self, key: tuple, make: Callable[[], np.ndarray]) -> np.ndarray:
        """Рисуется картинка секунды. У красных и синих она своя, поэтому помнятся две
        обычные и две с рисунком"""
        found = self._ready.pop(key, None)
        found = make().clip(0, 255).round().astype(np.uint8) if found is None else found
        alike = [k for k in self._ready if len(k) == len(key)]
        for old in alike[:-1]:
            del self._ready[old]
        self._ready[key] = found
        return found

    def _drawn(self, plain: np.ndarray, look: str, seed: int) -> np.ndarray:
        arms, out = self._spot(), plain.astype(np.float32)
        out[arms.worn] = LOOKS[look].paint(out[arms.worn], arms.again(seed))
        return out

    def _painted(self, skin: np.ndarray) -> np.ndarray:
        layout, (wide, high) = self._layout, self.size
        out = layout.carried(_healed(skin, self.own), self.size)
        worn = layout.worn(self.size)
        near = worn.reshape(high // _BLOCK, _BLOCK, wide // _BLOCK, _BLOCK).any((1, 3))
        near = ink.around(ink.around(near[..., None].astype(np.float32)) > 0) > 0
        out[..., :3] *= _DIM + (1 - _DIM) * ink.resized(near.astype(np.float32), self.size, Image.BILINEAR)
        return out


def lay(bodies: Sequence[Body], rows: Sequence[np.ndarray], tf2_class: str, material: str,
        build: arm.Build) -> Optional[Sheet]:
    """Переносит кожу `rows` на свою картинку, меши правятся на месте"""
    strip = _STRIPS[tf2_class]
    own, laid, spot = [], [], []
    for body, mine in zip(bodies, rows):
        side = sides(body)
        for number, s in enumerate("lr"):
            tris = np.flatnonzero(mine & (side == s))
            if not len(tris):
                continue
            corner = corners(tris)
            uv, position = body.uv[corner], body.position[corner]
            rest = hand.rest(body.joints, s)
            axis = arm.line(rest)._replace(bend=build.bend)
            ring = axis.ring(position.reshape(-1, 3))
            past = uv[..., 1].min(1) > arm.GROWN / 2
            if strip.native:
                past = ring[0].reshape(-1, 3).min(1) > strip.start
            to = np.where(past[:, None, None], _strip(strip, build, *ring), uv)
            for part in (past, ~past):
                if part.any() and _mirrored(to[part], position[part], body.normal[corner][part]):
                    to[part, :, 0] = 1 - to[part, :, 0]
            to = (to + [number, 1]) / 2
            own.append(uv.copy())
            laid.append(to)
            spot.append(marks(rest, axis, position.reshape(-1, 3), *ring).reshape(-1, 3, 9))
            for c, at in zip(corner.reshape(-1), to.reshape(-1, 2)):
                body.wrap(int(c), at)
            for t in tris:
                body.material[t] = material
    if not own:
        return None
    return Sheet(*map(np.concatenate, (own, laid, spot)), (2 * _CELL, 2 * _CELL))


def _healed(skin: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Картинка игры, где край кожи такой же, как рядом с ним. Под рукавом он был не
    виден, а на голой руке шёл тёмной линией там, где она растёт дальше"""
    high, wide = skin.shape[:2]
    worn = ink.covered(uv, (wide, high))
    sure, near = ~_grown(~worn, _EDGE), _grown(worn, _PAST)
    out = skin.copy()
    for _ in range(_EDGE + _PAST):
        y, x = np.nonzero(near & ~sure)
        total, count = np.zeros((len(y), skin.shape[2]), np.float32), np.zeros((len(y), 1), np.float32)
        for dy, dx in ink.BESIDE:
            at = (y + dy) % high, (x + dx) % wide
            total += out[at] * sure[at][:, None]
            count += sure[at][:, None]
        found = count[:, 0] > 0
        out[y[found], x[found]] = total[found] / count[found]
        sure[y[found], x[found]] = True
    return out


def _grown(mask: np.ndarray, times: int) -> np.ndarray:
    for _ in range(times):
        mask = np.logical_or.reduce([mask, *(np.roll(mask, step, (0, 1)) for step in ink.BESIDE)])
    return mask


def _strip(strip: Strip, build: arm.Build, place: np.ndarray, angle: np.ndarray) -> np.ndarray:
    angle = ((angle - _CUT) % (2 * np.pi)).reshape(-1, 3)
    # Треугольник поперёк разреза остаётся целым у одного из краёв
    angle += 2 * np.pi * np.round((angle[:, :1] - angle) / (2 * np.pi))
    if strip.native:
        # Срез вокруг руки не развернуть: он лежит, как виден спереди
        angle = np.where(np.ptp(angle, axis=1, keepdims=True) < _FLAT, angle, np.pi + np.sin(angle - np.pi))
    girth = 1 + (np.interp(place, *build.girth.T) - 1) * build.strength
    way = np.where(place < 1, place - strip.start, 1 - strip.start + (place - 1) * strip.upper)
    return np.stack([0.5 + (angle.reshape(-1) / (2 * np.pi) - 0.5) * strip.wide * girth,
                     strip.top - _GAP - way * strip.long], -1).reshape(-1, 3, 2)


def _mirrored(uv: np.ndarray, position: np.ndarray, normal: np.ndarray) -> bool:
    """Читалась бы надпись на картинке задом наперёд"""
    a, b = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    front = (np.cross(position[:, 1] - position[:, 0], position[:, 2] - position[:, 0]) * normal.sum(1)).sum(1)
    return float(((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) * np.sign(front)).sum()) < 0
