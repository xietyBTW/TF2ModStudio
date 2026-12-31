"""Проверка частиц перед сборкой ругается только на правки человека

Игровой огонь горящего игрока скрыт от его камеры нарочно: окно «Исправить и
собрать» не должно предлагать это «чинить» в нетронутом эффекте
"""

from types import SimpleNamespace

from src.app.particles_editor import ParticlesEditor, _touched

CAMERA = (None, 0, "control point to disable rendering if it is the camera", "integer")


def _entry(status, attrs=(), modules=None):
    return {"status": status, "attrs": list(attrs), "modules": modules or {}}


def test_untouched_system_is_not_checked():
    assert not _touched(_entry("same"), CAMERA)


def test_other_edit_in_the_system_does_not_blame_valve_value():
    assert not _touched(_entry("changed", attrs=["max_particles"]), CAMERA)


def test_own_edit_of_the_attribute_is_checked():
    assert _touched(_entry("changed", attrs=[CAMERA[2]]), CAMERA)


def test_new_system_and_general_findings_are_checked():
    assert _touched(_entry("added"), CAMERA)
    assert _touched(None, None)


def test_module_attribute_follows_the_module_diff():
    fix = ("emitters", 1, "emission_rate", "float")
    assert _touched(_entry("changed", modules={"emitters": {1: {"status": "changed",
                                                                "attrs": ["emission_rate"]}}}), fix)
    assert not _touched(_entry("changed", modules={"emitters": {0: {"status": "changed",
                                                                    "attrs": ["emission_rate"]}}}), fix)
    assert _touched(_entry("changed", modules={"emitters": {1: {"status": "added", "attrs": []}}}), fix)


def _editor(stock, now, found):
    pcf = SimpleNamespace(
        systems_json=lambda: now, _stock_systems=stock,
        materials_json=lambda root, names: {n: {} for n in names if n in found},
        material_names=lambda: [s["attrs"]["material"]["v"] for s in now.values()],
        is_custom_material=lambda name: name == "effects/mine.vmt",
        rename_material=lambda old, new: False)
    editor = ParticlesEditor.__new__(ParticlesEditor)
    editor._host = SimpleNamespace(tf2_paths=lambda: {"root": "tf2"})
    editor.pcf = pcf
    return editor


def _system(material, **attrs):
    return {"attrs": {"material": {"t": "string", "v": material},
                      **{k: {"t": "integer", "v": v} for k, v in attrs.items()}}}


def test_only_an_own_material_without_texture_is_reported():
    editor = _editor(
        {"moved": _system("a.vmt"), "tuned": _system("gone.vmt", rate=1), "same": _system("gone.vmt")},
        {"moved": _system("b.vmt"), "tuned": _system("gone.vmt", rate=2), "same": _system("gone.vmt")},
        found=())
    assert [f.system for f in editor._lint_own() if f.rule == "material_missing"] == ["moved"]


def test_material_path_must_fit_the_mod():
    now = {"a": _system("effects/mine.vmt"), "b": _system("effects/other.vmt")}
    editor = _editor(now, now, found=())
    for bad in ("", "../../x.vmt", "effects/мой.vmt", "effects/a?.vmt"):
        assert "латиницей" in editor.rename_particle_material("effects/mine.vmt", bad)["error"]
    assert "занят" in editor.rename_particle_material("effects/mine.vmt", "effects\\other")["error"]
