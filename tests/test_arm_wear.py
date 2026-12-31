"""Косметика на руках от первого лица: посадка, чистка, материалы, список в работе"""

import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image

from src.services import item_paint
from src.services.arm_wear import arms, build, catalog, fit, garment, materials, model, part, surface, tail, tuck
from src.shared.skin_rows import blue_row

_BONES = [("bip_upperarm_l", -1, 0.0), ("bip_lowerarm_l", 0, 10.0), ("bip_hand_l", 1, 10.0),
          ("Wrist_Control", 1, 5.0)]
_FOREARM, _HAND, _TWIST = 1, 2, 3
_NO_GAME = SimpleNamespace(read=lambda _path: None)


def _tube(radius, start, end, rings=9, sides=16):
    """Труба вдоль X: углы треугольников и нормали наружу"""
    x = np.linspace(start, end, rings)
    turn = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    out = np.stack([np.zeros(sides), np.cos(turn), np.sin(turn)], 1)
    corners, normals = [], []
    for i in range(rings - 1):
        for s in range(sides):
            n = (s + 1) % sides
            for ring, side in ((i, s), (i + 1, n), (i + 1, s), (i, s), (i, n), (i + 1, n)):
                corners.append(out[side] * radius + [x[ring], 0, 0])
                normals.append(out[side])
    return np.array(corners), np.array(normals)


def _owner(x):
    return 0 if x < 10 else 1 if x < 20 else 2


def _arm(path, *tubes):
    """SMD руки: плечо, предплечье и кисть вдоль X, 0..30. `tubes` - её детали:
    радиус, начало, конец, материал, кость по месту"""
    lines = ["version 1", "nodes", *(f'  {i} "{n}" {p}' for i, (n, p, _x) in enumerate(_BONES)), "end",
             "skeleton", "time 0", *(f"  {i} {x} 0 0 0 0 0" for i, (_n, _p, x) in enumerate(_BONES)), "end",
             "triangles"]
    for radius, start, end, material, owner in tubes or [(2.0, 0.0, 30.0, "hands", _owner)]:
        position, normal = _tube(radius, start, end, rings=31)
        mesh = SimpleNamespace(position=position, normal=normal, uv=np.zeros((len(position), 2)),
                               links=[[(owner(x), 1.0)] for x in position[:, 0]])
        for c in range(0, len(position), 3):
            lines.append(material)
            lines += arms.lines(mesh, np.arange(c, c + 3))
    path.write_text("\n".join([*lines, "end", ""]), encoding="utf-8")
    return arms.read(str(path))


def _garment(radius, start, end, names=None, owner=_owner):
    position, normal = _tube(radius, start, end)
    bones = tuple(garment.Bone(n, p, np.block([[np.eye(3), np.array([[10.0 * i], [0], [0]])],
                                               [np.zeros((1, 3)), 1]]), True)
                  for i, (n, p) in enumerate(names or [(n, p) for n, p, _x in _BONES[:3]]))
    bone = np.zeros((len(position), 3), int)
    bone[:, 0] = [owner(x) for x in position[:, 0]] if names is None else 0
    weight = np.tile([1.0, 0, 0], (len(position), 1))
    return garment.Garment(bones, position, normal, position[:, :2], bone, weight,
                           np.zeros(len(position) // 3, int), ("coat",), ("models/x/",),
                           (("coat",), ("coat_blue",)), {"coat": "coat", "coat_blue": "coat_blue"})


def _only(cloth, corner):
    return replace(cloth, material=cloth.material[corner[::3]],
                   **{k: getattr(cloth, k)[corner] for k in ("position", "normal", "uv", "bone", "weight")})


# Описание вещи

def test_wear_from_disk_is_checked():
    good = model.from_dict({"model": "models\\player\\Items\\coat.MDL", "row": 999, "name": "Coat",
                            "paint": ["#AABBCC"], "visible": 0})
    assert good.model == "models/player/items/coat.mdl" and good.row == 64
    assert good.paint == ("#aabbcc", "#aabbcc") and good.visible
    assert model.from_dict(good.to_dict()) == good
    for bad in ("models/../../secret.mdl", "coat.mdl", "models/a/b.vmt", "", None):
        assert model.from_dict({"model": bad}) is None
    assert model.shown([{**good.to_dict(), "visible": False}, "мусор", good.to_dict()]) == [good]


# Геометрия

def test_along_matches_a_plain_ray_test():
    rng = np.random.default_rng(3)
    tri = rng.uniform(-3, 3, (60, 3, 3))
    face = surface.unit(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
    point, normal = rng.uniform(-3, 3, (80, 3)), surface.unit(rng.normal(size=(80, 3)))
    got = surface.along(point, normal, tri, np.repeat(face[:, None], 3, 1), 1.0, 3.0)
    for i in range(len(point)):
        best = np.inf
        for t in range(len(tri)):
            if normal[i] @ face[t] <= 0.2:
                continue
            u, v, h = np.linalg.solve(np.column_stack([tri[t, 1] - tri[t, 0], tri[t, 2] - tri[t, 0], -normal[i]]),
                                      point[i] - tri[t, 0])
            if u >= -0.01 and v >= -0.01 and u + v <= 1.01 and -1.0 < h < 3.0:
                best = min(best, h)
        assert got.height[i] == pytest.approx(best)
    hit = np.isfinite(got.height)
    assert hit.any()
    where = np.einsum("nk,nkc->nc", got.where[hit], tri[got.triangle[hit]])
    assert np.abs(where - (point + normal * got.height[:, None].clip(-9, 9))[hit]).max() < 0.2


def test_nearest_matches_pairwise_distances():
    rng = np.random.default_rng(1)
    points, cloud = rng.normal(size=(50, 3)) + 100, rng.normal(size=(40, 3)) + 100
    rows, gaps = surface.nearest(points, cloud, 3)
    full = np.linalg.norm(points[:, None] - cloud[None], axis=2)
    assert np.sort(gaps, 1) == pytest.approx(np.sort(full, 1)[:, :3])
    assert np.take_along_axis(full, rows, 1) == pytest.approx(gaps)


def test_a_long_triangle_is_found_from_its_far_end():
    """Соседи отбираются по середине, а она у длинного треугольника далеко"""
    tri = np.array([[[0, -1, 0], [0, 1, 0], [40, 0, 0]]], float)
    point = np.array([[1.0, 0.0, -0.5], [1.2, 0.0, -0.5]])
    up = np.array([[0.0, 0.0, 1.0]])
    hit = surface.along(point, np.repeat(up, 2, 0), tri, np.repeat(up[None], 3, 1), 1.0, 1.0)
    assert hit.height == pytest.approx([0.5, 0.5])


def test_neighbours_match_the_full_table():
    """Поиск идёт пачками по месту: ни один сосед не должен выпасть"""
    points = np.random.default_rng(2).uniform(-20, 20, (900, 3))
    cloud = np.random.default_rng(3).uniform(-20, 20, (700, 3))
    full = np.linalg.norm(points[:, None] - points[None], axis=2)
    seen = np.zeros_like(full, bool)
    for part, close, gap in surface.around(points, 4.0):
        seen[np.ix_(part, close)] = gap < 16.0
    assert (seen == (full < 4.0)).all()
    rows, gaps = surface.nearest(points, cloud, 1)
    apart = np.linalg.norm(points[:, None] - cloud[None], axis=2)
    assert (rows[:, 0] == apart.argmin(1)).all() and gaps[:, 0] == pytest.approx(apart.min(1))


def test_split_edges_leave_no_cracks(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    before = len(body.rows)
    body.refine(lambda a, b: (np.abs((a[:, 0] + b[:, 0]) / 2 - 15) < 3) & (np.linalg.norm(a - b, axis=1) > 0.6))
    assert len(body.rows) > before
    tri = body.position.round(4).reshape(-1, 3, 3)
    edges = {}
    for t in tri:
        for k in range(3):
            edge = frozenset(map(tuple, (t[k], t[(k + 1) % 3])))
            edges[edge] = edges.get(edge, 0) + 1
    # Одиночные рёбра бывают только на двух открытых концах трубы
    assert all(all(p[0] in (0.0, 30.0) for p in edge) for edge, n in edges.items() if n == 1)


def test_untouched_arm_is_written_back_as_it_was(tmp_path):
    path = tmp_path / "arm.smd"
    body = _arm(path)
    was = path.read_text(encoding="utf-8")
    arms.write(body, str(path), np.ones(len(body.material), bool))
    assert path.read_text(encoding="utf-8").split() == was.split()


# Посадка и чистка

def test_sleeve_hides_the_arm_and_leaves_the_rest(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 5, 18))
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    x = body.position.reshape(-1, 3, 3)[:, :, 0]
    assert not keep[((x > 7) & (x < 16)).all(1)].any()
    assert keep[(x > 18.5).all(1)].all() and keep[(x < 4.5).all(1)].all()
    left = body.position.reshape(-1, 3, 3)[keep].reshape(-1, 3)
    covered = (left[:, 0] > 5.1) & (left[:, 0] < 17.9)
    # У кромки рука остаётся, но уходит под ткань радиуса 2,3
    assert covered.any() and np.linalg.norm(left[covered][:, 1:], axis=1).max() < 2.3


def test_strap_does_not_cut_the_arm_between_straps(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    skin = fit.Skin(_garment(2.0, 0, 30), [body])
    for start in (12.0, 16.0):
        tuck.refine(body, skin.seat(_garment(2.3, start, start + 1.5)))
    keep = np.ones(len(body.material), bool)
    for start in (12.0, 16.0):
        keep &= tuck.tuck(body, skin.seat(_garment(2.3, start, start + 1.5)))
    x = body.position.reshape(-1, 3, 3)[:, :, 0]
    assert keep[((x > 13.6) & (x < 15.9)).all(1)].all()


def test_pinhole_in_a_sleeve_does_not_keep_the_arm(tmp_path, monkeypatch):
    """У шпиона из-за трёх точек под складкой оставалась треть родного рукава"""
    middle = np.array([[4.0, 0, 2], [4.2, 0, 2], [4.9, 0, 2]])
    ring = np.array([[4.0, 2, 0], [4.0, 0, 2], [4.0, -2, 0]])
    for hole, kept in ((middle, 0), (ring, 3)):
        monkeypatch.setattr(tuck, "_over", lambda point, *_a: (surface.Hits(
            np.full(len(point), np.inf), None, None), None))
        point = np.repeat(hole, 2, axis=0)
        tri = np.arange(len(point)).reshape(-1, 2)[:, [0, 1, 1]]
        found, _near = tuck._gaps(point, tri, np.arange(len(point)), [np.ones_like(point)], None, np.ones(len(point)))
        assert len(found) == kept


def test_flared_cuff_rides_on_the_forearm(tmp_path):
    """Раструб висит над кистью, но в игре едет за предплечьем и на сгибе её
    не трогает"""
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(3.8, 14, 23, owner=lambda x: _FOREARM))
    assert all(own == [(_FOREARM, 1.0)] for own in piece.links)
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    hand = (body.position.reshape(-1, 3, 3)[:, :, 0] > 21.5).all(1)
    assert keep[hand].all()
    assert all(body.links[c] == [(_HAND, 1.0)] for c in np.flatnonzero(np.repeat(hand, 3)))


def test_hand_sticking_out_of_the_cuff_is_hidden_anyway(tmp_path):
    """Рукав подрывника гнётся с кистью и шире нарукавника самурая"""
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "sleeve", lambda x: _HAND))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.0, 5, 18, owner=lambda x: _FOREARM))
    piece.position = piece.position * [1, 0.85, 0.85]
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    x = body.position.reshape(-1, 3, 3)[:, :, 0]
    assert not keep[((x > 7) & (x < 16)).all(1)].any()


