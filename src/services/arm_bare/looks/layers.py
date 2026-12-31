"""Слои на голой коже: живость, вены, синяки, шрамы, волосы, грязь, кровь

Слой - стопка смывок, сложенная в одну. От силы слоя она не зависит, поэтому считается
один раз, а ползунок только смешивает. Складывает слои и страница (viewer_skin_live.js)
"""

from __future__ import annotations

from typing import Callable, Dict, Iterator, List, NamedTuple, Tuple

import numpy as np

from src.services.arm_bare.looks import veins as net
from src.services.arm_bare.looks.flash import AROUND, Flash
from src.services.arm_bare.looks.spot import Bent, Spot, step
from src.services.arm_bare.looks.strokes import turned
from src.services.arm_wear.surface import wrapped

WHOLE = 200                             # столько в сложенном слое значит, что кожа прежняя
_VISIBLE = 65                           # градусов в обе стороны от игрока: дальше рисунок не попадёт в кадр


class Wash(NamedTuple):
    times: Tuple[float, float, float]   # во сколько раз кожа под ней другая по каналам
    share: np.ndarray                   # (N,) uint8
    shine: float = 1.0

    def on(self, skin: np.ndarray) -> None:
        at = np.flatnonzero(self.share)
        much = self.share[at, None] * np.float32(1 / 255)
        skin[at] *= 1 + (np.array([*self.times, self.shine], np.float32) - 1) * much


def _wash(times, share: np.ndarray, shine: float = 1.0) -> Wash:
    return Wash(times, (share.clip(0, 1) * 255).round().astype(np.uint8), shine)


def alive(spot: Spot) -> List[Wash]:
    """Кожа не одного тона: румянец на костяшках и пальцах, складки, поры, родинки"""
    warm = spot.noise(1.9, 30) + 0.35 * (spot.noise(0.6, 31) - 0.5)
    tips = step(-spot.along, 0.0, -0.75 * spot.fingers) * 0.55
    red = np.maximum(step(-spot.knuckle, -1.25, -0.25) * 0.9, tips)
    fine = spot.noise(0.10, 32) + 0.6 * (spot.noise(0.22, 33) - 0.5)
    ragged = 0.10 * (spot.noise(0.5, 34) - 0.5)
    folds = np.zeros(len(spot.along), np.float32)
    inside = step(np.cos(spot.behind), -0.5, 0.35)
    for x, deep, bow in ((0.05, 0.75, 0.14), (0.42, 0.5, -0.12)):
        line = 1 - step(np.abs(spot.along - x + ragged - bow * np.cos(spot.behind) ** 2), 0.0, 0.07)
        folds = np.maximum(folds, line * deep * (1 - inside) * step(spot.noise(0.8, 37), 0.25, 0.6))
    # У костяшки три складки поперёк пальца
    near = step(-spot.knuckle, -0.62, -0.25)
    folds = np.maximum(folds, near * step(np.cos((spot.along + ragged) * 2 * np.pi / 0.30), 0.55, 0.95) * 0.75)
    moles = Flash()
    dice = spot.dice(35)
    for x, y, size in zip(dice.uniform(0.8, 15, 18), dice.uniform(-AROUND / 2, AROUND / 2, 18), dice.uniform(0.03, 0.065, 18)):
        moles.dot((x, y), size)
    out = [_wash((1.02, 0.91, 0.91), step(warm, 0.42, 0.92)), _wash((0.99, 0.99, 0.93), step(-warm, -0.52, -0.08)),
           _wash((1.01, 0.76, 0.74), red * (0.7 + 0.6 * (spot.noise(0.4, 36) - 0.5))),
           _wash((0.93, 0.91, 0.90), step(fine, 0.42, 0.95)), _wash((1.05, 1.05, 1.05), step(-fine, -0.52, -0.08), 1.2),
           _wash((0.74, 0.60, 0.58), folds), _wash((0.58, 0.44, 0.40), moles.soft(0.015).on(spot, None, band=True) * 0.9)]
    return out + [w._replace(share=(w.share * 0.45).astype(np.uint8)) for w in veins(spot)]


