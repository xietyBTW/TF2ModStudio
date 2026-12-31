"""Брелки -> кости, сетка и $jigglebone. Одна функция на превью и на сборку"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Collection, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.services import smd_pose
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
    #: материал -> (отделка, цвет): текстуру пишет сборка, превью красит сам
    materials: Dict[str, Tuple[str, str]] = field(default_factory=dict)
    #: материал подвески-модели -> pendants.Material (VMT игры или своя картинка)
    models: Dict[str, Any] = field(default_factory=dict)
    #: красный материал подвески -> синий, у подвески с цветами команд
    blue: Dict[str, str] = field(default_factory=dict)
    #: материал -> (номер брелка, как его назвать: модель, фигура или подвес)
    labels: Dict[str, Tuple[int, str]] = field(default_factory=dict)
    parts: List[Part] = field(default_factory=list)

    @property
    def cards(self) -> List[str]:
        """Красные материалы: у каждого своя карточка"""
        return [name for name in (*self.materials, *self.models) if name not in self.blue.values()]


def build(charms: Sequence[Charm], mounts: Sequence[Mount],
          models: Optional[Dict[int, Any]] = None, apart: Collection[str] = ()) -> Rig:
    """`models` - номер брелка -> pendants.Pendant у подвесок-моделей; без
    него такой брелок висит кубиком. `apart` - материалы, у которых человек
    положил командам разные картинки"""
    rig = Rig()
    for index, (charm, mount) in enumerate(zip(charms, mounts)):
        if not charm.visible:
            continue                # номер за ним остаётся: по нему брелок ищет панель
        _add_charm(rig, index, charm, mount, (models or {}).get(index))
    for looks in (rig.materials, rig.models):
        for name in looks.keys() & (set(apart) - rig.blue.keys()):
            rig.blue[name] = f"{name}_blue"
            looks[rig.blue[name]] = looks[name]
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
    hanger_mat = charm.hanger_card
    if charm.hanger != "none":
        rig.materials[hanger_mat] = (finish, charm.hanger_color)
        rig.labels[hanger_mat] = index, charm.hanger
    if charm.hanger == "cord":
        meshes.cord(rig.mesh, hanger_mat, worlds[:-1], names[:-1], worlds[-1])
    elif charm.hanger == "chain":
        meshes.chain(rig.mesh, hanger_mat, worlds[:-1], names[:-1], lengths[:-1])
    elif charm.hanger == "ring":
        meshes.ring(rig.mesh, hanger_mat, worlds[0], names[0], lengths[0])
    links_end = [(names[-1], 1.0)]
    part = meshes.Mesh()
    if model is not None:
        half = meshes.model_pendant(part, _model_materials(rig, index, charm, model), model, links_end)
    else:
        shape = charm.pendant if charm.pendant != "model" else "cube"
        figure = charm.pendant_card()
        rig.materials[figure] = ("metal", charm.pendant_color)
        rig.labels[figure] = index, shape
        meshes.pendant(part, figure, np.eye(4), 0.0, shape, 1.0, links_end)
        half = 1.0
    base = np.array([0.0, 0.0, lengths[-1] + half * charm.size])
    local = placement(base + charm.offset, charm.rot, charm.size)
    first = len(rig.mesh.triangles)
    meshes.bake(rig.mesh, part, worlds[-1] @ local)
    rig.parts.append(Part(index, names[-1], base, lengths[-1], half, local, part, first,
                          len(part.triangles), links[0].jiggle.slowed))


def placement(at, quat, size: float) -> np.ndarray:
    """T(at) * R(quat) * S(size)"""
    out = np.eye(4)
    out[:3, :3] = smd_pose.quat_matrix(quat) * size
    out[:3, 3] = at
    return out


def _model_materials(rig: Rig, index: int, charm: Charm, model) -> Dict[str, str]:
    """Материалы модели -> имена в Rig. Без текстуры и VMT - цвет подвески"""
    out = {}
    for name, _first, _count in model.groups:
        found = model.materials.get(name)
        out[name] = card = charm.pendant_card(name)
        parts = [charm.model_name, name if len(model.groups) > 1 or not charm.model_name else ""]
        rig.labels[card] = index, " · ".join(filter(None, parts))
        if found is None or not (found.vmt or found.image):
            rig.materials[card] = ("metal", charm.pendant_color)
        else:
            rig.models[card] = found
            if found.blue:
                rig.blue[card] = twin = f"{card}_blue"
                rig.models[twin] = pendants.Material(vmt=found.blue, preview=found.blue_preview)
    return out
