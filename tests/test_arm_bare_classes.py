"""Голые руки классов: чем продолжена своя кисть, что остаётся под перчаткой и у механической руки"""

from dataclasses import replace

import numpy as np
import pytest

from src.services.arm_bare import arm, hand, strip
from src.services.arm_bare.mesh import Mesh, loops, take
from src.services.arm_wear.arms import Joint
from src.services.arm_wear.model import GLOVE, SLEEVE
from src.services.arm_wear.surface import nearest
from src.services.arm_wear.twist import BEND, BENDS, ROLL, ROLLS
from tests.test_arm_wear import _FOREARM, _HAND, _arm, _tube

_FINGER, _ROLLS = 9, 20


def _owner(x):
    return 0 if x < 10 else _FOREARM if x < 20 else _HAND if x < 26 else _FINGER


def _body(path, *tubes):
    """Рука вдоль X: плечо 0, локоть 10, запястье 20, пальцы от 26. Плечо чуть в
    стороне, иначе у руки нет сгиба"""
    body = _arm(path, *((radius, start, end, name, _owner) for radius, start, end, name in tubes))
    joints = {**body.joints, _FINGER: _joint("bip_index_0_l", _HAND, 26.0), 0: _joint("bip_upperarm_l", -1, 0.0, 2.0)}
    return replace(body, joints=joints)


def _joint(name, parent, x, z=0.0):
    world = np.eye(4)
    world[:3, 3] = x, 0, z
    return Joint(name, parent, world)


_TWISTS = {_ROLLS + i: _joint(name, _FOREARM, 10.0) for i, name in enumerate(
    [f"{ROLL}l{i}" for i in range(1, ROLLS + 1)] + [f"{BEND}l{i}" for i in range(1, BENDS + 1)])}


def _axis(body):
    return arm.line(hand.rest(body.joints, "l"))


def _donor(monkeypatch, tmp_path):
    body = _body(tmp_path / "donor.smd", (2.0, 17.8, 30.0, strip.DONOR))
    found = take(body, np.ones(len(body.material), bool))
    monkeypatch.setattr(strip, "_donor", lambda _reader, _cut: (found, hand.rest(body.joints, "l")))


def test_native_hand_goes_on_with_its_own_material(tmp_path):
    body = _body(tmp_path / "arm.smd", (2.0, 17.0, 30.0, "soldier_hands"), (2.6, 0.0, 19.0, "soldier_red"))
    fingers = body.position[body.position[:, 0] > 23.1]
    out, = strip.undress([body], [SLEEVE], "soldier", "skin", None, _TWISTS).bodies
    place = _axis(out).place(out.position)
    assert set(out.material) == {"soldier_hands"} and place.max() > strip._ENDS["soldier"][0]
    assert (out.position[out.position[:, 0] > 23.1] == fingers).all()
    # Плечо в анимациях стоит как попало, рука за ним идти не должна
    assert not any(b == 0 for own in out.links for b, _w in own)
    # Рука срослась с кистью: открыты только пальцы, конец сходится в точку
    whole = take(out, np.ones(len(out.material), bool))
    assert [np.ptp(whole.position[rim], axis=0).max() > 0.1 for rim in loops(whole.tri)].count(True) == 1


def test_arm_that_does_not_bend_is_straight_past_the_elbow(tmp_path):
    body = _body(tmp_path / "arm.smd", (2.0, 17.0, 30.0, "soldier_hands"), (2.6, 0.0, 19.0, "soldier_red"))
    out, = strip.undress([body], [SLEEVE], "soldier", "skin", None, _TWISTS).bodies
    was, rows, place = out.position.copy(), [np.ones(len(out.material), bool)], _axis(out).place(out.position)
    strip.straighten([out], rows, [GLOVE], "soldier")
    strip.straighten([out], rows, [SLEEVE], "spy")
    assert (out.position == was).all()
    strip.straighten([out], rows, [SLEEVE], "soldier")
    upper = place > 1.4
    # Плечо стоит в стороне от прямой через кисть и локоть, рука уходила за ним
    assert upper.any() and was[upper][:, 2].mean() > 0.5
    assert abs(out.position[upper][:, 2].mean()) < 0.2
    assert (out.position[place < 0.5] == was[place < 0.5]).all()


