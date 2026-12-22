"""«Мои брелки», свои картинки, скрытие и проверки до сборки"""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from src.services import work_store
from src.services.charms import build, check, library, model, pendants, pose, rig

_OBJ = """v -1 -1 0
v 1 -1 0
v 0 1 0
v 0 0 1.5
vt 0 0
vt 1 0
vt 0.5 1
f 1/1 3/3 2/2
f 1/1 2/2 4/3
f 2/1 3/2 4/3
f 3/1 1/2 4/3
"""

# Пластина 10x10 в плоскости YZ: брелок на расстоянии висит рядом, на кости - в ней
_PLATE = """version 1
nodes
  0 "weapon_bone" -1
end
skeleton
time 0
    0 0 0 0 0 0 0
end
triangles
c_knife
  0 0 -5 -5 1 0 0 0 0 1 0 1.0
  0 0 5 -5 1 0 0 1 0 1 0 1.0
  0 0 5 5 1 0 0 1 1 1 0 1.0
c_knife
  0 0 -5 -5 1 0 0 0 0 1 0 1.0
  0 0 5 5 1 0 0 1 1 1 0 1.0
  0 0 -5 5 1 0 0 0 1 1 0 1.0
end
"""


@pytest.fixture
def own(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "data_dir", lambda: tmp_path / "data")
    path = tmp_path / "gem.obj"
    path.write_text(_OBJ, encoding="utf-8")
    return path


@pytest.fixture
def plate(tmp_path, monkeypatch):
    monkeypatch.setattr(pose, "fp_downs", lambda *a: None)
    path = tmp_path / "c_knife.smd"
    path.write_text(_PLATE, encoding="utf-8")
    return str(path)


def test_own_model_outlives_its_file(own):
    entry = library.add(str(own))
    assert library.add(str(own))["id"] == entry["id"]
    assert [e["name"] for e in library.entries()] == ["gem"]
    own.unlink()
    assert len(pendants.load(entry["model"], 800).corners) == 12
    with Image.open(entry["thumb"]) as img:
        assert img.getbbox()


def test_hidden_entry_leaves_the_list_but_still_loads(own):
    entry = library.add(str(own))
    library.hide(entry["id"])
    assert library.entries() == []
    assert pendants.load(entry["model"], 800).groups
    assert library.add(str(own))["id"] == entry["id"] and len(library.entries()) == 1


def test_foreign_id_never_leaves_the_library(own, tmp_path):
    outside = tmp_path / "data" / "secret"
    outside.mkdir(parents=True)
    (outside / "meta.json").write_text(json.dumps({"name": "x"}), encoding="utf-8")
    for bad in ("../secret", "..", "", "C:/x"):
        with pytest.raises(pendants.PendantError):
            pendants.load("own:" + bad, 800)
        library.hide(bad)
    assert json.loads((outside / "meta.json").read_text()) == {"name": "x"}


def test_own_picture_replaces_only_its_material_and_charm(own, tmp_path):
    picture = tmp_path / "blue.png"
    Image.new("RGB", (8, 8), "blue").save(picture)
    entry = library.add(str(own))
    loaded = pendants.load(entry["model"], 800)
    name = loaded.groups[0][0]
    plain = model.Charm(anchor=(0, 0, 0), pendant="model", model=entry["model"])
    own_look = model.from_dict({**plain.to_dict(), "textures": {name: str(picture)}})
    mount = rig.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))
    built = rig.build([plain, own_look], [mount, mount], {0: loaded, 1: loaded})
    images = {m.image for m in built.models.values()}
    assert images == {str(picture)}
    assert set(built.sources.values()) == {name} and len(built.sources) == 2


def test_hidden_charm_keeps_its_number_but_not_its_bones():
    mount = rig.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))
    a = model.Charm(anchor=(0, 0, 0), visible=False)
    b = model.Charm(anchor=(0, 0, 0), hanger="none")
    built = rig.build([a, b], [mount, mount])
    assert [bone.name for bone in built.bones] == ["tf2sg_charm1_0"]
    assert [p.charm for p in built.parts] == [1]


def test_bake_skips_hidden_charms(tmp_path):
    ctx = SimpleNamespace(vpkroot_dir=tmp_path)
    hidden = model.Charm(anchor=(0, 0, 0), visible=False).to_dict()
    assert build.bake(ctx, [hidden], "no.qc", "c_knife", tf2_root="", misc_vpk="",
                      bypass_prefix="console") == 0


