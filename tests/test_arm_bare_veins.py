import numpy as np
import pytest

from src.services.arm_bare.looks import veins
from src.services.arm_bare.looks.spot import Spot, unrolled
from src.services.arm_wear.surface import nearest


def _arms():
    """Обе руки трубами: по строкам обход, по столбцам от пальцев к плечу, костяшки на тыле кисти"""
    high, wide = 256, 512
    y, x = np.mgrid[:high, :wide]
    left = x < wide // 2
    along = (x % (wide // 2)) / (wide // 2) * 24 - 5
    turn = (y + 0.5) / high * 2 * np.pi - np.pi
    away = np.degrees(turn) * np.where(left, 1, -1)
    knuckle = np.min([np.hypot(along + 3.5, np.radians(away - at) * 2.5) for at in (45, 75, 105, 135)], 0)
    point = np.stack([along, 2.5 * np.cos(turn), 2.5 * np.sin(turn) + 20 * left], -1)
    values = np.dstack([point, along, np.cos(turn), np.sin(turn), np.full(x.shape, 2.5), left, knuckle])
    return values.reshape(-1, 9), np.ones((high, wide), bool)


def _nets(spot):
    for side in (True, False):
        mine = spot.left == side
        place = unrolled(spot.along[mine], spot.turn[mine], spot.far[mine])
        arm = veins._Arm(place, spot.knuckle[mine], 1 if spot.true_left[mine][0] else -1)
        yield arm, veins._net(arm, spot.dice(40))


@pytest.mark.parametrize("seed", range(12))
def test_veins_are_one_net_on_the_skin(seed):
    for arm, lines in _nets(Spot(*_arms(), seed)):
        joined = {0}
        gaps = np.array([[min(np.linalg.norm(a.path - end, axis=1).min() for end in b.path[[0, -1]]) for a in lines] for b in lines])
        near = np.minimum(gaps, gaps.T) < 0.12
        for _ in lines:
            joined |= {n for n in range(len(lines)) if near[n, list(joined)].any()}
        assert joined == set(range(len(lines)))
        for n, line in enumerate(lines):
            assert np.linalg.norm(np.diff(line.path, axis=0), axis=1).max() < 0.12
            assert np.abs(np.linalg.norm(line.path[:, 1:], axis=1) - 2.5).max() < 0.1
            # Обрывается только тонкая вена или та, что ушла под мышцу плеча
            for end, wide in ((line.path[0], line.wide[0]), (line.path[-1], line.wide[-1])):
                alone = min(np.linalg.norm(o.path - end, axis=1).min() for k, o in enumerate(lines) if k != n) > 0.12
                assert not alone or wide < 0.07 or end[0] > 14


def test_arms_mirror_each_other_and_variants_differ():
    values, worn = _arms()
    (left, one), (right, two) = _nets(Spot(values, worn))
    for a, b in zip(one, two):
        # Петляют они навстречу друг другу
        assert nearest(a.path * (1, 1, -1), b.path, 1)[1].max() < 0.35
    seen = [veins.drawn(Spot(values, worn, seed))[0] for seed in (0, 1, 2)]
    assert all(0.02 < (part > 0.3).mean() < 0.2 for part in seen)
    assert np.abs(seen[0] - seen[1]).max() > 0.5 and np.abs(seen[1] - seen[2]).max() > 0.5


def test_forearm_has_veins_when_the_hand_is_missing():
    """У руки без кисти костяшек нет"""
    values, worn = _arms()
    values[:, 8] = 99
    spot = Spot(values, worn)
    deep = veins.drawn(spot)[0]
    assert deep[spot.along < -1.5].max() == 0 and deep[(spot.along > 2) & (spot.along < 10)].max() > 0.9
