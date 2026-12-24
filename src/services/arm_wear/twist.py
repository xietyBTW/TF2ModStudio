"""Кости скрутки предплечья

От первого лица кисть бывает повёрнута вокруг предплечья на 150 градусов. Вершина,
поделённая между ними, уходит при этом к оси, и запястье сжимается, как фантик. У
голых рук это место закрыто рукавом, а у вещи открыто. Поэтому между предплечьем и
кистью ставятся ещё две кости, повёрнутые вслед за ней на треть и на две трети

В анимациях их нет, поворот считает сам движок (`$proceduralbones`): берёт среднее
по опорным положениям кисти, до которых недалеко. Опорные взяты из кадров класса.
Если движок их не посчитает, кости едут за предплечьем, как родной рукав

У голой руки скрутка идёт по всему предплечью, как у живой, и сгиб кисти туда не
доходит. Для неё свои шесть костей (`ROLL`) и ещё три в локте (`BEND`), веса им
даёт arm_bare.strip. Локоть гнётся до 140 градусов, и на одном сгибе заламывался бы
"""

from __future__ import annotations

import zlib
from dataclasses import replace
from itertools import chain
from pathlib import Path
from typing import Dict, List, Mapping, NamedTuple, Sequence, Tuple

import numpy as np

from src.services.arm_wear.arms import Body, Joint, Links, blend_links, row
from src.services.arm_wear.fit import Piece
from src.services.arm_wear.surface import halve, sections, unit
from src.services.mdl_anims import MdlAnims

_SHARES = (1 / 3, 2 / 3)
ROLL = "tf2sg_roll_"
ROLLS = 6
BEND = "tf2sg_bend_"
BENDS = 3
_BARE = (ROLL, BEND)
_SEEN = 32                          # больше опорных положений studiomdl не берёт
_REACH = np.radians(60.0)           # дальше опорное положение не влияет
_STEP = 0.2                         # на сколько доля кисти меняется вдоль одного ребра
_PASSES = 3
_FAR, _OFTEN = np.radians(90.0), 0.01
_BACK = np.array([1, -1, -1, -1])   # обратный поворот
_DELTA = 0x4                        # разностная анимация: поз в ней нет
_cache: Dict[Tuple[str, int], Tuple["Helper", ...]] = {}


class Helper(NamedTuple):
    """Кость скрутки или сгиба. Кватернионы (w, x, y, z) относительно родителя, он у
    неё общий с костью, за которой она идёт: с кистью или, в локте, с предплечьем"""
    name: str
    hand: str
    parent: str
    position: np.ndarray
    seen: np.ndarray                # (N, 4) опорные положения кисти, первое - покой
    turned: np.ndarray              # (N, 4) как при них повёрнута эта кость

    def follow(self, hand: np.ndarray) -> np.ndarray:
        """Поворот кости при положениях кисти (F, 4), как в DoQuatInterpBone"""
        far = 2 * np.arccos(np.abs(hand @ self.seen.T).clip(0, 1))
        weight = np.maximum(1 - far / _REACH, 0)
        total = weight.sum(1)
        out = np.zeros((len(hand), 4))
        for own, turned in zip(weight.T, self.turned):
            out += (own * np.where(out @ turned < 0, -1, 1))[:, None] * turned
        out[total <= 1e-3] = self.turned[0]
        return out / np.linalg.norm(out, axis=1, keepdims=True)


def helpers(moves: str, reader, bare: bool = False) -> Tuple[Helper, ...]:
    """`moves` - модель с анимациями рук, `bare` - вместе с костями голой руки"""
    data = reader.read(moves)
    if data is None:
        return ()
    key = moves, zlib.crc32(data)
    if key not in _cache:
        _cache[key] = tuple(_build(MdlAnims(data)))
    return tuple(h for h in _cache[key] if bare or not h.name.startswith(_BARE))


