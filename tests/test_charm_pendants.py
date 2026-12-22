"""Подвеска-модель: свой файл в Rig, материалы в сборку"""

import numpy as np
import pytest
from PIL import Image

from src.services.charms import build, meshes, model, pendants, pose, rig

_SMD = """version 1
nodes
  0 "root" -1
end
skeleton
time 0
    0 0 0 0 0 0 0
end
triangles
gem
  0 0 0 10 0 0 1 0 0 1 0 1.0
  0 4 0 6 0 0 1 1 0 1 0 1.0
  0 0 2 6 0 0 1 0 1 1 0 1.0
end
"""


@pytest.fixture
def smd(tmp_path):
    path = tmp_path / "gem.smd"
    path.write_text(_SMD, encoding="utf-8")
    return str(path)


def test_model_is_normalized_top_down_along_the_bone(smd):
    p = pendants.load("file:" + smd, 800)
    pos = p.corners[:, 0:3]
    # Верх модели (z=10) - в нуле, модель уходит по +Z кости, полуось 1
    assert pos[:, 2].min() == pytest.approx(0) and pos[:, 2].max() == pytest.approx(2)
    assert np.abs(pos[:, 0:2]).max() == pytest.approx(1)
    assert p.groups == (("gem", 0, 1),)


def test_unknown_source_and_missing_file_are_pendant_errors(tmp_path):
    with pytest.raises(pendants.PendantError):
        pendants.load("ftp:x", 800)
    with pytest.raises(pendants.PendantError):
        pendants.load("file:" + str(tmp_path / "none.obj"), 800)


def test_model_charm_needs_a_source():
    assert model.from_dict({"anchor": [0, 0, 0], "pendant": "model"}).pendant == "cube"
    c = model.from_dict({"anchor": [0, 0, 0], "pendant": "model", "model": "file:x.obj",
                         "model_name": "x", "detail": 10})
    assert (c.pendant, c.detail) == ("model", pendants.DETAIL_RANGE[0])
    assert model.from_dict(c.to_dict()) == c


def test_rig_hangs_the_model_below_the_last_link_with_its_uv(smd, tmp_path):
    tex = tmp_path / "gem.png"
    Image.new("RGB", (8, 8), "red").save(tex)
    p = pendants.load("file:" + smd, 800)
    p = pendants.Pendant(p.corners, p.groups, {"gem": pendants.Material(image=str(tex), preview=str(tex))})
    charm = model.Charm(anchor=(0.0, 0.0, 0.0), pendant="model", model="file:" + smd, size=2.0)
    built = rig.build([charm], [rig.Mount("blade", pose.hang_rotation(pose.WORLD_DOWN))], {0: p})
    name = next(iter(built.models))
    tris = [v for m, v in built.mesh.triangles if m == name]
    assert len(tris) == 1
    assert {tuple(round(x, 3) for x in uv) for _p, _n, uv, _l in tris[0]} == {(0, 0), (1, 0), (0, 1)}
    last = built.bones[-1]
    assert all(lk == [(last.name, 1.0)] for _p, _n, _uv, lk in tris[0])
    # Висит ниже конца последнего звена
    assert max(v[0][2] for v in tris[0]) <= last.world[2, 3] + 1e-6

    out = tmp_path / "root"
    build.write_models(out, "models\\tf2sg_charms\\x", built.models)
    folder = out / "materials" / "models" / "tf2sg_charms" / "x"
    assert (folder / f"{name}.vtf").is_file()
    assert "models/tf2sg_charms/x/" + name in (folder / f"{name}.vmt").read_text(encoding="utf-8")


def test_game_material_is_copied_as_is(tmp_path):
    vmt = '"VertexLitGeneric" { "$basetexture" "models/player/items/x" }'
    build.write_models(tmp_path, "models/tf2sg_charms/y", {"m": pendants.Material(vmt=vmt)})
    assert (tmp_path / "materials/models/tf2sg_charms/y/m.vmt").read_text(encoding="utf-8") == vmt


def test_unreadable_model_hangs_as_a_cube():
    charm = model.Charm(anchor=(0.0, 0.0, 0.0), pendant="model", model="file:nope.obj")
    built = rig.build([charm], [rig.Mount("blade", pose.hang_rotation(pose.WORLD_DOWN))])
    assert not built.models and built.mesh.triangles


def test_any_reader_failure_is_a_pendant_error(tmp_path, monkeypatch):
    path = tmp_path / "broken.obj"
    path.write_text("v 0 0 0", encoding="utf-8")
    monkeypatch.setattr(pendants.mi, "load_mesh", lambda p: 1 / 0)
    with pytest.raises(pendants.PendantError):
        pendants.load("file:" + str(path), 800)


def test_missing_own_texture_builds_a_plain_material(tmp_path):
    build.write_models(tmp_path, "models/tf2sg_charms/z",
                       {"m": pendants.Material(image=str(tmp_path / "gone.png"))})
    vmt = (tmp_path / "materials/models/tf2sg_charms/z/m.vmt").read_text(encoding="utf-8")
    assert "all_class/white" in vmt