def test_glove_stays_whole_and_the_arm_starts_under_it(tmp_path, monkeypatch):
    _donor(monkeypatch, tmp_path)
    body = _body(tmp_path / "arm.smd", (2.4, 18.0, 30.0, "engineer_handR_red"), (3.0, 0.0, 19.0, "engineer_red"))
    out, = strip.undress([body], [SLEEVE], "engineer", "skin", None, _TWISTS).bodies
    named = np.repeat(np.array(out.material), 3)
    skin, glove = out.position[named == strip.DONOR], out.position[named == "engineer_handR_red"]
    assert set(named) == {strip.DONOR, "engineer_handR_red"}
    assert 18.0 < skin[:, 0].max() < 18.0 + 3 * 10 * strip._UNDER and glove[:, 0].min() == pytest.approx(18.0)


def test_taking_off_only_the_glove_leaves_the_sleeve(tmp_path, monkeypatch):
    _donor(monkeypatch, tmp_path)
    body = _body(tmp_path / "arm.smd", (2.4, 18.0, 30.0, "engineer_handR_red"), (3.0, 0.0, 19.0, "engineer_red"))
    out, = strip.undress([body], [GLOVE], "engineer", "skin", None, _TWISTS).bodies
    assert set(out.material) == {strip.DONOR, "engineer_red"}
    skin = _axis(out).place(out.position[np.repeat(np.array(out.material) == strip.DONOR, 3)])
    assert skin.max() < 0.1 + strip._INSIDE + 0.2


@pytest.mark.parametrize("uneven", (0.0, 0.5))
def test_arm_bare_in_the_game_stays_as_it_was(tmp_path, uneven):
    """Рукав инженера начинается у локтя: под ним рука растёт дальше, а до него она игровая.
    Край у неё неровный, и сдвинутый стык оставил бы щель"""
    body = _body(tmp_path / "arm.smd", (2.0, 12.0, 30.0, strip.DONOR), (2.6, 0.0, 13.0, "engineer_red"))
    rim = np.flatnonzero(np.abs(body.position[:, 0] - 12.0) < 0.01)
    for corner in rim:
        x, y, z = body.position[corner]
        body.move(corner, np.array([x + uneven * y / 2, y * (1 + uneven / 2), z]), body.links[corner])
    before = body.position[np.repeat(np.array(body.material) == strip.DONOR, 3)]
    out, = strip.undress([body], [SLEEVE], "engineer", "skin", None, _TWISTS).bodies
    assert set(out.material) == {strip.DONOR} and (out.position[:len(before)] == before).all()
    place = _axis(out).place(out.position)
    assert place.max() > strip._ENDS["engineer"][0]
    assert nearest(body.position[rim], out.position[len(before):], 1)[1].max() < 1e-3


def test_light_palm_fades_along_the_wrist_and_its_sides_do_not():
    paper = strip._NATIVE["demoman_hands"]
    low, high = paper.palm.sides
    uv = np.array([[(low + high) / 2, 0.03], [low + 1e-4, 0.03], [0.3, 0.45]])
    far = np.linspace(0, 2 * paper.palm.length, 9)[:, None] * np.ones(3)
    at = paper.at(uv[None], far, np.zeros((1, 3)))
    assert (at[0, :2] == uv[:2]).all() and (np.diff(at[:, 0, 1]) <= 0).all()
    assert at[1, 0, 1] > paper.palm.fade[1] + 0.01 and at[4:, 0, 1] == pytest.approx(paper.palm.fade[1])
    assert at[1:, 1, 1] == pytest.approx(paper.palm.fade[1], abs=1e-3) and at[:, 2, 0].max() <= paper.box[2]
    pulled = paper.eased(uv)
    assert pulled[0, 1] > uv[0, 1] and pulled[1:] == pytest.approx(uv[1:], abs=1e-3)


def test_wrist_bends_over_a_span_and_not_on_one_edge(tmp_path):
    body = _body(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "hands"))
    axis, mesh = _axis(body), take(body, np.ones(len(body.material), bool))
    soft, place = strip._softened(mesh, axis, "l", (-0.2, 0.4)), axis.place(mesh.position)
    palm = soft.weight[:, soft.bones.index("bip_hand_l")]
    assert np.allclose(soft.weight.sum(1), mesh.weight.sum(1))
    assert np.allclose(palm[place > 0.4], 0) and np.allclose(soft.weight[place <= -0.2], mesh.weight[place <= -0.2])
    order = np.argsort(place[place > -0.2])
    assert (np.diff(palm[place > -0.2][order]) < 1e-9).all()