def _build(anims: MdlAnims) -> List[Helper]:
    number = {bone.name.lower(): i for i, bone in enumerate(anims.bones)}
    poses = [anims.frames(name) for name, at in anims.anims.items() if not anims._int(at + 12) & _DELTA]
    out = []
    for side in "lr":
        if (at := number.get(f"bip_lowerarm_{side}")) is not None:
            out += _bends(anims.bones[at], anims.bones[anims.bones[at].parent].name, side,
                          [p[:, at, 3:] for p in poses if p is not None])
        if (at := number.get(f"bip_hand_{side}")) is None:
            continue        # у часов шпиона рука одна
        bone = anims.bones[at]
        rest = quaternion(bone.rot[None])
        hand = np.concatenate([rest, *(quaternion(p[:, at, 3:]) for p in poses if p is not None)])
        axis = bone.pos / np.linalg.norm(bone.pos)
        moved = _times(hand, rest * _BACK)
        turn = _twist(moved, axis)
        often = (np.abs(turn) > _FAR).mean() >= _OFTEN
        turn = _unwrapped(turn)
        seen = _spread_out(hand)

        def helper(name: str, turned: np.ndarray) -> Helper:
            return Helper(name, bone.name, anims.bones[bone.parent].name, bone.pos, hand[seen], _times(turned, rest))

        out += [helper(f"{ROLL}{side}{i}", _around(axis, turn[seen] * i / ROLLS)) for i in range(1, ROLLS + 1)]
        if not often:
            continue        # запястье и так цело, а сгиб через лишние кости вздувал бы манжету
        bend = _times(moved[seen], _around(axis, turn[seen]) * _BACK)
        for i, share in enumerate(_SHARES, 1):
            # Сгиб делится так же: без него он весь приходился на край перчатки
            out.append(helper(f"tf2sg_twist_{side}{i}",
                              _times(_part(bend, share), _around(axis, turn[seen] * share))))
    return out


def _bends(bone, parent: str, side: str, angles: Sequence[np.ndarray]) -> List[Helper]:
    """Кости локтя: каждая согнута на свою долю"""
    rest = quaternion(bone.rot[None])
    fore = np.concatenate([rest, *map(quaternion, angles)])
    fore = fore[_spread_out(fore)]
    moved = _times(fore, rest * _BACK)
    return [Helper(f"{BEND}{side}{i}", bone.name, parent, bone.pos, fore,
                   _times(_part(moved, i / (BENDS + 1)), rest)) for i in range(1, BENDS + 1)]


def _around(axis: np.ndarray, angle: np.ndarray) -> np.ndarray:
    return np.column_stack([np.cos(angle / 2), np.sin(angle / 2)[:, None] * axis])


def _part(turn: np.ndarray, share: float) -> np.ndarray:
    """Доля поворота по короткой дороге"""
    turn = np.where(turn[:, :1] < 0, -turn, turn)
    size = np.linalg.norm(turn[:, 1:], axis=1)
    half = np.arctan2(size, turn[:, 0]) * share
    return np.column_stack([np.cos(half), turn[:, 1:] * (np.sin(half) / np.maximum(size, 1e-9))[:, None]])


def _twist(turn: np.ndarray, axis: np.ndarray) -> np.ndarray:
    angle = 2 * np.arctan2(turn[:, 1:] @ axis, turn[:, 0])
    return (angle + np.pi) % (2 * np.pi) - np.pi


def _unwrapped(angle: np.ndarray) -> np.ndarray:
    """Пол-оборота в одну сторону и в другую - одно положение кисти, а доли у них
    разные. Граница ставится там, где кисть почти не бывает"""
    known = np.unique(angle.round(3))
    gap = np.diff(np.append(known, known[0] + 2 * np.pi))
    edge = known[gap.argmax()] + gap.max() / 2
    if edge > np.pi:
        edge -= 2 * np.pi
    if edge > 0:
        return np.where(angle > edge, angle - 2 * np.pi, angle)
    return np.where(angle < edge, angle + 2 * np.pi, angle)


def _spread_out(hand: np.ndarray) -> List[int]:
    """Самые непохожие положения кисти, первым - нулевое"""
    chosen, near = [0], np.abs(hand @ hand[0])
    while len(chosen) < min(_SEEN, len(hand)):
        chosen.append(int(near.argmin()))
        near = np.maximum(near, np.abs(hand @ hand[chosen[-1]]))
    return chosen


