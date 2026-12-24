"""Голые руки и рука с часами: рукав, запястье под ремешком, что предлагает панель"""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from src.services.arm_bare import arm, strip
from src.services.arm_bare.mesh import Mesh
from src.services.arm_wear import fit, pose, strap, tuck, twist
from src.services.arm_wear.arms import Joint
from src.services.arm_wear.limb import Limb
from src.services.arm_wear.model import GLOVE, SLEEVE
from src.services.arm_wear.watch import Sleeve, _THICKER
from tests.test_arm_wear import _FOREARM, _HAND, _arm, _garment, _joined, _owner, hands  # noqa: F401

_SLIDES = 9
_CUFF = 18.0                                    # где кончается родной рукав, запястье на 20
_SHORT = _CUFF - _THICKER


def _with_watch(path, *tubes):
    """Рука 2.0 в рукаве 2.6 на своей кости, остальное в `tubes`"""
    body = _arm(path, (2.0, 0.0, 30.0, "hands", _owner), (2.6, 0.0, _CUFF, "coat", _owner), *tubes)
    joints = {**body.joints, _SLIDES: Joint("Sleeve_Control", _FOREARM, body.joints[_FOREARM].world)}
    coat = np.repeat([m == "coat" for m in body.material], 3)
    links = [[(_SLIDES, 1.0)] if c else own for own, c in zip(body.links, coat)]
    return replace(body, joints=joints, links=links), coat


def _sleeve(body):
    limb = Limb(body.position, {j.name.lower(): j for j in body.joints.values()}, "l")
    return Sleeve([body], body.joints, limb, "l")


def test_cuff_ends_at_the_watch(tmp_path):
    body, coat = _with_watch(tmp_path / "arm.smd")
    own = _sleeve(body)
    for corner in np.flatnonzero(coat):
        body.move(corner, body.position[corner] * [1.2, 1, 1], body.links[corner])
    own.trim([body])
    assert body.position[coat][:, 0].max() == pytest.approx(_SHORT)
    assert body.position[~coat][:, 0].max() == pytest.approx(30.0)


@pytest.mark.parametrize("end, stays", ((22.0, _SHORT), (28.0, 28.0)))
def test_cloth_leaves_the_watch_open_but_a_glove_is_kept(tmp_path, end, stays):
    body, _coat = _with_watch(tmp_path / "arm.smd")
    skin = fit.Skin(_garment(2.0, 0, 30), [body], "l")
    assert skin.seat(_garment(2.9, 8, end)).position[:, 0].max() == pytest.approx(stays, abs=0.3)


def test_hand_near_the_sleeve_does_not_ride_with_it(tmp_path):
    """И рукав не тянется за кистью: её поправка весов до него не доходит"""
    body, coat = _with_watch(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_joined(_garment(2.9, 8, 17), _garment(2.3, 19, 24)))
    piece = replace(piece, links=[[(_SLIDES, 1.0)] if x < _CUFF else [(_HAND, 1.0)] for x in piece.position[:, 0]])
    tuck.refine(body, piece)
    keep = np.repeat(tuck.tuck(body, piece), 3)
    rides = np.array([dict(own).get(_SLIDES, 0.0) for own in body.links])
    coat = np.repeat([m == "coat" for m in body.material], 3)
    assert keep.any() and rides[coat & keep].min() > 0.99 and rides[~coat & keep].max() < 0.01


def _tucked(tmp_path, radius, cloth, name):
    """Середины оставшихся треугольников голой руки `radius`: место вдоль руки и расстояние до оси"""
    piece = fit.Skin(_garment(2.0, 0, 30), [_arm(tmp_path / "stock.smd")]).seat(cloth)
    body = _arm(tmp_path / "bare.smd", (radius, 0.0, 30.0, "skin", _owner))
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece, name)
    centre = body.position.reshape(-1, 3, 3)[keep].mean(1)
    return centre[:, 0], np.linalg.norm(centre[:, 1:], axis=1)


@pytest.mark.parametrize("name, hidden", (("skin", True), ("", False)))
def test_bare_hand_thicker_than_the_glove_goes_under_it(tmp_path, name, hidden):
    x, far = _tucked(tmp_path, 3.3, _garment(2.1, 21, 28), name)
    under = (x > 23) & (x < 26) & (far > 2.1)
    assert under.any() != hidden


