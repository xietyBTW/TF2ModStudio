"""Кости скрутки предплечья: запястье не сжимается, когда кисть повёрнута вокруг руки"""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from src.services.arm_wear import arms, fit, sleeve, tuck, twist
from tests.test_arm_wear import _FOREARM, _HAND, _arm, _garment, _joined, _owner

_TURN = np.radians(150)


def _built(turns, sides="lr"):
    """Все кости из анимаций, где кисть крутится вокруг предплечья"""
    bones = [SimpleNamespace(name="bip_upperarm_l", parent=-1, pos=np.zeros(3), rot=np.zeros(3)),
             SimpleNamespace(name="bip_lowerarm_l", parent=0, pos=np.zeros(3), rot=np.zeros(3)),
             *(SimpleNamespace(name=f"bip_hand_{side}", parent=1, pos=np.array([10.0, 0, 0]), rot=np.zeros(3))
               for side in sides)]
    frames = np.zeros((len(turns), len(bones), 6))
    frames[:, 2:, 3] = np.array(turns)[:, None]
    return twist._build(SimpleNamespace(bones=bones, anims={"idle": 0}, frames=lambda _name: frames,
                                        _int=lambda _at: 0))


def _bones(turns=(0.0, _TURN / 2, _TURN)):
    """Кости вещи на левой руке"""
    return [h for h in _built(turns, "l") if not h.name.startswith((twist.ROLL, twist.BEND))]


def _shared(x):
    """Веса манжеты: от предплечья к кисти плавно"""
    hand = float(np.clip((x - 12) / 8, 0, 1))
    return [(b, w) for b, w in ((_FOREARM, 1 - hand), (_HAND, hand)) if w > 0]


def _worn(body, bones):
    """(манжета на костях скрутки, она же с игровыми весами)"""
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.5, 8, 28))
    piece = replace(piece, links=[_shared(x) for x in piece.position[:, 0]])
    return twist.Twist(bones, body.joints).wear(piece), piece


def _thinnest(piece, bones, joints):
    """Радиус самого узкого места, когда кисть повёрнута до упора"""
    turned = {_HAND: _TURN}
    for number, bone in zip(sorted(set(joints) - {_HAND})[-len(bones):], bones):
        w, x, _y, _z = bone.follow(np.array([[np.cos(_TURN / 2), np.sin(_TURN / 2), 0, 0]]))[0]
        turned[number] = 2 * np.arctan2(x, w)
    y, z = piece.position[:, 1:].T
    out = np.zeros((len(y), 2))
    for corner, links in enumerate(piece.links):
        for b, share in links:
            c, s = np.cos(turned.get(b, 0.0)), np.sin(turned.get(b, 0.0))
            out[corner] += share * np.array([c * y[corner] - s * z[corner], s * y[corner] + c * z[corner]])
    return np.linalg.norm(out, axis=1).min()