class Twist:
    """Кости скрутки в мешах рук. У чужой модели рук нужных костей может не быть"""

    def __init__(self, bones: Sequence[Helper], joints: Mapping[int, Joint]) -> None:
        by_name = {joint.name.lower(): b for b, joint in joints.items()}
        self.bones = [h for h in bones if h.hand.lower() in by_name and h.parent.lower() in by_name]
        first = max(joints) + 1
        section = sections(joints)
        self.joints: Dict[int, Joint] = {}
        twisted = {by_name[h.hand.lower()] for h in self.bones if not h.name.startswith(_BARE)}
        names = {section[hand]: i for i, hand in enumerate(sorted(twisted), 1)}
        #: {кость: номер кисти с костями скрутки, 0 - не она}
        self._side = np.array([names.get(section.get(b), 0) for b in range(first + len(self.bones))])
        #: {кисть: (кости руки до запястья, кости скрутки по порядку)}
        self._limbs: Dict[int, Tuple[frozenset, List[int]]] = {}
        for number, bone in enumerate(self.bones, first):
            hand, parent = by_name[bone.hand.lower()], by_name[bone.parent.lower()]
            self.joints[number] = Joint(bone.name, parent, joints[hand].world)
            if bone.name.startswith(_BARE):
                continue
            arm = frozenset(b for b, name in section.items() if name == section[hand].replace("hand", "arm"))
            self._limbs.setdefault(hand, (arm, []))[1].append(number)

    @property
    def bare(self) -> Dict[int, Joint]:
        """Кости голой руки: веса им даёт не ткань, а сама рука"""
        return {b: joint for b, joint in self.joints.items() if joint.name.startswith(_BARE)}

    def wear(self, piece: Piece) -> Piece:
        """Вещь на костях скрутки"""
        position, normal, uv, links, material = piece.position, piece.normal, piece.uv, piece.links, piece.material
        for _ in range(_PASSES):
            if not (cut := self._long(links)).any():
                break
            a, b, parent = halve(cut)
            position, uv, material = (position[a] + position[b]) / 2, (uv[a] + uv[b]) / 2, material[parent]
            normal = unit(normal[a] + normal[b])
            links = [links[i] if i == j else blend_links([(links[i], 1.0), (links[j], 1.0)])
                     for i, j in zip(a.tolist(), b.tolist())]
        return replace(piece, position=position, normal=normal, uv=uv, material=material,
                       links=[self._spread(own) for own in links])

    def refine(self, body: Body) -> None:
        """Мельчит запястье рук, пока веса у него игровые"""
        for _ in range(_PASSES):
            if not (cut := self._long(body.links)).any():
                break
            body.split(cut)

    def _long(self, links: Sequence[Links]) -> np.ndarray:
        """Рёбра, вдоль которых скрутка набирается слишком быстро: прямое ребро
        срезает её поперёк руки"""
        corner = np.repeat(np.arange(len(links)), [len(own) for own in links])
        bone, weight = np.fromiter(chain.from_iterable(chain.from_iterable(links)), float).reshape(-1, 2).T
        share = np.bincount(3 * corner + self._side[bone.astype(int)], weight, 3 * len(links)).reshape(-1, 3, 3)[..., 1:]
        return (np.abs(share - np.roll(share, -1, 1)) > _STEP).any(2)

    def _spread(self, links: Links) -> Links:
        """Что вершина делила между рукой и кистью, делят соседние по скрутке кости"""
        for hand, (arm, between) in self._limbs.items():
            own = sum(w for b, w in links if b == hand)
            rest = [(b, w) for b, w in links if b in arm]
            whole = own + sum(w for _b, w in rest)
            # Доля руки бывает меньше точности числа, и делить её нечем
            if not own or whole == own:
                continue
            place = own / whole * (len(between) + 1)
            share = [max(0.0, 1 - abs(place - i)) for i in range(len(between) + 2)]
            return blend_links([
                ([(b, w) for b, w in links if b != hand and b not in arm], 1.0),
                (rest, share[0] * whole / (whole - own)),
                *(([(b, whole)], s) for b, s in zip([*between, hand], share[1:]))])
        return links

    def join(self, body: Body) -> None:
        """Кости и новые веса в меш рук"""
        for corner, links in enumerate(body.links):
            fresh = self._spread(links)
            if fresh is not links:
                body.links[corner] = fresh
                body.rows[corner] = row(body.position[corner], body.normal[corner], body.uv[corner], fresh)
        nodes, skeleton = [], []
        for number, joint in self.joints.items():
            local = np.linalg.inv(body.joints[joint.parent].world) @ joint.world
            nodes.append(f'{number} "{joint.name}" {joint.parent}\n')
            skeleton.append(f"{number} " + " ".join(f"{v:.6f}" for v in (*local[:3, 3], *_angles(local))) + "\n")
        head = body.head.splitlines(True)
        words = [line.split() for line in head]
        first = next(i for i, w in enumerate(words) if w[:1] == ["time"])
        head[first + 1:first + 1] = skeleton
        end = words.index(["end"])
        head[end:end] = nodes
        body.head = "".join(head)
        body.joints = {**body.joints, **self.joints}