@pytest.mark.parametrize("name, stays", (("skin", True), ("", False)))
def test_bare_skin_between_two_straps_stays(tmp_path, name, stays):
    """Такую же полоску родного рукава убирают: это его край торчит из-под вещи"""
    x, _far = _tucked(tmp_path, 2.0, _joined(_garment(2.3, 6, 8), _garment(2.3, 10.5, 12.5)), name)
    assert ((x > 8.5) & (x < 10)).any() == stays


def test_held_thing_is_not_split_under_the_cloth(tmp_path):
    body = replace(_arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "hands", _owner), (2.2, 18.0, 22.0, "watch", _owner)),
                   held=frozenset({"watch"}))
    before = body.prop().sum()
    body.refine(lambda start, end: np.ones(len(start), bool), 1)
    assert body.prop().sum() == before and (~body.prop()).sum() == 4 * before


def _strapped(monkeypatch, body):
    monkeypatch.setattr(strap, "_poses", lambda *_a: [np.tile(np.eye(4), (len(body.joints), 1, 1))])
    body = replace(body, held=frozenset({"watch"}))
    return body, strap.Strap(body, "", None, (), "l").lift([body], [])


def test_watch_rises_over_a_whole_wrist(tmp_path, monkeypatch):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "hands", _owner), (1.7, 19.0, 21.0, "watch", _owner))
    # Ремешок снизу открыт
    below = body.position.reshape(-1, 3, 3)[..., 2].max(1) < -1.0
    body = strip._only(body, ~(below & body.part.astype(bool)))
    before, watch = body.position.copy(), np.repeat([m == "watch" for m in body.material], 3)
    body, shift = _strapped(monkeypatch, body)
    assert (body.position[~watch] == before[~watch]).all()
    assert body.position[watch] - before[watch] == pytest.approx(np.tile(shift, (watch.sum(), 1)))
    assert 0.3 < shift[2] < 0.6 and shift[:2] == pytest.approx(0, abs=0.1)


def test_watch_in_the_palm_stays(tmp_path, monkeypatch):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "hands", _owner), (0.3, 19.0, 21.0, "watch", _owner))
    away = np.repeat([m == "watch" for m in body.material], 3)
    body = replace(body, position=body.position + np.outer(away, [0, 1.5, 0]))
    before = body.position.copy()
    body, shift = _strapped(monkeypatch, body)
    assert (body.position == before).all() and not shift.any()


