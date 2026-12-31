"""Быстрые пути одевания рук: ответ у них тот же, что у долгих"""

from unittest.mock import patch

import numpy as np

from src.services.arm_wear import arms, build, garment, ink, surface
from tests.test_arm_wear import _NO_GAME, _arm, _garment


def test_hands_from_the_stock_are_the_same_and_stay_untouched(tmp_path):
    made = []

    def make(own):
        made.append(own)
        own[0].move(0, (1.0, 2.0, 3.0), [(0, 1.0)])
        return own, len(made)

    body = _arm(tmp_path / "arm.smd")
    was = body.position.copy()
    first, number = arms.kept(("test", str(tmp_path)), [body], make)
    first[0].move(1, (9.0, 9.0, 9.0), [(1, 1.0)])
    first[0].material[0] = "other"
    again, same = arms.kept(("test", str(tmp_path)), [body], make)
    assert number == same == len(made) == 1 and np.array_equal(body.position, was)
    assert again[0].position[0].tolist() == [1.0, 2.0, 3.0] and np.array_equal(again[0].position[1:], was[1:])
    assert again[0].material == body.material and again[0].rows[:2] == ["", body.rows[1]]
    # Другие руки - другой ответ
    body.move(5, (0.0, 0.0, 7.0), body.links[5])
    assert arms.kept(("test", str(tmp_path)), [body], make)[1] == 2


def test_second_item_lies_as_on_fresh_hands(tmp_path):
    def dressed(name, *radii):
        (tmp_path / name).mkdir()
        _arm(tmp_path / name / "arm.smd")
        path = str(tmp_path / name / "arm.smd")
        with patch.object(build, "_bodies", return_value=[path]), \
                patch.object(build, "_player", return_value=_garment(2.0, 0, 30)), \
                patch.object(garment, "read", side_effect=[_garment(r, 5, 18) for r in radii]):
            build.dress("arm.qc", "c_medic_arms", "medic", [f"models/{r}.mdl" for r in radii], _NO_GAME)
        return open(path, encoding="utf-8").read()

    fresh = dressed("a", 2.3)
    dressed("b", 2.6, 2.4)
    assert dressed("c", 2.3) == fresh


def test_distinct_rows_match_numpy():
    rows = np.random.default_rng(1).integers(-2, 3, (500, 4)).astype(float) * 0.5
    rows[rows == 0] *= -1
    want = np.unique(rows, axis=0, return_index=True, return_inverse=True)
    for mine, theirs in zip(surface.distinct(rows), want):
        assert np.array_equal(mine, theirs.reshape(mine.shape))


def test_pieces_keep_the_order_of_rows():
    rows = np.arange(1000.0).reshape(-1, 2)
    assert np.array_equal(ink.pieces(lambda a, b: a + b[:, None], rows, rows[:, 0], size=7), rows + rows[:, :1])


def test_edge_colour_spreads_evenly_and_over_the_border():
    face = np.full((9, 12), -1)
    face[4, 0] = 5
    got = ink._widened(face, 2)
    y, x = np.nonzero(got == 5)
    assert set(zip(y.tolist(), x.tolist())) == {(4 + dy, dx % 12) for dy in range(-2, 3) for dx in range(-2, 3)}