def test_native_sleeve_much_thicker_than_the_cloth_is_hidden_behind_the_elbow(tmp_path):
    body = _arm(tmp_path / "arm.smd", (4.0, 0.0, 30.0, "sleeve", _owner))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.2, 0, 18))
    tuck.refine(body, piece)
    x = body.position.reshape(-1, 3, 3)[tuck.tuck(body, piece)][:, :, 0]
    assert not (x < 8).all(1).any()


@pytest.mark.parametrize("shift", (0.0, 2.5))
def test_lining_of_a_bracer_does_not_hide_the_other_side_of_the_elbow(tmp_path, shift):
    """У скаута рука тянулась сквозь себя к изнанке наруча. У солдата пластина
    наплечника косая и заходит за ось руки"""
    body = _arm(tmp_path / "arm.smd")
    bracer = _garment(2.3, 6, 16)
    flip = np.arange(len(bracer.position)).reshape(-1, 3)[:, ::-1].reshape(-1)
    bracer = _only(replace(bracer, position=bracer.position[flip] + [0, shift, 0], normal=-bracer.normal[flip]),
                   np.repeat((bracer.position[flip][:, 1].reshape(-1, 3) < 0.1).all(1), 3))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(bracer)
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    front = (body.position.reshape(-1, 3, 3) > [10.2, 1.8 if shift else 1, -9]).all((1, 2))
    assert keep[front].all()
    assert np.linalg.norm(body.position[np.repeat(front, 3)][:, 1:], axis=1).min() > 1.8


def test_hand_in_a_tight_cuff_bends_with_it(tmp_path):
    """У хэви манжета уже перчатки: своими весами перчатка рвала её на сгибе"""
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.1, 14, 23, owner=lambda x: _FOREARM))
    tuck.refine(body, piece)
    keep = np.repeat(tuck.tuck(body, piece), 3)
    at = np.flatnonzero(keep & (body.position[:, 0] > 21) & (body.position[:, 0] < 22.5))
    assert len(at) and all(body.links[c] == [(_FOREARM, 1.0)] for c in at)


