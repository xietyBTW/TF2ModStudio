"""Брелок от описания до QC и SMD оружия, без studiomdl"""

import re
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from src.services.charms import build, hangers, meshes, model, pose, rig

_SMD = """version 1
nodes
  0 "weapon_bone" -1
  1 "blade" 0
end
skeleton
time 0
    0 0.000000 0.000000 0.000000 0.000000 0.000000 0.000000
    1 0.000000 5.000000 0.000000 0.000000 0.000000 0.000000
end
triangles
c_knife
  0 0 0 0 0 0 1 0 0 1 0 1.0
  0 1 0 0 0 0 1 1 0 1 0 1.0
  1 0 9 0 0 0 1 0 1 1 1 1.0
end
"""


def test_charm_round_trips_and_clamps_garbage():
    charm = model.from_dict({"anchor": [1, 2, 3], "hanger": "cord", "length": 99,
                             "pendant": "nope", "hanger_color": "red", "weight": -4})
    assert charm.hanger == "cord" and charm.length == model.LENGTH_RANGE[1]
    assert charm.pendant == "cube" and charm.hanger_color == "#b8b8b8" and charm.weight == 0
    assert model.from_dict(charm.to_dict()) == charm
    (kept,) = model.load_all([{"anchor": [1]}, "x", charm.to_dict()])
    assert kept == replace(charm, id=kept.id) and kept.id


def test_chain_mesh_uses_the_hanger_pitch():
    assert meshes.LINK_PITCH == pytest.approx(hangers.KINDS["chain"].pitch)


def test_hang_rotation_points_down_and_keeps_up_away_from_every_frame():
    rest = np.array([0.0, 0.0, -1.0])
    swings = np.array([rest, [0.0, 0.9, -0.44], [0.0, -0.9, -0.44]])
    r = pose.hang_rotation(rest, swings)
    assert r[:, 2] == pytest.approx(rest)
    assert np.allclose(r.T @ r, np.eye(3), atol=1e-9)
    # Кадры качаются вдоль Y: ось up должна уйти от них в X
    assert abs(r[:, 1][0]) == pytest.approx(1.0, abs=0.01)


def test_rig_hangs_bones_down_from_the_anchor():
    charm = model.Charm(anchor=(1.0, 2.0, 3.0), hanger="cord", length=6.0, id="00000a")
    built = rig.build([charm], [rig.Mount("blade", pose.hang_rotation(pose.WORLD_DOWN))])
    assert [b.parent for b in built.bones] == ["blade"] + [b.name for b in built.bones[:-1]]
    assert built.bones[0].world[:3, 3] == pytest.approx([1, 2, 3])
    assert built.bones[-1].world[2, 3] < 3 - 4      # ниже точки по мировой Z
    assert [name for name, _j in built.jiggles] == [b.name for b in built.bones]
    assert built.materials == {"tf2sg_charm_00000a_hanger": ("cord", "#b8b8b8"),
                               "tf2sg_charm_00000a_cube": ("metal", "#d8a848")}


def test_ring_holds_a_dangling_pendant():
    charm = model.Charm(anchor=(0, 0, 0), hanger="ring", length=1.0)
    built = rig.build([charm], [rig.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))])
    assert len(built.bones) == 2 and built.mesh.triangles
    assert built.parts[0].bone == built.bones[1].name and built.parts[0].top == 0


def test_bake_writes_bones_triangles_and_jigglebones(tmp_path, monkeypatch):
    smd = tmp_path / "c_knife.smd"
    smd.write_text(_SMD, encoding="utf-8")
    qc = tmp_path / "c_knife.qc"
    qc.write_text('$modelname "c_knife.mdl"\n$body "studio" "c_knife.smd"\n'
                  '$cdmaterials "console\\models\\weapons\\c_items\\"\n', encoding="utf-8")
    monkeypatch.setattr(pose, "fp_downs", lambda *a: None)
    ctx = SimpleNamespace(vpkroot_dir=tmp_path / "root")
    charm = model.Charm(anchor=(0.0, 8.5, 0.0), hanger="chain", length=2.0, id="00000a")
    weapon = '"VertexLitGeneric"\n{\n\t"$baseTexture" "models/knife"\n\t"$phongexponent" "77"\n}\n'
    monkeypatch.setattr(build.look, "weapon_texts", lambda *a: (weapon, weapon))
    request = SimpleNamespace(charms=[charm.to_dict()], tf2_root_dir="", mode="", side_cards=None, charms_like="")

    assert build.bake(ctx, request, str(qc), "c_knife", misc_vpk="", bypass_prefix="console")

    text = smd.read_text(encoding="utf-8")
    # Ближайшая к точке вершина - у клинка: брелок держится за его кость
    assert re.search(r'\s2 "tf2sg_charm0_0" 1\n', text)
    assert charm.hanger_card in text and text.rstrip().endswith("end")
    qc_text = qc.read_text(encoding="utf-8")
    assert qc_text.count("$jigglebone") == len(hangers.plan("chain", 2.0, 0.45))
    assert '$definebone "tf2sg_charm0_0" "blade"' in qc_text
    assert re.search(r'\$cdmaterials "console\\models\\tf2sg_charms\\?"', qc_text)
    vmt = ctx.vpkroot_dir / "materials" / "console" / "models" / "tf2sg_charms"
    look = (vmt / f"{charm.pendant_card()}.vmt").read_text(encoding="utf-8")
    assert '"77"' in look and f"console/models/tf2sg_charms/{charm.pendant_card()}" in look
    assert (vmt / f"{charm.pendant_card()}.vtf").is_file()


def test_point_picked_on_the_idle_pose_hangs_from_the_moved_bone(tmp_path, monkeypatch):
    """Превью показывает модель в позе idle: точку на сдвинутой кости сборка
    переводит в bind, а превью получает кость там, где её видно"""
    monkeypatch.setattr(pose, "fp_downs", lambda *a: None)
    body = tmp_path / "c_knife.smd"
    body.write_text(_SMD, encoding="utf-8")
    idle = tmp_path / "idle.smd"
    idle.write_text(_SMD.split("triangles")[0].replace(
        "1 0.000000 5.000000 0.000000", "1 0.000000 5.000000 4.000000"), encoding="utf-8")
    ready = build.prepare(str(body), [model.Charm(anchor=(0.0, 5.0, 13.0))], "c_knife",
                          "", "", str(idle))
    assert ready.mounts[0].bone == "blade"
    assert ready.rig.bones[0].world[:3, 3] == pytest.approx([0, 5, 9])
    assert ready.posed["blade"][:3, 3] == pytest.approx([0, 5, 4])


def test_charm_hangs_by_the_hand_pose_of_its_own_bone():
    # Лечебная пушка: корпус на weapon_bone_L, и в руках она повёрнута не как weapon_bone
    nodes = {0: ("weapon_bone_L", -1), 1: ("weapon_bone", 0), 2: ("joint_lever", 0)}
    worlds = {b: np.eye(4) for b in nodes}
    side, down = np.array([1.0, 0.0, 0.0]), np.array([0.0, -1.0, 0.0])
    downs = {"weapon_bone": (side, np.array([side])), "weapon_bone_l": (down, np.array([down]))}
    for bone in (0, 2):
        assert build._mount(bone, nodes, worlds, downs).rotation[:, 2] == pytest.approx(down)
    assert build._mount(1, nodes, worlds, downs).rotation[:, 2] == pytest.approx(side)
    assert build._mount(2, nodes, worlds, None).rotation[:, 2] == pytest.approx(pose.WORLD_DOWN)