def test_robot_hand_keeps_its_parts_and_loses_the_painted_skin(tmp_path, monkeypatch):
    _donor(monkeypatch, tmp_path)
    arms = _body(tmp_path / "arms.smd", (3.0, 0.0, 14.0, "engineer_red"))
    robot = _body(tmp_path / "robot.smd", (2.4, 18.0, 30.0, "engineer_mech_hand"), (1.0, 19.0, 22.0, "engineer_mech_hand_blue"),
                  (1.9, 12.0, 19.0, "engineer_mech_hand"))
    metal = int((robot.part != robot.part[-1]).sum())
    out = strip.undress([arms, robot], [SLEEVE, GLOVE], "engineer", "skin", None, _TWISTS).bodies
    out, keep = strip.apart(out, [np.ones(len(b.material), bool) for b in out], "engineer", "skin")
    assert set(out[0].material) == {strip.DONOR} and keep[1].sum() == metal
    assert _axis(arms).place(out[0].position).min() > strip._STUMP - 0.1


@pytest.mark.parametrize("tf2_class, start, goes", (("soldier", 8.0, True), ("soldier", 14.0, False), ("spy", 8.0, False)))
def test_end_cut_off_by_a_sleeve_does_not_stick_out(tmp_path, tf2_class, start, goes):
    """Рукав до `start` закрыл локоть, и плечо от кисти отрезано. Из-под браслета рука видна с обеих сторон"""
    body = _body(tmp_path / "arm.smd", (2.0, 0.0, 26.0, "skin"))
    x = body.position.reshape(-1, 3, 3)[..., 0].mean(1)
    keep = (x < start) | (x > 18.0)
    out = strip.stumps(body, keep, tf2_class, "skin")
    assert (out == (keep & (x < start) & goes)).all()


def test_arm_follows_an_uneven_edge_of_the_glove(tmp_path):
    """Вырез на запястье: ровно срезанная рука не доставала бы в нём до перчатки"""
    body = _body(tmp_path / "arm.smd", (2.0, 0.0, 22.0, "skin"))
    axis = _axis(body)
    position, normal = _tube(2.2, 18.0, 30.0)
    notch = (position[:, 0] == 18.0) & (position[:, 1] > 0)
    position[notch, 0] = 19.5
    position[position[:, 0] == 30.0] = 30.0, 0, 0       # открыт только край у запястья
    glove = _welded(position, normal)
    out = strip._outside(body, glove, axis)
    near = axis.place(out.position)
    for side, edge in ((out.position[:, 1] > 1.0, 19.5), (out.position[:, 1] < -1.0, 18.0)):
        assert near[side].min() == pytest.approx((20 - edge) / 10 - strip._UNDER, abs=0.02)


def _welded(position, normal) -> Mesh:
    spot, first, back = np.unique(position.round(4), axis=0, return_index=True, return_inverse=True)
    tri = back.reshape(-1, 3)
    tri = tri[[len(set(t)) == 3 for t in tri.tolist()]]
    return Mesh(spot, normal[first], tri, np.zeros((len(tri), 3, 2)), (), np.zeros((len(spot), 0)))


def test_inside_of_the_cuff_is_lined_once(tmp_path):
    """Изнанка есть только у раструба. Где подкладка своя, второй не будет"""
    plain = _body(tmp_path / "arm.smd", (2.2, 18.0, 30.0, "glove"))
    every = np.ones(len(plain.material), bool)
    lining = strip._lining(plain, every, _axis(plain))
    assert lining.position[:, 0].max() < 24.0
    out = lining.position - lining.position * [1, 0, 0]
    assert (np.einsum("ij,ij->i", out, lining.normal) < 0).all()
    corner = lining.position.reshape(-1, 3, 3)
    face = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    own = plain.position.reshape(-1, 3, 3)
    turned = np.cross(own[:, 1] - own[:, 0], own[:, 2] - own[:, 0])
    assert np.sign((face * lining.normal[::3]).sum(1)).tolist() == [np.sign((turned * plain.normal[::3]).sum(1))[0]] * len(face)
    both = strip._joined(plain, lining)
    assert len(strip._lining(both, np.ones(len(both.material), bool), _axis(plain)).material) == len(lining.material)