def _bent(cloth, turn=0.6):
    """Та же рука персонажа, согнутая в локте"""
    c, s = np.cos(turn), np.sin(turn)
    spin = np.eye(4)
    spin[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    spin[:3, 3] = [10 - 10 * c, -10 * s, 0]
    upper = cloth.position[:, 0] < 10
    position, normal = cloth.position.copy(), cloth.normal.copy()
    position[upper] = position[upper] @ spin[:3, :3].T + spin[:3, 3]
    normal[upper] = normal[upper] @ spin[:3, :3].T
    shoulder = replace(cloth.bones[0], world=spin @ cloth.bones[0].world)
    return replace(cloth, bones=(shoulder, *cloth.bones[1:]), position=position, normal=normal)


def test_sleeve_goes_along_the_arm_and_keeps_its_size(tmp_path):
    """Рука скаута прямая, целиком на предплечье и толще, чем у персонажа"""
    body = _arm(tmp_path / "arm.smd", (2.5, 0.0, 30.0, "hands", lambda x: _FOREARM if x < 20 else _HAND))
    piece = fit.Skin(_bent(_garment(2.0, 0, 30)), [body]).seat(_bent(_garment(2.1, 2, 18)))
    away = np.abs(piece.position[:, 0] - 10) > 2.5
    assert np.linalg.norm(piece.position[away][:, 1:], axis=1) == pytest.approx(2.1, abs=0.15)
    assert piece.position[:, 0].min() == pytest.approx(2, abs=0.5)
    assert all(own == [(_FOREARM, 1.0)] for own in piece.links)


@pytest.mark.parametrize("shoulder", (4.0, -4.0))
def test_sleeve_cut_off_the_body_ends_with_the_arm(tmp_path, shoulder):
    """Дальше рукав держит туловище, а у модели рук его нет"""
    body = _arm(tmp_path / "arm.smd")
    coat = _garment(2.3, -10, 18)
    coat.bone[coat.position[:, 0] < shoulder, 0] = 3
    coat = replace(coat, bones=(*coat.bones, garment.Bone("bip_spine_3", -1, np.eye(4), True)))
    x = fit.Skin(_garment(2.0, 0, 30), [body]).seat(coat).position[:, 0]
    assert x.min() == pytest.approx(0, abs=0.5)
    # Край ровный: после него сразу следующее кольцо ткани
    assert np.isclose(x, x.min()).sum() >= 16 and x[x > x.min() + 0.01].min() > x.min() + 0.4


def _shoulder_edges(piece):
    """Где вдоль руки открытые края ткани, кроме манжеты"""
    x = piece.position[surface.border(piece.position)][:, :, 0]
    return x[(x < 17).all(1)]


@pytest.mark.parametrize("material, player, start, grows", (
    ("hands", 4, 4.5, True),            # дальше рука персонажа ушла под одежду
    ("hands", 0, 4.5, False),           # повязка на голой руке остаётся повязкой
    ("scout_hands", 0, 2.0, True),      # там на персонаже рукав футболки
    ("scout_hands", 0, 4.5, False)))
def test_sleeve_reaches_the_end_of_the_arm_only_from_under_something(tmp_path, material, player, start, grows):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, material, _owner))
    coat = _garment(2.3, start, 18)
    piece = fit.Skin(_garment(2.0, player, 30), [body]).seat(coat)
    assert _shoulder_edges(piece) == pytest.approx(0 if grows else start, abs=0.3)
    # Новая полоса красится той же тканью, а не соседней деталью текстуры
    assert piece.uv.min(0) == pytest.approx(coat.uv.min(0), abs=0.05)
    assert piece.uv.max(0) == pytest.approx(coat.uv.max(0), abs=0.05)


def test_strap_is_not_stretched_to_the_shoulder(tmp_path):
    """Ремень с пряжкой у медика заменял собой весь рукав до плеча"""
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 7.5, 30), [body]).seat(_garment(2.3, 7, 8.5))
    assert np.ptp(piece.position[:, 0]) == pytest.approx(1.5, abs=0.1)


def test_arm_goes_straight_through_the_bottom_of_a_cuff(tmp_path):
    """Манжета закрыта сзади донышком, и рука сужалась под него"""
    body = _arm(tmp_path / "arm.smd")
    cuff = _garment(2.7, 14, 18)
    ring = np.unique(cuff.position[cuff.position[:, 0] < 14.01].round(6), axis=0)
    ring = ring[np.argsort(np.arctan2(ring[:, 2], ring[:, 1]))]
    cone = np.concatenate([[[12.0, 0, 0], a, b] for a, b in zip(ring, np.roll(ring, -1, 0))])
    count, repeat = len(cone), len(cone) // 3
    cuff = replace(cuff, position=np.concatenate([cuff.position, cone]), uv=np.concatenate([cuff.uv, cone[:, :2]]),
                   normal=np.concatenate([cuff.normal, np.repeat(surface.unit(cone[1::3] - [16.7, 0, 0]), 3, axis=0)]),
                   bone=np.concatenate([cuff.bone, np.tile([1, 0, 0], (count, 1))]),
                   weight=np.concatenate([cuff.weight, np.tile([1.0, 0, 0], (count, 1))]),
                   material=np.concatenate([cuff.material, np.zeros(repeat, int)]))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(cuff)
    tuck.refine(body, piece)
    keep = np.repeat(tuck.tuck(body, piece), 3)
    seen = body.position[keep & (body.position[:, 0] < 13.8)]
    assert np.linalg.norm(seen[:, 1:], axis=1).min() > 1.8


def test_sleeve_goes_on_with_its_own_pattern(tmp_path):
    """Рисунок полосы - с ткани ниже края, той же стороны шва развёртки"""
    body = _arm(tmp_path / "arm.smd")
    coat = _garment(2.3, 5, 18)
    turn = np.arctan2(coat.position[:, 2], coat.position[:, 1]).reshape(-1, 3) % (2 * np.pi)
    turn = np.where((turn < 0.01) & (turn.max(1, keepdims=True) > np.pi), 2 * np.pi, turn).reshape(-1)
    coat = replace(coat, uv=np.column_stack([coat.position[:, 0], turn * 2.3]))
    piece = fit.Skin(_garment(2.0, 11, 30), [body]).seat(coat)
    end = piece.position[:, 0] < 0.1
    seat = np.arctan2(piece.position[end, 2], piece.position[end, 1]) % (2 * np.pi) * 2.3
    off = np.abs(piece.uv[end, 1] - seat)
    assert np.minimum(off, np.abs(off - 2 * np.pi * 2.3)).max() < 0.8
    assert 6 < piece.uv[end, 0].min() and piece.uv[end, 0].max() < 8.5


@pytest.mark.parametrize("ends, reaches", ((17.0, True), (15.0, False)))
def test_cuff_that_meets_the_glove_goes_into_it(tmp_path, ends, reaches):
    """Косой край то доходил до перчатки медика, то нет, и в щель белел рукав"""
    body = _arm(tmp_path / "arm.smd", (1.8, 0.0, 17.0, "sleeve", _owner), (2.0, 17.0, 30.0, "hands", _owner))
    coat = _garment(1.9, 5, ends)
    x, y, z = coat.position.T
    coat = replace(coat, position=np.column_stack([x + 0.2 * y * (x > ends - 0.1), y, z]))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(coat)
    cuff = piece.position[surface.border(piece.position)][:, :, 0]
    assert (cuff[(cuff > 12).all(1)].min() > 17.3) == reaches


def test_slanted_sleeve_leaves_no_slits_by_the_shoulder(tmp_path):
    """Край вдоль руки задевал ткань самого рукава и считался не последним"""
    body = _arm(tmp_path / "arm.smd")
    coat = _garment(2.3, 5, 18)
    x, y, z = coat.position.T
    # Вырез сбоку, и вся вещь закручена вокруг руки
    keep = np.repeat(((x > 9) | (y < 1)).reshape(-1, 3).all(1), 3)
    turn = 0.06 * x
    coat = replace(coat, position=np.column_stack([x, y * np.cos(turn) - z * np.sin(turn),
                                                   y * np.sin(turn) + z * np.cos(turn)]))
    piece = fit.Skin(_garment(2.0, 11, 30), [body]).seat(_only(coat, keep))
    assert _shoulder_edges(piece) == pytest.approx(0, abs=0.3)