def test_part_sits_under_the_chain_and_follows_offset_and_turn(smd):
    p = pendants.load("file:" + smd, 800)
    mount = [rig.Mount("blade", np.eye(3))]           # кость смотрит по +Z модели
    plain = rig.build([model.Charm(anchor=(0.0, 0.0, 0.0), pendant="model",
                                   model="file:" + smd, size=2.0)], mount, {0: p})
    part = plain.parts[0]
    end = plain.bones[-1].world[2, 3]
    tri = plain.mesh.triangles[part.first][1]
    # Верх модели - ровно на конце последнего звена, середина ниже на полувысоту
    assert min(v[0][2] for v in tri) == pytest.approx(end + part.base[2] - 2.0)

    # Пол-оборота вокруг X: верх уходит вниз, середина остаётся на месте
    flipped = rig.build([model.Charm(anchor=(0.0, 0.0, 0.0), pendant="model", model="file:" + smd,
                                     size=2.0, offset=(0.0, 0.0, 1.0), rot=(1.0, 0.0, 0.0, 0.0))],
                        mount, {0: p})
    a = np.array([v[0] for v in tri])
    b = np.array([v[0] for v in flipped.mesh.triangles[flipped.parts[0].first][1]])
    centre = end + part.base[2]
    assert b[:, 2] == pytest.approx(2 * centre - a[:, 2] + 1.0)
    assert len(flipped.mesh.triangles) == len(plain.mesh.triangles)


def test_gizmo_fields_are_cleaned():
    c = model.from_dict({"anchor": [0, 0, 0], "offset": [1, "x", 3], "rot": [0, 0, 0, 0]})
    assert c.offset == (0, 0, 0) and c.rot == (0, 0, 0, 1)
    c = model.from_dict({"anchor": [0, 0, 0], "offset": [99, 0, -1], "rot": [0, 0, 2, 0]})
    assert c.offset == (model.OFFSET_RANGE[1], 0, -1) and c.rot == (0, 0, 1, 0)
    assert model.from_dict(c.to_dict()) == c


class _Game:
    """Шапка с двумя командами и краской, без файлов игры"""

    def __init__(self, vmts):
        self._vmts = vmts

    def find_vmt(self, _cds, name):
        text = self._vmts.get(name)
        return (f"materials/{name}.vmt", text) if text else (None, None)

    def read(self, path):
        text = self._vmts.get(path[len("materials/"):-len(".vmt")])
        return text.encode() if text else None

    def find_vtf_for_basetexture(self, _name):
        return None


_PAINTED = ('"VertexLitGeneric"\n{{\n\t"$basetexture" "models/{0}"\n\t"$colortint_base" "{{ {1} }}"\n'
            '\t"Proxies"\n\t{{\n\t\t"ItemTintColor"\n\t\t{{\n\t\t\t"resultVar" "$colortint_tmp"\n\t\t}}\n\t}}\n}}\n')


def _look(tmp_path, paint=(), blue="180 0 0"):
    game = _Game({"hat": _PAINTED.format("hat", "180 0 0"), "hat_blue": _PAINTED.format("hat", blue)})
    return pendants._game_materials(game, ["hat"], ["hat", "hat_blue"], [], (("hat",), ("hat_blue",)),
                                    str(tmp_path), paint)["hat"]


def test_game_pendant_keeps_both_teams(tmp_path):
    look = _look(tmp_path, blue="0 0 180")
    assert "180 0 0" in look.vmt and "0 0 180" in look.blue and look.paintable


def test_same_look_of_both_teams_makes_no_blue_material(tmp_path):
    assert _look(tmp_path).blue == ""


def test_paint_is_written_into_the_material(tmp_path):
    look = _look(tmp_path, paint=("#ff8000", "#0080ff"))
    assert "255 128 0" in look.vmt and "0 128 255" in look.blue
    assert "ItemTintColor" not in look.vmt


def test_team_pendant_adds_a_skin_row_to_the_weapon(smd):
    look = pendants.Material(vmt="red", blue="blue")
    p = pendants.load("file:" + smd, 800)
    p = pendants.Pendant(p.corners, p.groups, {"gem": look})
    charm = model.Charm(anchor=(0.0, 0.0, 0.0), pendant="model", model="game:models/x.mdl")
    built = rig.build([charm], [rig.Mount("blade", pose.hang_rotation(pose.WORLD_DOWN))], {0: p})
    (red, twin), = built.blue.items()
    assert (built.models[red].vmt, built.models[twin].vmt) == ("red", "blue")
    assert twin not in {m for m, _v in built.mesh.triangles}


def test_only_game_pendants_are_painted():
    raw = {"anchor": [0, 0, 0], "pendant": "model", "paint": ["#FF8000", "#0080ff"]}
    assert model.from_dict({**raw, "model": "game:models/x.mdl"}).paint == ("#ff8000", "#0080ff")
    assert model.from_dict({**raw, "model": "own:0123456789ab"}).paint == ()