def test_clipping_is_told_only_for_a_charm_inside_the_weapon(plate):
    charms = [model.Charm(anchor=(0.0, 0.0, 0.0), hanger="none"),
              model.Charm(anchor=(0.0, 0.0, -5.0), length=4.0),
              model.Charm(anchor=(0.0, 0.0, 0.0), hanger="none", visible=False)]
    ready = build.prepare(plate, charms, "c_knife", "", "", None)
    assert check.clips(ready) == {0: "rest"}


def test_swinging_into_the_weapon_is_told_when_frequent(plate, monkeypatch):
    rest = np.array([0.0, 0.0, -1.0])
    side = np.array([1.0, 0.0, -0.05])
    # В покое висит рядом, в анимациях ложится в неё
    frames = {often: np.array([side if i % 10 < often else rest for i in range(100)])
              for often in (1, 6)}
    for often, expected in ((1, {}), (6, {0: "moves"})):
        monkeypatch.setattr(pose, "fp_downs",
                            lambda *a, d=frames[often]: {"weapon_bone": (rest, d)})
        ready = build.prepare(plate, [model.Charm(anchor=(-3.4, 0.0, 0.0), hanger="cord", length=3.0)],
                              "c_knife", "", "", None)
        assert check.clips(ready) == expected


def test_build_stops_with_a_reason_over_the_bone_limit(plate):
    many = [model.Charm(anchor=(0.0, 0.0, -5.0), hanger="cord", length=20.0) for _ in range(33)]
    ready = build.prepare(plate, many, "c_knife", "", "", None)
    assert check.stats(ready)["bones"] > check.MAX_BONES
    with pytest.raises(ValueError, match="костей"):
        build._check_limits(ready)


def test_work_takes_its_own_copy_of_the_charm_picture(tmp_path):
    picture = tmp_path / "upload.png"
    picture.write_bytes(b"png")
    files = tmp_path / "files"
    files.mkdir()
    charm = {**model.Charm(anchor=(0, 0, 0)).to_dict(),
             "textures": {"gem": str(picture), "lost": str(tmp_path / "none.png")}}
    edits = work_store._own_paths({"charms": [charm]}, lambda p: work_store._own_file(p, files))
    kept = edits["charms"][0]["textures"]
    assert set(kept) == {"gem"} and str(files) in kept["gem"]
    picture.unlink()
    assert work_store._prune(edits)["charms"][0]["textures"] == kept


def test_recent_models_come_first_and_junk_is_dropped(own):
    from src.config.app_config import AppConfig
    from src.services.charms import recent

    AppConfig.set(recent.RECENT_KEY, ["мусор", {"model": 5}, {"model": "../x"}])
    assert recent.items() == []
    for name in ("a", "b", "c", "d", "e", "f", "g", "b"):
        recent.remember({"pendant": "model", "model": "game:" + name, "model_name": name})
    recent.remember({"pendant": "cube", "model": ""})
    assert [i["model_name"] for i in recent.items()] == ["b", "g", "f", "e", "d", "c"]
    # Своей модели, которой нет в «Моих», нет и здесь
    recent.remember({"pendant": "model", "model": "own:0123456789ab"})
    assert [i["model_name"] for i in recent.items()] == ["b", "g", "f", "e", "d"]


def test_recent_charm_keeps_its_look_but_not_its_place(own, tmp_path):
    from src.config.app_config import AppConfig
    from src.services.charms import recent

    AppConfig.set(recent.RECENT_KEY, [])
    picture = tmp_path / "own.png"
    picture.write_bytes(b"png")
    charm = model.Charm(anchor=(1, 2, 3), hanger="cord", length=7.0, pendant="model",
                        model="game:models/x.mdl", paint=("#ff0000", "#0000ff"), visible=False,
                        textures={"gem": str(picture), "lost": str(tmp_path / "none.png")}).to_dict()
    recent.remember(charm)
    (look,) = recent.items()
    assert "anchor" not in look and "visible" not in look
    assert (look["hanger"], look["length"], look["paint"]) == ("cord", 7.0, ["#ff0000", "#0000ff"])
    assert look["textures"] == {"gem": str(picture)}


def test_recent_list_of_an_older_version_is_read(own):
    from src.config.app_config import AppConfig
    from src.services.charms import recent

    AppConfig.set(recent.RECENT_KEY, [{"model": "game:models/x.mdl", "name": "Шлем", "icon": "backpack/x"}])
    (look,) = recent.items()
    assert (look["model_name"], look["icon"], look["pendant"]) == ("Шлем", "backpack/x", "model")