@pytest.mark.parametrize("half", (True, False))
def test_scrap_of_a_cape_does_not_hang_on_the_shoulder(tmp_path, half):
    body = _arm(tmp_path / "arm.smd")
    cape = _garment(2.6, -10, 6)
    cape.bone[cape.position[:, 0] < 3, 0] = 3
    cape = replace(cape, bones=(*cape.bones, garment.Bone("bip_spine_3", -1, np.eye(4), True)))
    if half:
        cape = _only(cape, np.repeat((cape.position[:, 1].reshape(-1, 3) > -0.1).all(1), 3))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(cape)
    assert (piece is None) == half


def test_corner_of_the_trim_does_not_stay_on_the_sleeve(tmp_path):
    """Красная кайма «Калёной кольчуги» под цвет комбинезона"""
    body = _arm(tmp_path / "arm.smd")
    coat = _garment(2.3, -6, 18)
    trim = ((coat.position[:, 0] < 0.1) & (coat.position[:, 1] > -0.1)).reshape(-1, 3).all(1)
    coat = replace(coat, uv=coat.uv + 100 * np.repeat(trim, 3)[:, None])
    slant = coat.position + np.where(coat.position[:, :1] < 6, [[2.0, 0, 0]], 0)
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(replace(coat, position=slant))
    assert piece.uv.max() < 100
    assert _shoulder_edges(piece) == pytest.approx(0, abs=0.3)


def test_arm_stays_longer_under_cloth_that_hangs_high(tmp_path):
    """Под свитер инженера видно сбоку, под облегающий рукав нет"""
    left = []
    for radius in (2.2, 3.0):
        body = _arm(tmp_path / "arm.smd")
        piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(radius, 2, 18))
        tuck.refine(body, piece)
        x = body.position.reshape(-1, 3, 3)[tuck.tuck(body, piece)][:, :, 0]
        left.append(x[(x < 18).all(1)].min(1)[(x[(x < 18).all(1)] > 10).all(1)].min())
    assert left[0] - left[1] > 1


def test_dent_under_a_loose_cuff_has_no_teeth():
    """Кромка широкой манжеты прорезала запястье зубцами: соседние вершины
    уходили то на юнит, то никуда"""
    x = np.arange(0.0, 8.0, 0.5)
    point = np.column_stack([x, 0 * x, 0 * x])
    size = np.where((x > 2) & (x < 6), np.arange(len(x)) % 2, 0.0)
    even = np.maximum(tuck._even(size, point), size)
    assert (even >= size).all() and even[0] == 0.0
    assert np.abs(np.diff(even)).max() < 0.7 and np.abs(np.diff(even[6:11])).max() < 0.1


def test_short_sleeve_does_not_tear_an_arm_that_misses_its_shoulder_bone(tmp_path):
    """Кость плеча у скаута смотрит вбок, а рука прямая: соседние вершины тонули
    одна на пять юнитов, другая никуда"""
    body = _arm(tmp_path / "arm.smd", (2.5, 0.0, 30.0, "hands", _owner))
    player = _bent(_garment(2.0, 0, 30), 1.2)
    body.joints[0] = replace(body.joints[0], world=player.bones[0].world)
    piece = fit.Skin(player, [body]).seat(_bent(_garment(2.3, 0, 7), 1.2))
    tuck.refine(body, piece)
    before = body.position.copy()
    keep = np.repeat(tuck.tuck(body, piece), 3)
    moved = np.linalg.norm(body.position - before, axis=1)[keep & (before[:, 0] < 9)]
    assert 0 < moved.max() < 1.1


def test_arm_does_not_show_between_its_sunk_vertices():
    """Вершины уже под тканью, а середина торчит из её складки"""
    fold = np.array([[[0, -9, 1], [5, -9, 3], [5, 9, 3]], [[0, -9, 1], [5, 9, 3], [0, 9, 1]]], float)
    mirror = (fold * [-1, 1, 1])[:, ::-1]
    normal = surface.unit(np.array([[-0.4, 0, 1]]))[0]
    cloth = (np.concatenate([fold, mirror]),
             np.concatenate([np.tile(normal, (2, 3, 1)), np.tile(normal * [-1, 1, 1], (2, 3, 1))]))
    point = np.array([[-2, -1, 1.4], [2, -1, 1.4], [2, 1, 1.4], [-2, 1, 1.4]])
    tri = np.array([[0, 1, 2], [0, 2, 3]])
    way = np.tile([0.0, 0.0, 3.0], (4, 1))
    sink = np.zeros_like(point)
    tuck._press(sink, point, tri, way, cloth)
    assert (point + sink)[:, 2].max() < 1.0
    # Уже утоплена до предела: дальше ось, и рука вылезла бы с другой стороны
    deep = np.tile([0.0, 0.0, -tuck._THIN * 3.0], (4, 1))
    sink = deep.copy()
    tuck._press(sink, point - deep, tri, way, cloth)
    assert sink == pytest.approx(deep)


def test_strip_on_a_glove_sinks_with_it():
    """Тёмная кромка перчатки медика лежит на ней отдельной полоской"""
    x = np.arange(0.0, 4.0, 0.25)
    glove = np.column_stack([x, 0 * x, 0 * x])
    point = np.concatenate([glove, glove + [0.1, 0, 0.05]])
    sink = np.zeros_like(point)
    sink[:len(x), 2], sink[len(x):, 2] = -1.0, -0.4
    tuck._smooth(sink, point, np.arange(len(point)))
    assert (point + sink)[len(x):, 2] == pytest.approx((point + sink)[:len(x), 2] + 0.05, abs=0.03)


def test_only_the_outer_side_of_a_cuff_gets_a_lining(tmp_path):
    """У подкладки самой вещи оборот смотрит наружу и проступал пятнами"""
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.6, 16, 22))
    count = len(piece.material)
    assert len(build.lined(piece, body.joints).material) == 2 * count
    inner = replace(piece, position=piece.position.reshape(-1, 3, 3)[:, ::-1].reshape(-1, 3), normal=-piece.normal)
    assert len(build.lined(inner, body.joints).material) == count


def test_cloth_follows_the_sleeve_and_not_the_skin_below(tmp_path):
    """Кожа под рукавом шпиона крутится своей костью, и ткань её рвалась"""
    body = _arm(tmp_path / "arm.smd", (1.5, 8.0, 20.0, "hands", lambda x: _TWIST), (2.0, 0.0, 19.0, "sleeve", _owner),
                (1.5, 20.0, 30.0, "hands", lambda x: _HAND))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 11, 19.5))
    assert not any(b == _TWIST for own in piece.links for b, _w in own)


def _gloved(path):
    """Рука инженера: перчатка с раструбом поверх кожи. И такой же персонаж"""
    body = _arm(path, (1.5, 0.0, 19.0, "skin", _owner), (2.5, 14.0, 30.0, "glove", lambda x: max(_owner(x), _FOREARM)))
    return body, fit.Skin(_joined(_garment(1.5, 0, 19), _garment(2.5, 14, 30)), [body])


