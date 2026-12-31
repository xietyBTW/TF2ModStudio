"""Своя модель шапки стоит на месте у каждого класса"""

import math

import numpy as np

from src.app import hat_class
from src.app.session import AppSession
from src.services import class_place, smd_mesh


def smd(path, pos, uv, mat="hat"):
    rows = [f"{mat}\n" + "".join(
        f"0 {p[0]:.6f} {p[1]:.6f} {p[2]:.6f} 0 0 1 {t[0]:.6f} {t[1]:.6f}\n"
        for p, t in zip(pos[i:i + 3], uv[i:i + 3])) for i in range(0, len(pos), 3)]
    path.write_text('version 1\nnodes\n0 "bip_head" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
                    "triangles\n" + "".join(rows) + "end\n")
    return str(path)


def test_own_model_moves_like_the_game_one(tmp_path):
    """У второго класса вещь в координатах головы и повёрнута, порядок
    треугольников другой, а часть вершин своя"""
    rng = np.random.default_rng(1)
    pos, uv = rng.uniform(-5, 5, (90, 3)) + (0, 70, 0), rng.uniform(0, 1, (90, 2))
    a = math.radians(90)
    rot = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])

    def moved(p):
        return p @ rot.T + (1, -2, -68)
    other = moved(pos)
    other[:12] += 3
    home = smd(tmp_path / "home.smd", pos, uv)
    target = smd(tmp_path / "target.smd", np.roll(other, 30, 0), np.roll(uv, 30, 0))
    mine = rng.uniform(-2, 2, (3, 3)) + (0, 72, 0)
    own = smd(tmp_path / "own.smd", mine, uv[:3], "mine")

    out = class_place.placed(own, home, target, str(tmp_path / "out"))
    np.testing.assert_allclose(smd_mesh.read(out)["mine"].pos, moved(mine), atol=0.01)
    assert class_place.placed(own, home, home, str(tmp_path / "out")) == own


def test_edits_open_on_the_class_they_were_made_on():
    s = AppSession()
    s._hat_models = {"scout": "a_scout.mdl", "engineer": "a_engineer.mdl"}
    p = s.preview
    p.weapon_key = "a_engineer.mdl"
    p.part_colors = {"m": {1: {"hex": "#ff0000"}}}
    edits = p.user_edits()
    p.weapon_key = "a_scout.mdl"
    p.forget_user_edits()
    assert not hat_class.to_edits_model(s)
    p.apply_user_edits(edits)
    assert hat_class.to_edits_model(s) and p.weapon_key == "a_engineer.mdl"


def test_parts_marked_on_another_class_are_carried_over(tmp_path):
    """Части размечены на инженере, а собирают одного скаута"""
    from types import SimpleNamespace
    from unittest.mock import patch

    from src.services import part_materials
    from src.services.vpk_service import VPKService

    marked, moved = [{"name": "a"}], [{"name": "b"}]
    ctx = SimpleNamespace(temp_dir=tmp_path, warn=None)
    r = SimpleNamespace(part_materials=marked, model_ready_path=None,
                        own_model_home="hat_engineer.mdl", hat_mdl_path="hat_scout.mdl")
    with patch.object(class_place, "part_specs", return_value=moved) as carry, \
            patch.object(part_materials, "apply_to_model", return_value={}):
        assert VPKService._stage_part_materials(ctx, r, "scout.qc", "k", None, "misc")[1] == moved
        assert carry.call_args.args[:3] == (marked, "hat_engineer.mdl", "misc")
        r.hat_mdl_path = "hat_engineer.mdl"
        assert VPKService._stage_part_materials(ctx, r, "eng.qc", "k", None, "misc")[1] == marked