def veins(spot: Spot) -> List[Wash]:
    deep, lit = net.drawn(spot)
    # На плече вены уходят под мышцу
    deep, lit = (part * (1 - step(spot.along, 11.0, 15.5)) for part in (deep, lit))
    # Где-то вена глубже, но совсем не пропадает: иначе сеть распадается на куски
    faint = 0.7 + 0.45 * spot.noise(1.4, 42)
    return [_wash((1.10, 1.08, 1.05), (lit - deep) * 0.9), _wash((0.72, 0.87, 0.96), deep * faint)]


def _patches(spot: Spot, dice: np.random.Generator, count: int, sizes: Tuple[float, float], rough: np.ndarray) -> Iterator[tuple]:
    """Пятна на виду, по очереди на обеих руках: (пиксели рядом, сколько радиусов до середины)"""
    for n in range(count):
        x, turn, size = dice.uniform(0.8, 9.2), np.radians(dice.uniform(-_VISIBLE, _VISIBLE)), dice.uniform(*sizes)
        # Дальше пятно не видно при любой неровности края
        at = np.flatnonzero((spot.left == bool(n % 2)) & (np.abs(spot.along - x) < 1.6 * size))
        yield at, np.hypot(spot.along[at] - x, wrapped(spot.turn[at] - turn) * spot.far[at]) / size + rough[at]


def bruises(spot: Spot) -> List[Wash]:
    dice = spot.dice(50)
    old, fresh = np.zeros((2, len(spot.along)), np.float32)
    for at, away in _patches(spot, dice, 6, (1.0, 1.9), 0.8 * (spot.noise(0.9, 51) - 0.5)):
        old[at] = np.maximum(old[at], step(-away, -1.15, -0.55))
        fresh[at] = np.maximum(fresh[at], step(-away, -0.8, -0.05) * dice.uniform(0.65, 1.0))
    return [_wash((0.96, 1.00, 0.74), old * 0.7), _wash((0.58, 0.46, 0.74), fresh * 0.9)]


def scars(spot: Spot) -> List[Wash]:
    halo, edge, core = np.zeros((3, len(spot.along)), np.float32)
    for left, kind in ((True, 60), (False, 61)):
        dice, cut = spot.dice(kind), Flash()
        for n in range(6):
            x, y = 0.6 + 1.5 * n + dice.uniform(-0.5, 0.5), dice.uniform(-2.2, 2.2)
            way, long, bow = np.linspace(-1, 1, 90), dice.uniform(0.5, 1.7), dice.uniform(-0.35, 0.35)
            dots = turned(np.column_stack([way * long, bow * way ** 2]), (x, y), dice.uniform(-80, 80))
            cut.taper(np.array(dots), dice.uniform(0.10, 0.19) * (1 - np.abs(way) ** 3) ** 0.7 + 0.02)
        for into, size in ((halo, 0.18), (edge, 0.06), (core, 0.02)):
            np.maximum(into, cut.soft(size).on(spot, left, 0.10), out=into)
    core = step(core, 0.35, 0.9)
    return [_wash((0.98, 0.78, 0.78), step(halo, 0.05, 0.6) * 0.5), _wash((0.72, 0.56, 0.58), step(edge, 0.10, 0.5) * (1 - core) * 0.8),
            _wash((1.10, 1.20, 1.20), core * (0.8 + 0.6 * (spot.noise(0.22, 62) - 0.5)), 1.6)]