def _joined(*cloths):
    return replace(cloths[0], **{name: np.concatenate([getattr(c, name) for c in cloths])
                                 for name in ("position", "normal", "uv", "bone", "weight", "material")})


def test_sleeve_goes_inside_the_glove(tmp_path):
    body, skin = _gloved(tmp_path / "arm.smd")
    piece = skin.seat(_garment(2.0, 5, 22))
    assert len(piece.over) == 1
    assert piece.position[:, 0].max() < 17                      # внутри перчатки ткани нет
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    glove = np.array([m == "glove" for m in body.material])
    at = body.position[np.repeat(glove, 3)]
    assert keep[glove].all() and np.linalg.norm(at[:, 1:], axis=1).min() > 2.4
    assert not keep[~glove & (np.abs(body.position.reshape(-1, 3, 3)[:, :, 0] - 10) < 3).all(1)].any()


def _suited(path):
    """Рука шпиона: пиджак уже и короче, чем на персонаже, из него видна рубашка"""
    body = _arm(path, (2.0, 0.0, 18.0, "spy_hands_red", _owner), (1.8, 12.0, 18.8, "spy_hands_red", _owner),
                (1.2, 17.0, 30.0, "spy_hands_red", _owner))
    player = _joined(_garment(3.0, 0, 19), _garment(2.7, 13, 19.8), _garment(1.2, 17, 30))
    return body, fit.Skin(player, [body])


def _jacket(body):
    """(место вдоль руки, радиус) углов пиджака на предплечье"""
    own = np.repeat(np.isin(body.part, [p for p, how in body.alike.items() if not how.inner]), 3)
    return body.position[own][:, 0], np.linalg.norm(body.position[own][:, 1:], axis=1)


def test_narrow_sleeve_gets_the_shape_it_has_on_the_player(tmp_path):
    body, _skin = _suited(tmp_path / "arm.smd")
    at, radius = _jacket(body)
    assert at.max() == pytest.approx(19.0, abs=0.1)
    assert radius.min() > 2.85 and radius.max() < 3.2
    thick = np.linalg.norm(body.position[:, 1:], axis=1)
    assert thick[body.position[:, 0] < 10].max() == pytest.approx(2.0)      # плечо и сама кисть прежние
    assert thick[body.position[:, 0] > 21].max() == pytest.approx(1.2)


def test_cuff_under_the_jacket_comes_out_of_it_as_on_the_player(tmp_path):
    body, skin = _suited(tmp_path / "arm.smd")
    piece = skin.seat(_garment(2.85, 15, 20.5))
    assert piece.under.all()
    assert np.linalg.norm(piece.position[:, 1:], axis=1) == pytest.approx(2.85, abs=0.05)
    tuck.refine(body, piece)
    before = _jacket(body)
    tuck.tuck(body, piece)
    assert np.array_equal(before, _jacket(body))


def test_cuff_over_the_jacket_does_not_squeeze_it(tmp_path):
    body, skin = _suited(tmp_path / "arm.smd")
    piece = skin.seat(_garment(3.1, 16, 19.5))
    assert not piece.under.any()
    tuck.refine(body, piece)
    keep = np.repeat(tuck.tuck(body, piece), 3)[np.repeat(
        np.isin(body.part, [p for p, how in body.alike.items() if not how.inner]), 3)]
    at, radius = _jacket(body)
    assert radius[keep & (at > 16.1)].max() < 3.1
    assert radius[at < 15.9].min() > 2.85


def test_arms_without_a_sleeve_are_not_widened(tmp_path):
    """Своя модель рук с материалом шпиона бывает и без пиджака"""
    body = _arm(tmp_path / "arm.smd", (1.2, 17.0, 30.0, "spy_hands_red", _owner), (1.5, 0.0, 9.0, "spy_hands_red", _owner))
    before = body.position.copy()
    fit.Skin(_garment(3.0, 0, 19), [body])
    assert np.array_equal(before, body.position)


def test_ring_sunk_in_a_rough_finger_stays_on(tmp_path):
    """Обручальное кольцо на персонаже наполовину в пальце"""
    _body, skin = _gloved(tmp_path / "arm.smd")
    piece = skin.seat(_garment(2.4, 25, 26))
    assert piece is not None and piece.over == []


def test_rocket_in_the_arm_mesh_is_not_an_arm(tmp_path):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "hands", _owner), (2.1, 8.0, 16.0, "w_rocket01", _owner))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 5, 18))
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    assert keep[body.prop()].all() and not keep[~body.prop()].all()


def test_garment_off_the_arms_is_not_worn(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    hat = _garment(2.3, 5, 18, names=[("bip_head", -1)])
    assert fit.Skin(_garment(2.0, 0, 30), [body]).seat(hat) is None


def test_every_vertex_keeps_whole_weights(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 5, 18))
    tuck.refine(body, piece)
    tuck.tuck(body, piece)
    for own in (*piece.links, *body.links):
        assert 1 <= len(own) <= 3 and sum(w for _b, w in own) == pytest.approx(1.0)


# Материалы

_VMT = ('"VertexLitGeneric"\n{\n\t"$basetexture" "models/coat"\n\t"$colortint_base" "{ 1 2 3 }"\n'
        '\t"Proxies"\n\t{\n\t\t"ItemTintColor"\n\t\t{\n\t\t\t"resultVar" "$colortint_tmp"\n\t\t}\n'
        '\t\t"invis"\n\t\t{\n\t\t}\n\t}\n}\n')


def test_paint_replaces_the_default_color_and_the_proxy():
    got = item_paint.painted(_VMT, "#ff8000")
    assert '"{ 255 128 0 }"' in got and "ItemTintColor" not in got and "invis" in got
    assert item_paint.painted(_VMT, "") == _VMT
    assert item_paint.painted('"UnlitGeneric"\n{\n}\n', "#ff8000") == '"UnlitGeneric"\n{\n}\n'


def test_team_rows_get_their_own_materials():
    class Resolver:
        def __init__(self, *_a):
            pass

        def describe(self, name, _cds):
            return SimpleNamespace(vmt_path=f"materials/{name}.vmt")

    vmts = {"materials/coat.vmt": _VMT, "materials/coat_blue.vmt": _VMT.replace("models/coat", "models/coat_blue")}
    reader = SimpleNamespace(read=lambda p: vmts.get(p, "").encode())
    wears = [model.Wear("models/a/hat.mdl"), model.Wear("models/a/coat.mdl", paint=("#ff0000", "#0000ff"))]
    with patch.object(materials, "read", return_value=_garment(2, 0, 9)), \
            patch("src.services.material_resolver.MaterialResolver", Resolver):
        got = materials.weave({1: build.Worn(["coat"])}, wears, reader)
    coat = materials.names("models/a/coat.mdl", ["coat"])["coat"]
    assert got.rows == [[coat], [f"{coat}_blue"]]
    assert '"{ 255 0 0 }"' in got.vmts[coat]
    assert "coat_blue" in got.vmts[f"{coat}_blue"] and '"{ 0 0 255 }"' in got.vmts[f"{coat}_blue"]