def test_twisted_wrist_keeps_its_width(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    bones = _bones()
    worn, plain = _worn(body, bones)
    joints = {**body.joints, **twist.Twist(bones, body.joints).joints}
    assert _thinnest(plain, bones, joints) < 0.35 * 2.5
    assert _thinnest(worn, bones, joints) > 0.85 * 2.5
    assert all(len(own) <= 3 and sum(w for _b, w in own) == pytest.approx(1.0) for own in worn.links)
    hand = np.array([sum(w for b, w in own if b == _HAND) for own in worn.links]).reshape(-1, 3)
    assert np.abs(hand - np.roll(hand, 1, 1)).max() < 0.6       # прямое ребро срезало бы скрутку


def test_bones_take_a_third_and_two_thirds_of_the_twist():
    first, second = _bones()
    hand = np.array([[np.cos(a / 2), np.sin(a / 2), 0, 0] for a in (0.0, _TURN / 2, _TURN)])
    for bone, share in ((first, 1 / 3), (second, 2 / 3)):
        got = 2 * np.arctan2(*bone.follow(hand).T[[1, 0]])
        assert got[[0, 2]] == pytest.approx([0.0, _TURN * share], abs=0.02)
        assert np.diff(got).min() > 0


def test_bare_forearm_twists_evenly_and_never_bends():
    """Часы шпиона: рука в модели одна, скрутка нужна при любом повороте"""
    turns = np.radians([0.0, 30, 60])
    rolls = [h for h in _built(turns, "r") if not h.name.startswith(twist.BEND)]
    assert [h.name for h in rolls] == [f"{twist.ROLL}r{i}" for i in range(1, twist.ROLLS + 1)]
    hand = np.array([[np.cos(turns[2] / 2), np.sin(turns[2] / 2), 0, 0]])
    bent = twist._times(np.array([[np.cos(0.4), 0, 0, np.sin(0.4)]]), hand)
    got = [bone.follow(hand)[0] for bone in rolls]
    angle = np.array([2 * np.arctan2(x, w) for w, x, _y, _z in got])
    assert angle[-1] > 0.75 * turns[2]
    assert angle == pytest.approx(angle[-1] * np.arange(1, twist.ROLLS + 1) / twist.ROLLS, abs=0.01)
    assert all(np.abs(bone.follow(bent)[0][2:]).max() < 1e-6 for bone in rolls)


def test_hand_that_hardly_twists_gets_no_bones(tmp_path):
    """Сгиб через лишние кости вздувал снайперу перчатку при выстреле из лука"""
    assert _bones(np.radians([0.0, 30, 60])) == []
    piece = fit.Skin(_garment(2.0, 0, 30), [body := _arm(tmp_path / "arm.smd")]).seat(_garment(2.5, 8, 28))
    piece = replace(piece, links=[_shared(x) for x in piece.position[:, 0]])
    worn = twist.Twist([], body.joints).wear(piece)
    assert len(worn.material) == len(piece.material) and worn.links == piece.links


def test_dust_of_a_weight_is_not_divided_by(tmp_path):
    turn = twist.Twist(_bones(), _arm(tmp_path / "arm.smd").joints)
    links = [(_HAND, 1.0), (_FOREARM, 1e-17)]
    assert turn._spread(links) == links


def test_bones_reach_the_mesh_and_the_qc(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    qc = tmp_path / "arm.qc"
    qc.write_text('$modelname "a.mdl"\n$body arm "arm.smd"\n', encoding="utf-8")
    turn = twist.Twist(_bones(np.linspace(0, _TURN, 60)), body.joints)
    body.links = [_shared(x) for x in body.position[:, 0]]
    turn.join(body)
    path = str(tmp_path / "arm.smd")
    arms.write(body, path, np.ones(len(body.material), bool), [])
    twist.describe(turn.bones, str(qc), path)
    again = arms.read(path)
    names = {j.name: j for j in again.joints.values()}
    for bone in turn.bones:
        assert names[bone.name].world == pytest.approx(names["bip_hand_l"].world, abs=1e-4)
    assert {b for own in again.links for b, _w in own} >= set(turn.joints)
    rules = (tmp_path / "twist.vrd").read_text(encoding="utf-8")
    assert rules.count("<helper>") == 2 and rules.count("<trigger>") == 2 * twist._SEEN
    assert '$proceduralbones "twist.vrd"' in qc.read_text(encoding="utf-8")


def test_arms_without_the_bones_are_left_alone(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    bones = [bone._replace(hand="other") for bone in _bones()]
    turn = twist.Twist(bones, body.joints)
    before, links = body.head, [list(own) for own in body.links]
    turn.join(body)
    assert (body.head, body.links, turn.bones) == (before, links, [])
    assert twist.helpers("scout", SimpleNamespace(read=lambda _path: None)) == ()


def test_preview_clip_gets_the_same_bones():
    bones = _bones()
    hand = [np.sin(_TURN / 2), 0, 0, np.cos(_TURN / 2)]
    clip = {"tracks": [{"name": "bip_hand_l", "positions": [], "quaternions": hand}]}
    twist.animate(clip, bones)
    assert [t["name"] for t in clip["tracks"][1:]] == [b.name for b in bones]
    x, _y, _z, w = clip["tracks"][2]["quaternions"]
    assert 2 * np.arctan2(x, w) == pytest.approx(_TURN * 2 / 3, abs=0.02)


# Родной рукав подрывника, который кончается у локтя


def test_sleeve_that_ends_at_the_elbow_gets_its_shape_from_the_player(tmp_path):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 12.0, "demoman_red", _owner), (1.2, 10.0, 30.0, "hands", _owner))
    assert sleeve.cut_of(body)
    fit.Skin(_joined(_garment(3.0, 0, 12.5), _garment(1.2, 10, 30)), [body])
    red = np.repeat(np.array(body.material) == "demoman_red", 3)
    at, radius = body.position[red][:, 0], np.linalg.norm(body.position[red][:, 1:], axis=1)
    assert at.max() == pytest.approx(12.5, abs=0.15)
    assert radius[at > 9].min() > 2.8
    assert radius[at < 5.5].max() == pytest.approx(2.0, abs=0.05)
    assert np.linalg.norm(body.position[~red][:, 1:], axis=1).max() == pytest.approx(1.2)


def test_tear_behind_the_elbow_leaves_no_patch_of_the_native_sleeve(tmp_path):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 18.0, "sleeve", _owner), (1.5, 17.0, 30.0, "hands", _owner))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.2, 0, 18))
    middle = piece.position.reshape(-1, 3, 3).mean(1)
    torn = np.linalg.norm(middle - [4.0, 2.2, 0], axis=1) > 1.3
    corner = np.flatnonzero(np.repeat(torn, 3))
    piece = replace(piece, position=piece.position[corner], normal=piece.normal[corner], uv=piece.uv[corner],
                    links=[piece.links[c] for c in corner], material=piece.material[torn], under=piece.under[torn],
                    grown=None)
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    assert not torn.all() and not keep[(body.position.reshape(-1, 3, 3)[:, :, 0] < 9).all(1)].any()
