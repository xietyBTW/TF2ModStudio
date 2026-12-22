"""Модель косметики прямо из VPK: меш, кости с позой покоя и строки скина

Crowbar здесь не нужен: рукава читаются тем же mdl_mesh, что и подвески
брелков, а поза покоя лежит в самом MDL
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

import numpy as np

_BONE = 216                 # размер mstudiobone_t
_USED_BY_VERTEX = 0x400     # BONE_USED_BY_VERTEX_LOD0


class GarmentError(ValueError):
    """Модель косметики не прочитана. Текст - человеку"""


@dataclass(frozen=True)
class Bone:
    name: str
    parent: int
    world: np.ndarray       # 4x4 позы покоя в осях модели
    used: bool              # на кости висят вершины


@dataclass(frozen=True)
class Garment:
    """Углы треугольников подряд: 3T строк, у каждого до трёх костей"""
    bones: Tuple[Bone, ...]
    position: np.ndarray    # (3T, 3)
    normal: np.ndarray      # (3T, 3)
    uv: np.ndarray          # (3T, 2), V снизу вверх, как в SMD
    bone: np.ndarray        # (3T, 3) номера в bones
    weight: np.ndarray      # (3T, 3), сумма 1
    material: np.ndarray    # (T,) номер в materials
    materials: Tuple[str, ...]
    cdmaterials: Tuple[str, ...]
    skins: Tuple[Tuple[str, ...], ...]     # строки скина: имена материалов по столбцам
    paths: Dict[str, str]                  # {имя материала: оно же с путём, как в MDL}

    def row(self, index: int) -> Dict[str, str]:
        """{материал меша: чем его рисует строка скина}"""
        if not self.skins:
            return {}
        shown = self.skins[index] if 0 <= index < len(self.skins) else self.skins[0]
        return dict(zip(self.skins[0], shown))


def bones(mdl: bytes) -> Tuple[Bone, ...]:
    count, at = struct.unpack_from("<ii", mdl, 156)
    out: List[Bone] = []
    for i in range(count):
        p = at + i * _BONE
        start = p + struct.unpack_from("<i", mdl, p)[0]
        name = mdl[start:mdl.index(b"\0", start)].decode("ascii", "replace")
        inverse = np.eye(4)
        inverse[:3] = np.array(struct.unpack_from("<12f", mdl, p + 96)).reshape(3, 4)
        flags = struct.unpack_from("<i", mdl, p + 160)[0]
        out.append(Bone(name, struct.unpack_from("<i", mdl, p + 4)[0],
                        np.linalg.inv(inverse), bool(flags & _USED_BY_VERTEX)))
    return tuple(out)


def read(reader, mdl_path: str, variant: int = 0) -> Garment:
    """`variant` - вариант частей тела с выбором по классу (эмблема на значке)"""
    from src.services import mdl_mesh, qc_skin_parser

    base = mdl_path[:-4] if mdl_path.lower().endswith(".mdl") else mdl_path
    mdl, vvd = reader.read(base + ".mdl"), reader.read(base + ".vvd")
    vtx = next((d for ext in (".dx90.vtx", ".dx80.vtx", ".sw.vtx") if (d := reader.read(base + ext))), None)
    if not (mdl and vvd and vtx):
        raise GarmentError("Модель предмета не найдена в игре")
    meshes = mdl_mesh.read_meshes(mdl, vvd, vtx)
    count: Dict[int, int] = {}
    for m in meshes:
        count[m.bodypart] = count.get(m.bodypart, 0) + 1
    tris = [t for m in meshes if m.model == (variant if variant < count[m.bodypart] else 0) for t in m.tris]
    full, cds = mdl_mesh.materials(mdl)
    names = [n.rsplit("/", 1)[-1] for n in full]
    order = {name: i for i, name in enumerate(dict.fromkeys(t.material for t in tris))}
    verts = [v for t in tris for v in t.verts]
    link = np.zeros((len(verts), 3), int)
    weight = np.zeros((len(verts), 3))
    for i, (_p, _n, _uv, links) in enumerate(verts):
        for k, (b, w) in enumerate(links[:3]):
            link[i, k], weight[i, k] = b, w
    weight /= np.maximum(weight.sum(1, keepdims=True), 1e-9)
    return Garment(
        bones=bones(mdl),
        position=np.array([v[0] for v in verts], float).reshape(-1, 3),
        normal=np.array([v[1] for v in verts], float).reshape(-1, 3),
        uv=np.array([v[2] for v in verts], float).reshape(-1, 2),
        bone=link, weight=weight,
        material=np.array([order[t.material] for t in tris], int),
        materials=tuple(order),
        cdmaterials=tuple(qc_skin_parser.resolve_cdmaterials(cds)),
        skins=mdl_mesh.skins(mdl, names),
        paths=dict(zip(names, full)))