def test_own_blue_picture_splits_a_neutral_material():
    from src.services import baked_cards as cards

    reader = SimpleNamespace(read=lambda _p: _VMT.encode())
    resolver = lambda *_a: SimpleNamespace(describe=lambda name, _cds: SimpleNamespace(vmt_path=name))  # noqa: E731
    coat = materials.names("models/a/coat.mdl", ["coat"])["coat"]
    one = replace(_garment(2, 0, 9), skins=(("coat",),))
    with patch.object(materials, "read", return_value=one), \
            patch("src.services.material_resolver.MaterialResolver", resolver):
        rows = [materials.weave({0: build.Worn(["coat"])}, [model.Wear("models/a/coat.mdl")], reader, cards.split(own)).rows
                for own in ({coat: {"red": "a.png", "blu": "a.png"}}, {coat: {"red": "a.png", "blu": "b.png"}})]
    assert rows == [[[coat], [coat]], [[coat], [f"{coat}_blue"]]]


def test_card_edits_reach_the_mod(tmp_path):
    """Своя картинка без краски игры, правка VMT у обеих команд, свои настройки"""
    from src.domain.preview.vmt_edits import VmtEdits
    from src.services import baked_cards as cards
    from src.services.build_request import BuildRequest
    from src.services.edited_vmt_service import EditedVMTService

    coat = materials.names("models/a/coat.mdl", ["coat"])["coat"]
    Image.new("RGB", (16, 16), (200, 10, 10)).save(tmp_path / "own.png")
    folder = "models/tf2sg_arms/medic"
    out = tmp_path / "materials" / folder
    out.mkdir(parents=True)
    painted = _VMT.replace('"$colortint_base"', '"$blendtintbybasealpha" "1"\n\t"$colortint_base"')
    edits = VmtEdits({coat: painted.replace("{", '{\n\t"$phongboost" "7"', 1)}, {coat: painted})
    request = BuildRequest(mode="medic_hands", size=(16, 16), format_type="DXT1", flags=[], vtf_options={},
                           side_cards={coat: {"red": str(tmp_path / "own.png")}})
    with EditedVMTService.use(edits):
        pairs = [(coat, f"{coat}_blue")]
        cards.write(out, pairs, {name: painted for name in pairs[0]}, request.side_cards)
        cards.finish(request, pairs, cards.Place(out, folder, tmp_path, "", ""))
    red, blue = ((out / f"{name}.vmt").read_text(encoding="utf-8") for name in (coat, f"{coat}_blue"))
    assert '"$phongboost" "7"' in red and '"$phongboost" "7"' in blue
    assert f'"{folder}/{coat}"' in red and (out / f"{coat}.vtf").is_file() and "colortint_base" not in red
    assert '"models/coat"' in blue and "colortint_base" in blue and not (out / f"{coat}_blue.vtf").exists()


def test_blue_row_only_where_the_item_has_teams():
    assert blue_row([("coat_red",), ("coat_blue",)], 0) == 1
    assert blue_row([("coat",)], 0) == 0
    assert blue_row([("a",), ("b",), ("c",)], 2) == 2


# Каталог

def _hat(**kw):
    base = dict(mdl_path="models/coat_%s.mdl", classes=["Medic", "Spy"], styles=[], skin_styles=[], skin=0,
                per_class_models={"medic": "models/coat_medic.mdl"}, is_medal=False, zombie=False)
    return SimpleNamespace(**{**base, **kw})


def test_looks_combine_model_styles_and_skin_rows():
    assert catalog._looks(_hat(), "medic") == [("", "models/coat_medic.mdl", 0)]
    assert catalog._looks(_hat(), "scout") == []
    # Модели класса нет, а путь - шаблон: показать нечего
    assert catalog._looks(_hat(), "spy") == []
    styled = _hat(mdl_path="models/a.mdl", per_class_models={}, skin_styles=[("Day", 0), ("Night", 2)])
    assert catalog._looks(styled, "spy") == [("Day", "models/a.mdl", 0), ("Night", "models/a.mdl", 2)]


def test_catalog_survives_a_broken_cache_and_follows_the_game(tmp_path):
    misc = tmp_path / "misc.vpk"
    misc.write_bytes(b"1")
    cache = tmp_path / "cache" / "arm_wear" / "medic.json"
    cache.parent.mkdir(parents=True)
    cache.write_text("[1, 2", encoding="utf-8")
    scans = []
    with patch("src.shared.paths.data_dir", return_value=tmp_path), patch.object(catalog, "_memory", {}), \
            patch.object(catalog, "_scan", side_effect=lambda *_a: scans.append(1) or [["k", [[0, True]]]]):
        for _ in range(2):
            catalog._covering("medic", str(tmp_path), str(misc))
        catalog._memory.clear()
        assert catalog._covering("medic", str(tmp_path), str(misc)) == [["k", [[0, True]]]]
        assert len(scans) == 1 and json.loads(cache.read_text(encoding="utf-8"))["items"]
        misc.write_bytes(b"12")
        catalog._covering("medic", str(tmp_path), str(misc))
    assert len(scans) == 2


def test_hat_page_offers_only_classes_it_covers():
    with patch("src.data.hats_parser.parse_hats", return_value=[_hat(mdl_path="k", per_class_models={
            "medic": "models/m.mdl", "spy": "models/s.mdl"})]), \
            patch("src.services.game_vpk_reader.GameVpkReader"), \
            patch.object(catalog, "covers", side_effect=lambda _r, m: True if m == "models/s.mdl" else None):
        assert catalog.classes("k", "root", "misc") == ["spy"]
        assert catalog.classes("unknown", "root", "misc") == []


# Кожа в косметике

_WORN_SKIN, _HAND_SKIN = (214, 134, 103), (190, 112, 92)


def _picture(color, mark=None):
    """Картинка одного цвета с тёмным квадратом посередине"""
    out = Image.new("RGBA", (128, 128), (*color, 255))
    if mark:
        out.paste((*mark, 255), (48, 48, 80, 80))
    return out


def _wrapped(cloth, length=30.0):
    """Развёртка вокруг трубы, без шва внутри треугольника"""
    at = cloth.position.reshape(-1, 3, 3)
    turn = np.arctan2(at[..., 2], at[..., 1]) / (2 * np.pi) % 1.0
    turn += (turn.max(1, keepdims=True) - turn > 0.5)
    return replace(cloth, uv=np.stack([turn * 0.96 + 0.02, at[..., 0] / length * 0.96 + 0.02], 2).reshape(-1, 2))


def _parted(tmp_path, mark, *tubes, start=2.0, end=24.0):
    """(вещь без снятой кожи, материалы кожи, руки) у копии руки с рисунком"""
    _arm(tmp_path / "arm.smd", *tubes)
    bodies = [arms.read(str(tmp_path / "arm.smd"))]
    cloth = _wrapped(_garment(2.2, start, end))
    piece = fit.Piece(cloth.position, cloth.normal, cloth.uv, [[(_owner(x), 1.0)] for x in cloth.position[:, 0]],
                      cloth.material, lambda *_a: None, {}, np.zeros(len(cloth.material), bool))
    pictures = {"coat": _picture(_WORN_SKIN, mark), "hands": _picture(_HAND_SKIN), "sleeve": _picture((40, 40, 160))}
    left, skins = part.part(cloth, piece, bodies, "skin", lambda m: np.asarray(pictures[m], np.float32),
                            lambda m: np.asarray(pictures[m], np.float32))
    return left, skins, bodies[0], pictures


