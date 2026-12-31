"""Имена параметров в PCF: игра читает их с учётом регистра"""

import io

import pytest

pytest.importorskip("srctools.dmx")
from srctools.dmx import Attribute, Element, ValueType  # noqa: E402

from src.services.particle_editor.export import serialize_pcf  # noqa: E402
from src.services.particle_editor_service import ParticleEditorService  # noqa: E402

FN = "Velocity Noise"


def _service(*attrs) -> ParticleEditorService:
    """Файл с одной системой fx и одним инициализатором"""
    mod = Element(FN, "DmeParticleOperator")
    mod["functionName"] = Attribute.string("functionName", FN)
    for attr in attrs:
        mod[attr.name] = attr
    fx = Element("fx", "DmeParticleSystemDefinition")
    fx["initializers"] = Attribute.array("initializers", ValueType.ELEMENT)
    fx["initializers"].append(mod)
    root = Element("root", "DmElement")
    root["particleSystemDefinitions"] = Attribute.array(
        "particleSystemDefinitions", ValueType.ELEMENT)
    root["particleSystemDefinitions"].append(fx)
    out = io.BytesIO()
    root.export_binary(out, version=2, fmt_name="pcf", fmt_ver=1, unicode="silent")
    svc = ParticleEditorService()
    svc.load_bytes(out.getvalue())
    return svc


def _saved(svc) -> dict:
    """{имя: значение} инициализатора так, как они записаны в файл"""
    root, *_ = Element.parse(io.BytesIO(serialize_pcf(svc)))
    fx = next(root["particleSystemDefinitions"].iter_elem())
    mod = next(fx["initializers"].iter_elem())
    return {a.name: a for a in mod.values()}


@pytest.fixture(autouse=True)
def canonical(monkeypatch):
    names = {}
    monkeypatch.setattr(ParticleEditorService, "_attr_canonical", names)
    return names


@pytest.mark.parametrize("attr, value", [
    (Attribute.int("Control Point Number", 0), 3),
    (Attribute.float("Spatial Noise Coordinate Scale", 0.5), 2.0),
    (Attribute.bool("Apply Velocity in Local Space (0/1)", False), True),
    (Attribute.vec3("Absolute Value", [0.0, 0.0, 0.0]), [1, 2, 3]),
    (Attribute.color("Tint Color", 0, 0, 0, 255), [9, 8, 7, 255]),
    (Attribute.string("LOS collision group", "NONE"), "DEBRIS"),
], ids=lambda v: v.name if isinstance(v, Attribute) else "")
def test_edit_keeps_attr_name(attr, value):
    svc = _service(attr)
    shown = svc.systems_json()["fx"]["initializers"][0]["attrs"]
    # Интерфейс присылает имя таким, каким его показали: строчными
    assert attr.name.lower() in shown
    assert svc.set_attr("fx", "initializers", 0, attr.name.lower(), value)
    assert attr.name in _saved(svc)


def test_save_restores_game_attr_names(canonical):
    canonical[("initializers", FN.lower())] = {"control point number": "Control Point Number"}
    svc = _service(Attribute.int("control point number", 5),
                   Attribute.float("my own", 1.0))
    saved = _saved(svc)
    assert saved["Control Point Number"].val_int == 5
    assert "control point number" not in saved
    assert "my own" in saved


def test_save_leaves_unknown_modules_alone(canonical):
    canonical[("operators", "other")] = {"control point number": "Control Point Number"}
    assert "control point number" in _saved(_service(Attribute.int("control point number", 5)))
