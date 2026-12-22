"""Массовый разбор SMD обязан давать то же, что построчный: по его номерам
треугольников сборка находит части модели"""

import numpy as np
import pytest

from src.services import smd_mesh, smd_pose

HEAD = "version 1\nnodes\n0 \"root\" -1\n1 \"bone_end\" 0\nend\ntriangles\n"
GOOD = """gun
0  1.5 0 0  0 0 1  0 0
1  2 1 0  0 1 0  1 0  2 0 0.25 1 0.75
0  0 2 1  1 0 0  1 1  1 1 1.0

wood
0  0 0 0  0 0 1  0 0  2 0 0.5 1
1  1 0 0  0 0 1  1 0  1 0 -1
7  0 1 0  0 0 1  1 1  0
"""


def _smd(tmp_path, body, tail="end\n"):
    path = tmp_path / "m.smd"
    path.write_text(HEAD + body + tail, encoding="utf-8")
    return str(path)


def _plain(path):
    lines = smd_mesh.triangle_lines(path)
    out = {}
    for at in range(0, len(lines), 4):
        verts = [smd_mesh.parse_vertex(row) for row in lines[at + 1:at + 4]]
        if all(verts):
            out.setdefault(lines[at], []).extend(verts)
    return out


def _links(tris, row):
    return [(b, w) for b, w in zip(tris.bones[row].tolist(), tris.weights[row].tolist()) if w]


@pytest.mark.parametrize("body", [
    GOOD,
    GOOD + "end_cap\n0 0 0 0 0 0 1 0\n0 0 0 0 0 0 1 0 0\n0 0 0 0 0 0 1 0 0\n" + GOOD,
    GOOD + "gun\n0 x 0 0 0 0 1 0 0\n0 0 0 0 0 0 1 0 0\n0 0 0 0 0 0 1 0 0\n" + GOOD,
    GOOD + "gun\n0 1 1 1 0 0 1 0 0 1 zero 1\n0 0 0 0 0 0 1 0 0\n0 0 0 0 0 0 1 0 0 99999999999999999999 1\n",
    GOOD + "gun\n0 0 0 0 0 0 1 0 0\n",
])
def test_same_as_line_by_line(tmp_path, body):
    path = _smd(tmp_path, body)
    made, plain = smd_mesh.read(path), _plain(path)
    assert list(made) == list(plain)
    for name, verts in plain.items():
        tris = made[name]
        assert tris.pos.tolist() == [list(v["pos"]) for v in verts]
        assert tris.nrm.tolist() == [list(v["nrm"]) for v in verts]
        assert tris.uv.tolist() == [list(v["uv"]) for v in verts]
        assert [_links(tris, n) for n in range(len(verts))] == [v["links"] for v in verts]


@pytest.mark.parametrize("name", ["end_cap", "end-cap", "barrel end"])
def test_material_name_does_not_end_the_section(tmp_path, name):
    assert list(smd_mesh.read(_smd(tmp_path, GOOD.replace("wood", name)))) == ["gun", name]


@pytest.mark.parametrize("body, tail", [("", "end\n"), (GOOD, "")])
def test_nothing_to_read(tmp_path, body, tail):
    assert smd_mesh.read(_smd(tmp_path, body, tail)) == {}


def test_pose_moves_like_one_vertex(tmp_path):
    mats = {0: (0.0, -1.0, 0.0, 1.0, 1.0, 0.0, 0.0, 2.0, 0.0, 0.0, 1.0, 0.0),
            1: (1.0, 0.0, 0.0, 0.0, 0.0, 0.0, -1.0, 0.0, 0.0, 1.0, 0.0, -1.0)}
    path = _smd(tmp_path, GOOD)
    made = smd_mesh.read(path)
    assert smd_mesh.pose(made, mats, "m")
    for name, verts in _plain(path).items():
        want = [smd_pose.apply_to_vertex(mats, v["links"], v["pos"], v["nrm"]) for v in verts]
        np.testing.assert_allclose(made[name].pos, [p for p, _ in want], atol=1e-9)
        np.testing.assert_allclose(made[name].nrm, [n for _, n in want], atol=1e-9)


def test_wild_pose_is_not_taken(tmp_path):
    made = smd_mesh.read(_smd(tmp_path, GOOD))
    before = made["gun"].pos.copy()
    far = {1: (1.0, 0.0, 0.0, 9000.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)}
    assert not smd_mesh.pose(made, far, "m")
    assert (made["gun"].pos == before).all()


def test_merge_keeps_triangles_in_file_order(tmp_path):
    one = smd_mesh.read(_smd(tmp_path, GOOD))
    two = smd_mesh.read(_smd(tmp_path, "wood\n" + "0 5 5 5 0 0 1 0 0\n" * 3))
    both = smd_mesh.merge([one, two])
    assert list(both) == ["gun", "wood"]
    assert both["wood"].pos[:3].tolist() == one["wood"].pos.tolist()
    assert both["wood"].pos[3:].tolist() == [[5.0, 5.0, 5.0]] * 3
    assert both["wood"].bones.shape == both["wood"].weights.shape