def test_tattoo_is_printed_on_the_native_skin(tmp_path):
    left, skins, body, pictures = _parted(tmp_path, (40, 40, 60))
    assert not len(left.material) and [s.hand for s in skins] == ["hands"] and skins[0].printed
    assert {"hands", skins[0].name} == set(body.material)
    out = np.asarray(skins[0].picture("coat", np.asarray(pictures["coat"], np.float32), pictures["hands"]), float)
    # Чистая кожа - родная, а рисунок темнее её
    assert np.abs(out[20, 20, :3] - _HAND_SKIN).max() < 4
    assert out[64, 64, :3].mean() < 0.5 * np.mean(_HAND_SKIN)


def test_plain_copy_of_the_arm_leaves_the_native_one(tmp_path):
    left, skins, body, _pictures = _parted(tmp_path, None)
    assert not len(left.material) and skins == [] and set(body.material) == {"hands"}


def test_skin_over_a_sleeve_grows_into_the_hand(tmp_path):
    """Кисть голая с 20, а до неё родной рукав: там копия и нужна"""
    left, skins, body, pictures = _parted(
        tmp_path, None, (2.4, 0.0, 20.0, "sleeve", _owner), (1.6, 20.0, 30.0, "hands", _owner), end=21.0)
    assert len(left.material) and [s.printed for s in skins] == [False] and "skin0" not in body.material
    edge = left.position[left.position[:, 0] > 20.9]
    assert np.abs(np.linalg.norm(edge[:, 1:], axis=1) - 1.6).max() < 0.15
    out = np.asarray(skins[0].picture("coat", np.asarray(pictures["coat"], np.float32), pictures["hands"]), float)
    assert np.abs(out[64, 64, :3] - _HAND_SKIN).max() < 8


def test_own_hand_picture_repaints_the_skin(hands):
    session, painted = hands
    textures = session.preview.textures
    textures.material_names = ["medic_red"]
    session.arms.add({"model": "models/x/dec22_motley_sleeves.mdl"}, "ru")
    session.arms.refresh()
    assert painted == []
    session.arms._pictures = lambda: ({"medic_red": "own.png"}, {})
    session.arms.refresh()
    assert painted == [1]
    session.arms.add({"model": "models/x/coat.mdl"}, "ru")
    session.arms.remove(0, "ru")
    session.arms.refresh()
    assert painted == [1]


# Список в работе

@pytest.fixture
def hands():
    from src.app.session import AppSession

    session = AppSession()
    session._mode = "medic_hands"
    session._reload_item = lambda lang="ru": {"reloaded": True}
    session._autosave = lambda *a, **k: None
    session.arms.repaint = lambda: painted.append(1)
    painted = []
    return session, painted


def test_only_another_model_rebuilds_the_view(hands):
    session, painted = hands
    got = session.arms.add({"model": "models/a/coat.mdl", "name": "Coat"}, "ru")
    assert got["view"] and [w["name"] for w in got["items"]] == ["Coat"] and got["tf2_class"] == "medic"
    assert "view" not in session.arms.update(0, {"paint": ["#ff0000", "#0000ff"]}, "ru") and painted == [1]
    assert session.arms.update(0, {"visible": False}, "ru")["view"]
    assert session.arms.remove(0, "ru")["items"] == []


def test_bad_requests_change_nothing(hands):
    session, _painted = hands
    assert session.arms.add({"model": "../x.mdl"}, "ru")["error"]
    assert session.arms.remove(5, "ru")["error"]
    assert session.preview.arm_wear == []
    session._mode = "c_scattergun"
    assert session.arms.add({"model": "models/a/coat.mdl"}, "ru")["error"]


def test_cards_live_and_go_with_their_item(hands):
    session, _painted = hands
    coat, hat = (materials.names(m, ["coat"])["coat"] for m in ("models/a/coat.mdl", "models/a/hat.mdl"))
    for m in ("models/a/coat.mdl", "models/a/hat.mdl"):
        assert "error" not in session.arms.add({"model": m, "name": m}, "ru")
    assert session.arms.add({"model": "models/a/coat.mdl"}, "ru")["error"]
    session.arms.show(SimpleNamespace(cards={coat: "Coat", hat: "Hat"}, red={coat: "r", hat: "r"},
                                      blue={coat: "r", hat: "r"}, vmts={coat: "text"}))
    p = session.preview
    p.textures.material_names = ["medic_red"]
    assert p.card_materials() == ["medic_red", coat, hat] and session.arms.vmt_text(coat) == "text"
    for card in (coat, hat):
        p.textures.set_texture(card, __file__)
        p.part_colors[f"{card}@blu"] = {0: "#ffffff"}
        p.vmt.texts[card] = "edited"
    assert session.arms.pictures()[coat] == {"red": __file__, "blu": __file__}
    assert p.scene_textures()[coat] == __file__
    session.arms.update(0, {"visible": False}, "ru")
    assert p.textures.own_at(coat, 0, "red")
    session.arms.remove(0, "ru")
    assert not p.textures.own_at(coat, 0, "red") and p.textures.own_at(hat, 0, "red")
    assert list(p.part_colors) == [f"{hat}@blu"] and list(p.vmt.texts) == [hat]


def test_weapon_choice_stays_with_its_class(hands):
    session, _painted = hands
    session.viewmodel = SimpleNamespace(load=lambda *a, **k: None, shows=lambda *a: False)
    session.arms._weapons = lambda _root: {"primary": "a", "secondary": "b", "melee": "c"}
    paths = {"root": "", "misc_vpk": "", "textures_vpk": ""}

    def opened(mode, slot=""):
        session._mode = mode
        return session.arms.load_first_person("IDLE", "ru", True, paths, slot)["slot"]

    assert [opened("scout_hands"), opened("soldier_hands"), opened("heavy_hands")] == ["primary", "secondary", "secondary"]
    assert opened("scout_hands", "melee") == "melee"
    assert [opened("medic_hands"), opened("scout_hands")] == ["primary", "melee"]


def test_late_paint_does_not_reach_another_item(hands):
    session, _painted = hands
    seen = []
    session.controller.replace_scene_extra = lambda *a: seen.append(a)
    cloth = SimpleNamespace(red={"coat": "r"}, blue={})

    def dressed(*_a):
        session._mode = "c_scattergun"
        return cloth

    with patch("src.services.model_decompile_service.ensure_decompiled", return_value=SimpleNamespace(directory="")), \
            patch("src.services.game_vpk_reader.GameVpkReader"), \
            patch("src.services.arm_wear.preview.dressed", side_effect=dressed):
        session.arms._recolor(0, "medic", {"misc_vpk": "", "textures_vpk": ""})
    assert seen == []


