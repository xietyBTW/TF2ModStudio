"""Готовые оси кадра из weapon_quirks.ITEM_POSE_BASIS"""

from src.data.weapon_quirks import ITEM_POSE_BASIS
from src.services import item_pose_hint


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def test_bases_are_rotations():
    # makeBasis во вьювере ждёт поворот: перекос или зеркало исказили бы модель
    for key, b in ITEM_POSE_BASIS.items():
        r, u, k = b["right"], b["up"], b["back"]
        for v in (r, u, k):
            assert abs(_dot(v, v) - 1) < 0.01, key
        assert abs(_dot(r, u)) < 0.01 and abs(_dot(r, k)) < 0.01 and abs(_dot(u, k)) < 0.01, key
        assert all(abs(c - d) < 0.01 for c, d in zip(_cross(r, u), k)), key


def test_hint_carries_basis():
    assert item_pose_hint.for_weapon("c_pocket_watch") == {"basis": ITEM_POSE_BASIS["c_pocket_watch"]}
