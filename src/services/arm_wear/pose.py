"""Где стоят кости рук в кадрах анимации, вместе с костями скрутки"""

from __future__ import annotations

from typing import Dict, Sequence

import numpy as np

from src.services.arm_wear.twist import Helper, euler, quaternion
from src.services.mdl_anims import MdlAnims


_FRAME = np.tan(np.radians(50.0)) * 3 / 4       # половина высоты кадра при viewmodel_fov 100
_WIDE = 16 / 9


def worlds(anims: MdlAnims, frames: np.ndarray, helpers: Sequence[Helper] = ()) -> Dict[str, np.ndarray]:
    """{имя кости строчными: (F, 4, 4)}. `frames` - из MdlAnims.frames"""
    out: Dict[str, np.ndarray] = {}
    names = [bone.name.lower() for bone in anims.bones]
    for i, bone in enumerate(anims.bones):
        local = _matrices(frames[:, i, :3], frames[:, i, 3:])
        out[names[i]] = out[names[bone.parent]] @ local if bone.parent >= 0 else local
    for helper in helpers:
        turn = helper.follow(quaternion(frames[:, names.index(helper.hand.lower()), 3:]))
        out[helper.name.lower()] = out[helper.parent.lower()] @ _matrices(helper.position, np.stack(euler(turn.T), -1))
    return out


def elbow_seen(moves: str, side: str, reader) -> bool:
    """Попадает ли локоть в кадр хоть раз"""
    anims = MdlAnims(reader.read(moves))
    clips = [frames for name in anims.anims if (frames := anims.frames(name)) is not None]
    at = np.concatenate([worlds(anims, frames)[f"bip_lowerarm_{side}"][:, :3, 3] for frames in clips])
    wide, _forward, high = np.abs(at).T
    # Глаз в нуле и смотрит вдоль -Y
    return bool(((at[:, 1] < 0) & (np.maximum(wide / _WIDE, high) < -at[:, 1] * _FRAME)).any())


def _matrices(position: np.ndarray, angles: np.ndarray) -> np.ndarray:
    (sr, sp, sy), (cr, cp, cy) = (np.moveaxis(f(angles), -1, 0) for f in (np.sin, np.cos))
    out = np.tile(np.eye(4), (len(angles), 1, 1))
    out[:, :3, :3] = np.stack([
        np.stack([cp * cy, sr * sp * cy - cr * sy, cr * sp * cy + sr * sy], -1),
        np.stack([cp * sy, sr * sp * sy + cr * cy, cr * sp * sy - sr * cy], -1),
        np.stack([-sp, sr * cp, cr * cp], -1)], -2)
    out[:, :3, 3] = position
    return out