def test_screen_of_the_watch_follows_it(tmp_path):
    turned = np.eye(4)
    turned[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
    qc = tmp_path / "v_watch.qc"
    qc.write_text('$attachment "controlpanel0_ll" "Bottom_Left" 1 2 3 rotate 0 0 0\n'
                  '$attachment "weapon_bone_L" "bottom_left" 0 0 0 rotate 0 0 0\n', encoding="utf-8")
    strap.screens(str(qc), {0: Joint("bottom_left", -1, turned)}, np.array([0.0, 0.5, 0.25]))
    first, second = qc.read_text(encoding="utf-8").splitlines()
    assert first == '$attachment "controlpanel0_ll" "Bottom_Left" 1.5000 2.0000 3.2500 rotate 0 0 0'
    assert second.endswith('"bottom_left" 0 0 0 rotate 0 0 0')


def test_bent_elbow_keeps_its_thickness():
    """На одном сгибе между двумя костями локоть при 120 градусах сжимался вдвое"""
    bend = np.radians(120)
    bone = SimpleNamespace(name="bip_lowerArm_L", pos=np.zeros(3), rot=np.zeros(3))
    bones = twist._bends(bone, "bip_upperArm_L", "l", [np.outer(np.linspace(0, bend, 9), [0, 0, 1])])
    # Предплечье вдоль X, плечо против него, точки на внешней стороне сгиба
    x = np.linspace(-4.0, 4.0, 81)
    axis = arm.Line(np.array([10.0, 0, 0]), np.zeros(3), np.array([-10.0, 0, 0]))
    position = np.column_stack([x, np.full(81, -2.0), np.zeros(81)])
    plain = Mesh(position, position, np.zeros((0, 3), int), np.zeros((0, 3, 2)),
                 ("bip_hand_l", "bip_lowerarm_l"), np.tile([0.0, 1.0], (81, 1)))
    mesh = strip._rolled(plain, axis, "l", False, True)
    turned = {h.name: 2 * np.arctan2(q[3], q[0]) for h in bones
              for q in h.follow(np.array([[np.cos(bend / 2), 0, 0, np.sin(bend / 2)]]))}
    # Движок берёт среднее по соседним положениям, поэтому на краю кости чуть отстают
    assert sorted(turned.values()) == pytest.approx([bend / 4, bend / 2, 3 * bend / 4], abs=0.2)
    turned["bip_upperarm_l"] = 0.0
    angle = np.array([turned.get(name, bend) for name in mesh.bones])
    c, s = np.cos(angle), np.sin(angle)
    bent = np.column_stack([(mesh.weight * (np.outer(x, c) + 2.0 * s)).sum(1), (mesh.weight * (np.outer(x, s) - 2.0 * c)).sum(1)])
    assert np.linalg.norm(bent, axis=1).min() > 0.9 * 2.0
    assert mesh.weight.sum(1) == pytest.approx(1.0) and (mesh.weight > 0).sum(1).max() <= 3
    # Локоть за кадром не гнётся вовсе
    straight = strip._rolled(plain, axis, "l", False, False)
    above = [i for i, name in enumerate(straight.bones) if name.startswith((twist.BEND, "bip_upperarm"))]
    assert not straight.weight[:, above].any()


@pytest.mark.parametrize("build", (arm.FULL, arm.SLIM))
def test_forearm_swells_from_the_wrist_without_a_waist(build):
    """Без брюшка мышц рука выглядит трубкой, а талия за кистью даёт волну по краю"""
    axis = arm.Line(np.zeros(3), np.array([13.0, 0, 0]), np.array([26.0, 6.0, 0]))
    turn = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    _middle, _along, front = axis.frame(np.array([0.05]))
    rim = np.array([0.65, 0, 0]) + np.outer(1.65 * np.cos(turn), front[0]) + np.outer(1.35 * np.sin(turn), axis.side)
    place = np.repeat(np.linspace(0.1, 0.6, 14)[:, None], 24, 1)
    rings = arm._rings(rim, 0.05, axis, place, build, np.ones((14, 1))).reshape(14, 24, 3)
    for way in (front[0], axis.side):
        wide = np.ptp(rings @ way, axis=1)
        assert (np.diff(wide) > -0.01 * wide[0]).all() and wide[-1] > 1.2 * wide[0]


def test_arm_does_not_thin_out_past_the_elbow():
    """Сужалась она для камеры, а в кадре модели выглядела огрызком"""
    angle = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    elbow, *upper = (arm.section(np.full(24, place), angle, arm.FULL).mean() for place in (1.0, 1.3, 1.7, 2.1, 2.5))
    assert min(upper) > 0.88 * elbow and max(upper) < 1.1 * elbow


def test_skin_picture_is_not_read_at_its_edge():
    uv = np.array([[[0.0, 0], [1, 0], [1, 1]], [[0, 0], [1, 1], [0, 1]]])
    mesh = Mesh(np.zeros((4, 3)), np.zeros((4, 3)), np.array([[0, 1, 2], [0, 2, 3]]), uv, (), np.zeros((4, 0)))
    moved = strip._inset(mesh, np.array([True] * 4)).uv
    assert moved.min() > 0.5 * strip._INSET and moved.max() < 1 - 0.5 * strip._INSET
    assert (strip._inset(mesh, np.array([False] * 4)).uv == uv).all()


@pytest.mark.parametrize("height, seen", ((-6.0, True), (-12.0, False)))
def test_upper_arm_is_needed_only_when_the_elbow_is_in_view(monkeypatch, height, seen):
    bones = [SimpleNamespace(name="bip_lowerArm_L", parent=-1)]
    frames = np.array([[[0.0, -10.0, height, 0, 0, 0]]])
    monkeypatch.setattr(pose, "MdlAnims", lambda _data: SimpleNamespace(bones=bones, anims={"idle": 0}, frames=lambda _n: frames))
    assert pose.elbow_seen("v_watch.mdl", "l", SimpleNamespace(read=lambda _p: b"")) is seen


def test_only_what_a_class_wears_can_be_taken_off(hands):  # noqa: F811
    session, _painted = hands
    assert session.arms.wears()["bare"] == list(strip.OFFERS.get("medic", ()))
    assert strip.offered("spy", [GLOVE, "models/a/coat.mdl"]) == [GLOVE]
    assert strip.offered("spy", [GLOVE, SLEEVE]) == [SLEEVE, GLOVE] and not strip.offered("nobody", [SLEEVE])