def test_strokes_follow_a_cloth_between_shared_and_team():
    """Командная краска делает общую вещь командной: у синих свои мазки, а не
    старая красная склейка. Без краски снова одна"""
    from src.domain.preview.session import PreviewSession
    from src.domain.preview import side_cards

    def restock(p, red, blu):
        side_cards.restock(p, side_cards.is_wear, red, red, blu)

    p, card = PreviewSession(), "tf2sg_arm_1_0_coat"
    restock(p, {card: "game"}, {card: "game"})
    p.part_colors[card], p.part_bases[card] = {0: "#ffffff"}, ""
    p.textures.set_texture(card, "mix")
    restock(p, {card: "red"}, {card: "blue"})
    assert p.part_colors[f"{card}@blu"] == {0: "#ffffff"} and f"{card}@blu" in p.part_bases
    restock(p, {}, {})
    restock(p, {card: "game"}, {card: "game"})
    assert list(p.part_colors) == [card] and list(p.part_bases) == [card]
    # Мазки были только у синих: они и остаются
    q = PreviewSession()
    restock(q, {card: "red"}, {card: "blue"})
    q.part_colors[f"{card}@blu"], q.part_bases[f"{card}@blu"] = {1: "#000000"}, ""
    q.textures.textures.setdefault("blu", {})[card] = "mix"
    restock(q, {card: "game"}, {card: "game"})
    assert q.part_colors == {card: {1: "#000000"}} and q.textures.textures["red"][card] == "mix"
    # Разные свои картинки без мазков обе целы
    q.part_colors.clear(), q.part_bases.clear()
    q.textures.textures["red"][card] = "own"
    restock(q, {card: "game"}, {card: "game"})
    assert q.textures.textures["blu"][card] == "mix"


def test_new_paint_reaches_the_cards(hands):
    """Перекраска ставит карточки под замком: повторный захват повесил бы приложение"""
    import threading

    session, _painted = hands
    session.controller.replace_scene_extra = lambda *_a: None
    cloth = SimpleNamespace(red={"tf2sg_arm_1_0_coat": "r"}, blue={}, cards={"tf2sg_arm_1_0_coat": "Coat"}, vmts={})
    with patch("src.services.model_decompile_service.ensure_decompiled", return_value=SimpleNamespace(directory="")), \
            patch("src.services.game_vpk_reader.GameVpkReader"), \
            patch("src.services.arm_wear.preview.dressed", return_value=cloth):
        work = threading.Thread(target=session.arms._recolor, daemon=True,
                                args=(0, "medic", {"misc_vpk": "", "textures_vpk": ""}))
        work.start()
        work.join(20)
    assert not work.is_alive()
    assert session.preview.textures.decor_stock["red"] == {"tf2sg_arm_1_0_coat": "r"} and session.arms.cards


def test_neutral_hands_get_team_buttons_from_the_cloth():
    from src.domain.preview.session import PreviewSession

    s = PreviewSession()
    s.scene_extra_textures, s.scene_extra_blu = {"coat": "r.png"}, {"coat": "r.png"}
    assert not s.has_team_extra()
    s.scene_extra_blu = {"coat": "b.png"}
    assert s.has_team_extra()


def test_clothes_only_on_the_hands_of_a_class():
    from src.app.arm_wear_editor import arms_class

    assert arms_class("soldier_hands") == "soldier"
    assert [arms_class(m) for m in ("engineer_mech_hands", "c_shovel", "hat", "")] == [""] * 4


# Сборка

def test_dressed_arm_carries_the_cloth_material(tmp_path):
    _arm(tmp_path / "arm.smd")
    with patch.object(build, "_bodies", return_value=[str(tmp_path / "arm.smd")]), \
            patch.object(build, "_player", return_value=_garment(2.0, 0, 30)), \
            patch.object(garment, "read", side_effect=[garment.GarmentError("нет"), _garment(2.3, 5, 18)]):
        used = build.dress("arm.qc", "c_medic_arms", "medic", ["models/lost.mdl", "models/coat.mdl"], _NO_GAME)
    assert used.used == {1: build.Worn(["coat"], [])}
    coat = materials.names("models/coat.mdl", ["coat"])["coat"]
    got = arms.read(str(tmp_path / "arm.smd"))
    assert set(got.material) == {"hands", coat}
    cloth = got.position.reshape(-1, 3, 3)[[m == coat for m in got.material]]
    count = len(_garment(2.3, 5, 18).material)
    assert np.isclose(cloth[:count], _garment(2.3, 5, 18).position.reshape(-1, 3, 3), atol=0.05).all()
    # Изнанка только у кисти, сустав на 20
    way = np.cross(cloth[:, 1] - cloth[:, 0], cloth[:, 2] - cloth[:, 0])
    out = (way * (cloth.mean(1) * [0, 1, 1])).sum(1) > 0
    assert out[:count].all() and len(out) > count and not out[count:].any()
    assert cloth[count:].mean(1)[:, 0].min() > 14


def test_parts_keep_their_numbers_under_the_cloth(tmp_path):
    """Номера частей - по голым рукам: одежда убирает и дробит треугольники, а
    отданное части остаётся за ней"""
    from src.services.arm_wear import numbers

    bare = _arm(tmp_path / "arm.smd")
    text = (tmp_path / "arm.smd").read_text(encoding="utf-8").split("\n")
    first = text.index("triangles") + 1
    for tri in range(900, 920):
        text[first + 4 * tri] = "hands_part1"
    (tmp_path / "arm.smd").write_text("\n".join(text), encoding="utf-8")
    with patch.object(build, "_bodies", return_value=[str(tmp_path / "arm.smd")]), \
            patch.object(build, "_player", return_value=_garment(2.0, 0, 30)), \
            patch.object(garment, "read", return_value=_garment(2.3, 5, 18)):
        _used, native, seen = build.dress("arm.qc", "c_medic_arms", "medic", ["models/coat.mdl"], _NO_GAME,
                                          {"hands_part1": "hands"})
    got = arms.read(str(tmp_path / "arm.smd"))
    found = numbers.table(native, ["ARM.smd"])
    assert set(got.material) == {"hands", "hands_part1", *materials.names("models/coat.mdl", ["coat"]).values()}
    assert 0 < len(set(found["hands"])) < len(bare.material) - 20
    assert seen == set(got.material) - {"hands_part1"}
    # Номер внутри материала: у части счёт свой
    whole = [t for t in range(len(bare.material)) if not 900 <= t < 920]
    middle = got.position.reshape(-1, 3, 3).mean(1)[[m == "hands" for m in got.material]]
    source = bare.position.reshape(-1, 3, 3).mean(1)[np.array(whole)[found["hands"]]]
    assert np.linalg.norm(middle - source, axis=1).max() < 1.5


def test_a_drawing_under_another_item_has_no_card():
    from src.services.arm_wear import preview

    skin = SimpleNamespace(name="tf2sg_arm_1_skin0")
    wears = [model.Wear("models/coat.mdl", name="Coat")]
    coat = materials.names("models/coat.mdl", ["coat"])["coat"]
    used = {0: build.Worn(["coat"], [skin])}
    assert preview._labels(used, wears, {coat}) == {coat: "Coat"}
    assert preview._labels(used, wears, {coat, skin.name}) == {skin.name: "Coat 1", coat: "Coat 2"}


def test_clothes_go_through_the_full_build():
    """Сборка одних гирлянд модель рук не трогает: одежда молча выпала бы"""
    from src.services.build_request import BuildRequest
    from src.services.vpk_service import VPKService

    lights = {"decor_builds": [{"key": "x"}]}
    with patch("src.services.decor_bake.bake_entry", return_value=None):
        assert VPKService._is_decor_only(BuildRequest(mode="medic_hands", **lights))
        assert not VPKService._is_decor_only(BuildRequest(
            mode="medic_hands", arm_wear=[{"model": "models/a/coat.mdl"}], **lights))