def hair(spot: Spot) -> List[Wash]:
    """Гуще снаружи руки"""
    def thick(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return ((0.28 + 0.72 * (0.5 - 0.5 * np.cos(2 * np.pi * y / AROUND)))
                * np.interp(x, (spot.fingers * 0.35, 0, 4, 9, 15), (0.0, 0.12, 0.8, 1.0, 0.35)))
    return [_wash((0.36, 0.30, 0.28), hairs(spot, 70, thick))]


def hairs(spot: Spot, kind: int, thick: Callable[[np.ndarray, np.ndarray], np.ndarray], to: float = 15.0) -> np.ndarray:
    """(N,) волосы, `thick` - насколько густо у точки, `to` - докуда вдоль руки. На пальцах и ладони их нет"""
    out = np.zeros(len(spot.along), np.float32)
    for n, left in enumerate((True, False)):
        dice, flash = spot.dice(kind + n), Flash(to)
        count = round(7000 * (to + 3.2) / 18.2)
        x, y = dice.uniform(-3.2, to, count), dice.uniform(-AROUND / 2, AROUND / 2, count)
        keep = dice.random(count) < thick(x, y)
        lean, long, bow = dice.normal(0, 9, count), dice.uniform(0.35, 0.80, count), dice.uniform(-0.09, 0.09, count)
        way = np.linspace(0, 1, 4)
        for n in np.flatnonzero(keep):
            # К запястью и наружу
            dots = turned(np.column_stack([-way * long[n], bow[n] * np.sin(way * np.pi)]), (x[n], y[n]), np.sign(y[n]) * -28 + lean[n])
            flash.line(dots, 0.016, int(dice.integers(110, 255)), True)
        out = np.maximum(out, flash.on(spot, left, band=True))
    palm = step(-np.cos(spot.behind), -0.35, 0.15) * step(-spot.along, -4.0, 0.0)
    return out * (1 - palm)


def dirt(spot: Spot) -> List[Wash]:
    """Больше на пальцах и ладонях, выше запястья - мазками"""
    cloud = spot.noise(1.3, 80, Bent(0.8, 81, 0.5)) + 0.35 * (spot.noise(0.35, 82) - 0.5)
    hands = step(-spot.along, -1.2, 0.6 * -spot.fingers)
    rough = spot.noise(0.16, 83)
    grime = step(cloud + 0.34 * hands, 0.42, 1.10) * (0.55 + 0.45 * step(rough, 0.15, 0.85))
    specks = step(spot.noise(0.09, 87) + 0.25 * (cloud - 0.5), 0.80, 0.95) * 0.6
    smear, dice = Flash(), spot.dice(84)
    for _ in range(9):
        x, y, lean = dice.uniform(0.5, 11), dice.uniform(-3.4, 3.4), dice.uniform(-35, 35)
        for n in range(4):
            way = np.linspace(-1, 1, 50)
            dots = turned(np.column_stack([way * (1.5 - 0.2 * n), 0.34 * n - 0.15 * way ** 2]), (x, y), lean)
            smear.taper(np.array(dots), 0.26 * (1 - way ** 2) ** 0.5 + 0.02)
    grain = step(spot.noise(0.40, 85) + 0.4 * (rough - 0.5), 0.15, 0.95)
    return [_wash((0.48, 0.40, 0.33), np.maximum.reduce([grime, specks, smear.soft(0.12).on(spot) * grain * 0.85]) * 0.9, 0.4)]


def blood(spot: Spot) -> np.ndarray:
    """(N,) сколько крови: сбитые костяшки и несколько ссадин. Цветом её кладёт brush.lay, как и нарисованную"""
    out, dice = step(-spot.knuckle, -1.0, -0.35), spot.dice(95)
    for at, away in _patches(spot, dice, 6, (0.35, 0.8), 0.7 * (spot.noise(0.5, 96) - 0.5)):
        out[at] = np.maximum(out[at], step(-away, -1.15, -0.2) * dice.uniform(0.7, 1.0))
    return out


DRAWN: Dict[str, Callable] = {
    "alive": alive, "veins": veins, "bruises": bruises, "scars": scars, "hair": hair, "dirt": dirt, "blood": blood}


def folded(name: str, spot: Spot) -> np.ndarray:
    """(N, 4) uint8 во сколько раз слой меняет кожу и её блеск при полной силе, см. WHOLE. У крови - сколько её"""
    if name == "blood":
        return np.repeat((blood(spot) * WHOLE).round().astype(np.uint8)[:, None], 4, 1)
    out = np.ones((len(spot.along), 4), np.float32)
    for wash in DRAWN[name](spot):
        wash.on(out)
    return (out * WHOLE).round().clip(0, 255).astype(np.uint8)