def describe(bones: Sequence[Helper], qc_path: str, smd_path: str) -> None:
    """Правило поворота костей в QC"""
    if not bones:
        return
    from src.services.model_build_service import ModelBuildService

    path = Path(qc_path)
    text = []
    for bone in bones:
        text += [f"<helper> {bone.name} {bone.parent} {bone.parent} {bone.hand}",
                 "<basepos> " + _numbers(bone.position)]
        text += [f"<trigger> {np.degrees(_REACH):.0f} {_numbers(np.degrees(euler(seen)))} "
                 f"{_numbers(np.degrees(euler(turned)))} 0 0 0" for seen, turned in zip(bone.seen, bone.turned)]
        text.append("")
    path.with_name("twist.vrd").write_text("\n".join(text), encoding="utf-8")
    with open(path, "a", encoding="utf-8") as qc:
        qc.write('\n$proceduralbones "twist.vrd"\n')
    ModelBuildService.define_missing_bones(qc_path, smd_path)


def animate(clip: dict, bones: Sequence[Helper]) -> None:
    """Дорожки костей скрутки в клип превью. Номера кости у них нет: в сцене без
    вещей таких костей не бывает"""
    if not bones:
        return
    tracks = {track.get("name"): track for track in clip["tracks"]}
    for bone in bones:
        if (hand := tracks.get(bone.hand)) is None:
            continue
        turn = bone.follow(np.array(hand["quaternions"]).reshape(-1, 4)[:, [3, 0, 1, 2]])
        clip["tracks"].append({"name": bone.name, "positions": [],
                               "quaternions": turn[:, [1, 2, 3, 0]].round(5).ravel().tolist()})


def quaternion(angles: np.ndarray) -> np.ndarray:
    """(N, 4) из углов SMD (N, 3)"""
    (sx, sy, sz), (cx, cy, cz) = np.sin(angles.T / 2), np.cos(angles.T / 2)
    return np.column_stack([cx * cy * cz + sx * sy * sz, sx * cy * cz - cx * sy * sz,
                            cx * sy * cz + sx * cy * sz, cx * cy * sz - sx * sy * cz])


def euler(turn: np.ndarray) -> Tuple[float, float, float]:
    """Углы SMD из кватерниона"""
    w, x, y, z = turn
    return (np.arctan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)), np.arcsin(np.clip(2 * (w * y - z * x), -1, 1)),
            np.arctan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def _angles(m: np.ndarray) -> Tuple[float, float, float]:
    return (np.arctan2(m[2, 1], m[2, 2]), np.arcsin(np.clip(-m[2, 0], -1, 1)), np.arctan2(m[1, 0], m[0, 0]))


def _times(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Произведение кватернионов: сначала `b`, потом `a`"""
    (w0, x0, y0, z0), (w1, x1, y1, z1) = a.T, b.T
    return np.column_stack([w0 * w1 - x0 * x1 - y0 * y1 - z0 * z1, w0 * x1 + x0 * w1 + y0 * z1 - z0 * y1,
                            w0 * y1 - x0 * z1 + y0 * w1 + z0 * x1, w0 * z1 + x0 * y1 - y0 * x1 + z0 * w1])


def _numbers(values) -> str:
    return " ".join(f"{v:.4f}" for v in values)
