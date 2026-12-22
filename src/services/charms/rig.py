"""Брелки -> кости, сетка и $jigglebone. Одна функция на превью и на сборку"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.services.charms import hangers, meshes, pendants, physics
from src.services.charms.model import Charm


@dataclass(frozen=True)
class Mount:
    """Где брелок держится: кость модели и оси первой кости брелка в осях модели"""
    bone: str
    rotation: np.ndarray        # столбцы left, up, forward (pose.hang_rotation)
    #: Низ мира во всех кадрах анимаций в осях модели, None - анимаций нет
    downs: Optional[np.ndarray] = None


@dataclass(frozen=True)
class Bone:
    name: str
    parent: str
    world: np.ndarray           # 4x4 в осях модели, поза покоя


@dataclass
class Part:
    """Подвеска брелка `charm` в своём пространстве (середина в нуле, полуось 1)
    и где она на последней кости: local = T(base) * T(offset) * R * S(size).
    Вьювер двигает её гизмо, сборке она уже вшита в общую сетку"""
    charm: int
    bone: str
    base: np.ndarray            # середина подвески без сдвига, в осях кости
    top: float                  # конец цепочки на оси кости
    half: float                 # полувысота подвески при размере 1
    local: np.ndarray           # 4x4
    mesh: meshes.Mesh
    first: int                  # её треугольники в Rig.mesh
    count: int
    slowed: bool = False        # подвес короткий: живее движок уже не качает


@dataclass
class Rig:
    bones: List[Bone] = field(default_factory=list)
    mesh: meshes.Mesh = field(default_factory=meshes.Mesh)
    jiggles: List[Tuple[str, physics.Jiggle]] = field(default_factory=list)
    #: материал -> (отделка, цвет): VMT пишет сборка, превью красит сам
    materials: Dict[str, Tuple[str, str]] = field(default_factory=dict)
    #: материал подвески-модели -> pendants.Material (VMT игры или своя картинка)
    models: Dict[str, Any] = field(default_factory=dict)
    #: красный материал подвески -> синий, у подвески с цветами команд
    blue: Dict[str, str] = field(default_factory=dict)
    #: материал подвески-модели в Rig -> как он зовётся в самой модели
    sources: Dict[str, str] = field(default_factory=dict)
    parts: List[Part] = field(default_factory=list)


def material_name(finish: str, color: str) -> str:
    return f"tf2sg_charm_{finish}_{color.lstrip('#')}"


def build(charms: Sequence[Charm], mounts: Sequence[Mount],
          models: Optional[Dict[int, Any]] = None) -> Rig:
    """`models` - номер брелка -> pendants.Pendant у подвесок-моделей; без
    него такой брелок висит кубиком"""
    rig = Rig()
    for index, (charm, mount) in enumerate(zip(charms, mounts)):
        if not charm.visible:
            continue                # номер за ним остаётся: по нему брелок ищет панель
        _add_charm(rig, index, charm, mount, (models or {}).get(index))
    return rig


def _add_charm(rig: Rig, index: int, charm: Charm, mount: Mount, model=None) -> None:
    links = hangers.plan(charm.hanger, charm.length, charm.size, weight=charm.weight,
                         liveliness=charm.liveliness, settle=charm.settle, swing=charm.swing)
    world = np.eye(4)
    world[:3, :3] = mount.rotation
    world[:3, 3] = charm.anchor
    names, worlds, parent = [], [], mount.bone
    for k, link in enumerate(links):
        name = f"tf2sg_charm{index}_{k}"
        rig.bones.append(Bone(name, parent, world.copy()))
        rig.jiggles.append((name, link.jiggle))
        names.append(name)
        worlds.append(world.copy())
        parent = name
        step = np.eye(4)
        step[2, 3] = link.length
        world = world @ step
    lengths = [link.length for link in links]

    finish = "cord" if charm.hanger == "cord" else "metal"
    hanger_mat = _material(rig, finish, charm.hanger_color) if charm.hanger != "none" else ""
    if charm.hanger == "cord":
        meshes.cord(rig.mesh, hanger_mat, worlds[:-1], names[:-1], worlds[-1])
    elif charm.hanger == "chain":
        meshes.chain(rig.mesh, hanger_mat, worlds[:-1], names[:-1], lengths[:-1])
    elif charm.hanger == "ring":
        meshes.ring(rig.mesh, hanger_mat, worlds[0], names[0], lengths[0])
    links_end = [(names[-1], 1.0)]
    part = meshes.Mesh()
    if model is not None:
        half = meshes.model_pendant(part, _model_materials(rig, charm, model), model, links_end)
    else:
        shape = charm.pendant if charm.pendant != "model" else "cube"
        meshes.pendant(part, _material(rig, "metal", charm.pendant_color), np.eye(4), 0.0,
                       shape, 1.0, links_end)
        half = 1.0
    base = np.array([0.0, 0.0, lengths[-1] + half * charm.size])
    local = placement(base + charm.offset, charm.rot, charm.size)
    first = len(rig.mesh.triangles)
    meshes.bake(rig.mesh, part, worlds[-1] @ local)
    rig.parts.append(Part(index, names[-1], base, lengths[-1], half, local, part, first,
                          len(part.triangles), links[0].jiggle.slowed))


def placement(at, quat, size: float) -> np.ndarray:
    """T(at) * R(quat) * S(size); кватернион (x, y, z, w), как у three.js"""
    x, y, z, w = quat
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    out = np.eye(4)
    out[:3, :3] = r * size
    out[:3, 3] = at
    return out


def _model_materials(rig: Rig, charm: Charm, model) -> Dict[str, str]:
    """Материалы модели -> имена в Rig. Своя картинка человека важнее родной,
    без текстуры и VMT - цвет подвески"""
    look = (charm.model.lower(), sorted(charm.textures.items()), charm.pendant_color, charm.paint)
    tag = hashlib.sha1(repr(look).encode("utf-8")).hexdigest()[:8]
    out = {}
    for k, (name, _first, _count) in enumerate(model.groups):
        found = model.materials.get(name)
        own = charm.textures.get(name, "")
        out[name] = f"tf2sg_charm_m{tag}_{k}"
        rig.sources[out[name]] = name
        if own:
            # VMT игры сюда не годится: у красящихся шапок альфа текстуры -
            # маска краски, и своя картинка ушла бы в цвет краски целиком
            rig.models[out[name]] = pendants.Material(image=own, preview=own)
        elif found is None or not (found.vmt or found.image):
            rig.materials[out[name]] = ("metal", charm.pendant_color)
        else:
            rig.models[out[name]] = found
            if found.blue:
                rig.blue[out[name]] = twin = out[name] + "_blue"
                rig.models[twin] = pendants.Material(vmt=found.blue, preview=found.blue_preview)
    return out


def _material(rig: Rig, finish: str, color: str) -> str:
    name = material_name(finish, color)
    rig.materials[name] = (finish, color)
    return name
