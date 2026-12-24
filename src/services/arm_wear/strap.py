"""Часы на руке: садятся на запястье настоящей толщины

В игре запястье под ремешком сжато поворотом кисти. Целое оно выше циферблата,
поэтому часы приподнимаются, а рука остаётся своей формы
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Mapping, Optional, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Body, Joint, Links, dense
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.pose import worlds
from src.services.arm_wear.surface import samples, unit
from src.services.arm_wear.twist import Helper
from src.services.arm_wear.watch import SLIDES
from src.services.mdl_anims import MdlAnims

_NEAR = 5.0                 # дальше от запястья ремешка не бывает
_FRAMES = 6                 # столько кадров каждой анимации хватает, чтобы увидеть все повороты
_TURNS, _STEP = 24, 0.25    # клетка поверхности часов: доля круга и юниты вдоль руки
_ROUND = 0.5                # часы на руке охватывают её, а карманные лежат в ладони
_OUT = 0.3                  # грань смотрит наружу, это не изнанка ремешка
_UNDER = 0.08               # на столько рука ниже верха часов
_SLOPE = 2.0                # у края ремешка рука сразу своей толщины
_LIFT, _FINE = 1.0, 0.05    # выше часы не поднимаются, и с каким шагом ищется место
_DIAL = 0.85                # косинус: точки руки прямо под циферблатом
_MOST, _ENDS, _CLOSE = 0.995, 0.3, 0.05    # цена того, что ремешок входит в руку, и самого сдвига
_SCREEN = re.compile(r'(\$attachment\s+"controlpanel\w+"\s+"([^"]+)"\s+)([-\d.]+\s+[-\d.]+\s+[-\d.]+)', re.IGNORECASE)


class Strap:
    """Часы на руке `side` модели с анимациями `moves`. `body` уже с костями скрутки"""

    def __init__(self, body: Body, moves: str, reader, helpers: Sequence[Helper], side: str) -> None:
        self._order = list(body.joints)
        joints = {j.name.lower(): b for b, j in body.joints.items()}
        self._slides = joints.get(SLIDES)
        self._elbow, self._wrist = (body.joints[joints[f"bip_{part}_{side}"]].world[:3, 3]
                                    for part in ("lowerarm", "hand"))
        self._front = unit((self._wrist - self._elbow)[None])[0]
        prop = np.repeat(body.prop(), 3)
        weight = dense([own for own, p in zip(body.links, prop) if p], self._order)
        self._bone = int(weight.sum(0).argmax())
        self._place, normal, self._weight = samples(
            body.position[prop].reshape(-1, 3, 3), body.normal[prop].reshape(-1, 3, 3),
            weight.reshape(-1, 3, len(self._order)))
        arm = [self._order.index(joints[f"bip_{part}_{side}"]) for part in ("lowerarm", "hand")]
        #: (матрицы костей, ось руки, верх часов) по кадрам, где часы на руке
        self._seen = []
        for pose in _poses(body, moves, reader, helpers):
            axis = _Axis(*((pose[i] @ np.append(at, 1.0))[:3] for i, at in zip(arm, (self._elbow, self._wrist))))
            top = axis.top(_posed(pose, self._place, self._weight), _posed(pose, normal, self._weight, 0.0))
            if top is not None:
                self._seen.append((pose, axis, top))

    def lift(self, bodies: Sequence[Body], pieces: Sequence[Piece]) -> np.ndarray:
        """Поднимает часы целиком, чтобы рука и то, что на ней надето, не закрывали
        циферблат. Возвращает сдвиг в покое"""
        around = [(b.position, b.links, np.repeat(~b.prop(), 3)) for b in bodies]
        around += [(p.position, p.links, None) for p in pieces]
        tight, ways = [np.zeros(0)], [np.zeros((0, 3))]
        for position, links, mine in around:
            rows = self._near(position, links, mine)
            own, weight = position[rows], dense([links[c] for c in rows], self._order)
            for pose, axis, top in self._seen:
                point = _posed(pose, own, weight)
                tight.append(axis.over(point, top))
                ways.append(axis.out(point) @ pose[self._bone][:3, :3])
        over, way = np.concatenate(tight), np.concatenate(ways)
        near = over > -_LIFT
        over, way = over[near], way[near]
        if over.max(initial=0.0) <= 0.0:
            return np.zeros(3)
        up = self._facing()
        dial = way @ up > _DIAL

        def cost(high: float) -> float:
            left = (over - high * (way @ up)).clip(0.0)
            # Концы ремешка в отдельных кадрах могут войти в руку: снизу их не видно
            return left[dial].max(initial=0.0) + _ENDS * np.quantile(left, _MOST) + _CLOSE * high

        best = min(np.arange(0.0, _LIFT, _FINE), key=cost) * up
        for body in bodies:
            for corner in np.flatnonzero(np.repeat(body.prop(), 3)):
                body.move(int(corner), body.position[corner] + best, body.links[corner])
        return best

    def _facing(self) -> np.ndarray:
        """Куда в покое смотрит циферблат, поперёк руки"""
        # Ремешок снизу открыт, поэтому в среднем часы смотрят туда же, куда циферблат
        up = np.mean([axis.out(_posed(pose, self._place, self._weight)).mean(0) @ pose[self._bone][:3, :3]
                      for pose, axis, _top in self._seen], 0)
        along = np.mean([axis.way @ pose[self._bone][:3, :3] for pose, axis, _top in self._seen], 0)
        return unit((up - along * (up @ along) / (along @ along))[None])[0]

    def _near(self, position: np.ndarray, links: Sequence[Links], mine: Optional[np.ndarray]) -> np.ndarray:
        """Точки у запястья. Рукав, что ездит сам, не в счёт"""
        slides = np.array([sum(w for b, w in own if b == self._slides) > 0.5 for own in links], bool)
        return np.flatnonzero(~slides & (np.abs((position - self._wrist) @ self._front) < _NEAR)
                              & (True if mine is None else mine))


def screens(qc_path: str, joints: Mapping[int, Joint], shift: np.ndarray) -> None:
    """Экран часов рисует игра между точками крепления: он идёт за часами"""
    path = Path(qc_path)
    turn = {j.name.lower(): j.world[:3, :3] for j in joints.values()}

    def moved(found: "re.Match[str]") -> str:
        own = turn.get(found[2].lower())
        if own is None:
            return found[0]
        at = np.array(found[3].split(), float) + own.T @ shift
        return found[1] + " ".join(f"{v:.4f}" for v in at)

    text = path.read_text(encoding="utf-8", errors="surrogateescape")
    path.write_text(_SCREEN.sub(moved, text), encoding="utf-8", errors="surrogateescape")


def _poses(body: Body, moves: str, reader, helpers: Sequence[Helper]) -> List[np.ndarray]:
    """Матрицы костей из покоя в кадры, в порядке `body.joints`"""
    anims = MdlAnims(reader.read(moves))
    out = []
    for name in anims.anims:
        frames = anims.frames(name)
        if frames is None:
            continue
        world = worlds(anims, frames[np.unique(np.linspace(0, len(frames) - 1, _FRAMES).astype(int))], helpers)
        still = np.tile(np.eye(4), (len(next(iter(world.values()))), 1, 1))
        out += list(np.stack([world[j.name.lower()] @ np.linalg.inv(j.world) if j.name.lower() in world else still
                              for j in body.joints.values()], 1))
    return out


def _posed(pose: np.ndarray, point: np.ndarray, weight: np.ndarray, spot: float = 1.0) -> np.ndarray:
    """`spot` 0 - это направления, а не места"""
    return np.einsum("vb,bij,vj->vi", weight, pose[:, :3], np.column_stack([point, np.full(len(point), spot)]))


class _Axis:
    """Предплечье в кадре"""

    def __init__(self, elbow: np.ndarray, wrist: np.ndarray) -> None:
        self._start = wrist
        self.way = (wrist - elbow) / np.linalg.norm(wrist - elbow)
        side = np.cross(self.way, np.eye(3)[np.argmin(np.abs(self.way))])
        side /= np.linalg.norm(side)
        self._round = np.array([side, np.cross(self.way, side)])

    def _place(self, point: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(вдоль руки, угол вокруг неё, сколько от оси)"""
        away = point - self._start
        across = away @ self._round.T
        return away @ self.way, np.arctan2(across[:, 1], across[:, 0]), np.linalg.norm(across, axis=1)

    def top(self, watch: np.ndarray, normal: np.ndarray) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Верх часов по клеткам. None - они не на руке"""
        across = (watch - self._start) @ self._round.T
        down, turn, high = self._place(watch[((normal @ self._round.T) * across).sum(1) > _OUT * np.linalg.norm(across, axis=1)])
        cell = np.column_stack([np.floor(down / _STEP), np.floor((turn / (2 * np.pi) + 0.5) * _TURNS) % _TURNS])
        cells, index = np.unique(cell, axis=0, return_inverse=True)
        if len(np.unique(cells[:, 1])) < _ROUND * _TURNS:
            return None
        height = np.zeros(len(cells))
        np.maximum.at(height, index.reshape(-1), high)
        return (cells[:, 0] + 0.5) * _STEP, ((cells[:, 1] + 0.5) / _TURNS - 0.5) * 2 * np.pi, height

    def over(self, point: np.ndarray, top: Tuple[np.ndarray, np.ndarray, np.ndarray]) -> np.ndarray:
        """На сколько точки выше часов, у тех, что ниже, меньше нуля"""
        down, turn, high = self._place(point)
        along, angle, height = top
        around = (turn[:, None] - angle + np.pi) % (2 * np.pi) - np.pi
        gap = np.hypot(down[:, None] - along, height * around)
        limit = (height - _UNDER + _SLOPE * (gap - _STEP).clip(0.0)).min(1)
        return high - limit

    def out(self, point: np.ndarray) -> np.ndarray:
        """Куда от оси руки смотрят точки"""
        return unit(((point - self._start) @ self._round.T) @ self._round)
