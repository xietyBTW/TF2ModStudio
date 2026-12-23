"""Брелки в модель оружия до компиляции

Кости и треугольники брелков дописываются в главный меш, `$jigglebone` - в
QC, материалы - в свою папку (`models/tf2sg_charms`), как у вшитой гирлянды.
Брелок держится за кость ближайшей к точке вершины модели
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.services import build_notes
from src.services.charms import pendants, physics, pose
from src.services.charms import rig as rig_mod
from src.services.charms.model import Charm, load_all
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

MATERIALS_ROOT = "models\\tf2sg_charms"
_WHITE = "models/player/items/all_class/white"
_MAX_TEXTURE = 1024
_FINISH = {
    "metal": '\t"$phongexponent" "30"\n\t"$phongboost" "3"\n'
             '\t"$rimlight" "1"\n\t"$rimlightexponent" "4"\n\t"$rimlightboost" "1"\n',
    "cord": '\t"$phongexponent" "6"\n\t"$phongboost" "0.3"\n',
}


def bake(ctx, charms_raw, qc_path: str, weapon_key: str, *, tf2_root: str, misc_vpk: str,
         bypass_prefix: str, textures_vpk: str = "") -> int:
    """Вшивает брелки в QC оружия; число брелков, 0 - нечего вшивать"""
    from src.services import decor_bake
    from src.services.model_build_service import ModelBuildService

    charms = [c for c in load_all(charms_raw) if c.visible]
    if not charms:
        return 0
    body = ModelBuildService.extract_main_body_smd(qc_path, weapon_key)
    if not body:
        raise FileNotFoundError(f"в QC {weapon_key} нет меша для брелков")
    from src.services import smd_pose
    ready = prepare(body, charms, weapon_key, tf2_root, misc_vpk, smd_pose.find_pose_smd(qc_path),
                    textures_vpk)
    nodes, worlds, rig = ready.nodes, ready.worlds, ready.rig
    _check_limits(ready)

    Path(body).write_text("".join(_with_rig(ready.lines, nodes, worlds, rig)), encoding="utf-8")
    cd_dir = ModelBuildService.apply_cdmaterials_prefix(MATERIALS_ROOT, bypass_prefix)
    decor_bake.add_to_qc(qc_path, cd_dir, [list(rig.blue), list(rig.blue.values())] if rig.blue else [])
    with open(qc_path, "a", encoding="utf-8") as qc:
        qc.write("\n" + "\n".join(physics.qc_block(name, j) for name, j in rig.jiggles) + "\n")
    ModelBuildService.define_missing_bones(qc_path, body)
    write_materials(Path(ctx.vpkroot_dir), cd_dir, rig.materials)
    write_models(Path(ctx.vpkroot_dir), cd_dir, rig.models)
    logger.info(f"[брелки] {len(charms)} в {weapon_key}: костей {len(rig.bones)}, "
                f"треугольников {len(rig.mesh.triangles)}")
    return len(charms)


def _check_limits(ready: "Prepared") -> None:
    """Сказать до компиляции: отказ studiomdl о пределе человеку не понять"""
    from src.services.charms import check

    s = check.stats(ready)
    if s["bones"] > s["maxBones"]:
        raise ValueError(f"С брелками у модели {s['bones']} костей, а игра принимает "
                         f"{s['maxBones']}. Уберите брелок или укоротите подвес")
    if s["materials"] > s["maxMaterials"]:
        raise ValueError(f"С брелками у модели {s['materials']} материалов, а игра принимает "
                         f"{s['maxMaterials']}. Уберите брелок с большим числом материалов")


@dataclass(frozen=True)
class Prepared:
    """Меш модели и брелки на нём: общее у сборки и превью"""
    lines: List[str]
    nodes: Dict[int, Tuple[str, int]]
    worlds: Dict[int, np.ndarray]
    rig: rig_mod.Rig
    mounts: List[rig_mod.Mount]
    posed: Dict[str, np.ndarray] = field(default_factory=dict)   # кость -> мир в позе idle


def prepare(body: str, charms: Sequence[Charm], weapon_key: str, tf2_root: str,
            misc_vpk: str, pose_smd: Optional[str] = None, textures_vpk: str = "") -> Prepared:
    """Точку брелка щёлкают по модели в позе idle (так её показывает превью),
    а сборка вешает его в bind-позе: точка переводится в bind по кости
    ближайшей вершины"""
    lines = Path(body).read_text(encoding="utf-8", errors="replace").splitlines(True)
    nodes, worlds, vertices = _read_reference(body, lines)
    mats = _pose_mats(body, pose_smd)
    seen = np.array([(m @ np.append(p, 1.0))[:3] if (m := mats.get(b)) is not None else p
                     for p, b in vertices]).reshape(-1, 3)
    downs = pose.fp_downs(weapon_key, tf2_root, misc_vpk)
    mounts, placed = [], []
    for c in charms:
        bone = _nearest_bone(c.anchor, seen, vertices)
        m = mats.get(bone)
        anchor = c.anchor if m is None else tuple((np.linalg.inv(m) @ np.append(c.anchor, 1.0))[:3])
        mounts.append(_mount(bone, nodes, worlds, downs))
        placed.append(replace(c, anchor=anchor))
    posed = {nodes[b][0]: m @ worlds[b] for b, m in mats.items() if b in nodes and b in worlds}
    models = _models(placed, misc_vpk, textures_vpk, tf2_root)
    return Prepared(lines, nodes, worlds, rig_mod.build(placed, mounts, models), mounts, posed)


def _models(charms: Sequence[Charm], misc_vpk: str, textures_vpk: str,
            tf2_root: str) -> Dict[int, object]:
    """Подвески-модели по номеру брелка; не прочиталась - висит кубиком"""
    from src.shared.paths import data_dir

    out = {}
    for i, c in enumerate(charms):
        if c.pendant != "model" or not c.visible:
            continue
        try:
            out[i] = pendants.load(c.model, c.detail, misc_vpk, textures_vpk,
                                   str(data_dir() / "cache" / "charms"), tf2_root, c.paint)
        except pendants.PendantError as e:
            build_notes.warn(f"Модель брелка не прочиталась, вместо неё кубик: {e}")
    return out


def _pose_mats(body: str, pose_smd: Optional[str]) -> Dict[int, np.ndarray]:
    """{кость: 4x4 из bind в позу idle}, пусто - поза совпадает с bind"""
    from src.services import smd_pose

    flat = smd_pose.skinning_matrices(body, pose_smd) if pose_smd else None
    return {b: np.vstack([np.array(m, float).reshape(3, 4), [0, 0, 0, 1]])
            for b, m in (flat or {}).items()}


def write_materials(vpkroot: Path, cd_dir: str, materials: Dict[str, Tuple[str, str]]) -> None:
    out = vpkroot.joinpath("materials", *cd_dir.replace("\\", "/").strip("/").split("/"))
    out.mkdir(parents=True, exist_ok=True)
    for name, (finish, color) in materials.items():
        (out / f"{name}.vmt").write_text(vmt_text(finish, color), encoding="utf-8")


def write_models(vpkroot: Path, cd_dir: str, models: Dict[str, object]) -> None:
    """Материалы подвесок-моделей: VMT игры копией (текстуры остаются
    игровыми), своя картинка - VTF рядом и VMT на него"""
    from PIL import Image

    from src.services.vtf_writer import write_vtf

    rel = cd_dir.replace("\\", "/").strip("/")
    out = vpkroot.joinpath("materials", *rel.split("/"))
    out.mkdir(parents=True, exist_ok=True)
    for name, m in models.items():
        if m.vmt:
            (out / f"{name}.vmt").write_text(m.vmt, encoding="utf-8")
            continue
        base = f"{rel}/{name}"
        try:
            with Image.open(m.image) as img:
                img = img.convert("RGBA")
                img.thumbnail((_MAX_TEXTURE, _MAX_TEXTURE))
                img = img.resize((_pow2(img.width), _pow2(img.height)))
                alpha = img.getextrema()[3][0] < 255
                write_vtf(img, out / f"{name}.vtf", "DXT5" if alpha else "DXT1")
        except Exception as e:  # noqa: BLE001 - без картинки брелок белый, мод собирается
            build_notes.warn(f"Картинка брелка не прочиталась, он будет белым: {e}")
            base = _WHITE
        (out / f"{name}.vmt").write_text(vmt_text("metal", "#ffffff", base), encoding="utf-8")


def _pow2(n: int) -> int:
    return 1 << max(2, round(math.log2(max(n, 4))))


def vmt_text(finish: str, color: str, base: str = _WHITE) -> str:
    rgb = " ".join(f"{int(color[i:i + 2], 16) / 255:.3f}" for i in (1, 3, 5))
    return ('"VertexLitGeneric"\n{\n'
            f'\t"$basetexture" "{base}"\n\t"$color2" "[{rgb}]"\n'
            '\t"$bumpmap" "models/player/shared/shared_normal"\n'
            '\t"$lightwarptexture" "models/lightwarps/weapon_lightwarp"\n'
            '\t"$phong" "1"\n\t"$phongfresnelranges" "[.3 1 8]"\n'
            f'{_FINISH.get(finish, _FINISH["metal"])}}}\n')


def _read_reference(path: str, lines: List[str]):
    """Узлы {номер: (имя, родитель)}, мировые 4x4 покоя и вершины (точка, кость)"""
    from src.services import smd_pose

    nodes = smd_pose.parse_node_table(path)
    flat = smd_pose.world_matrices({b: p for b, (_n, p) in nodes.items()},
                                   smd_pose.parse_frame(path, 0))
    worlds = {b: np.vstack([np.array(m, float).reshape(3, 4), [0, 0, 0, 1]])
              for b, m in flat.items()}
    vertices = []
    start = _index(lines, "triangles")
    for line in lines[start + 1:] if start >= 0 else ():
        parts = line.split()
        if len(parts) < 12:
            continue
        try:
            pos = np.array([float(v) for v in parts[1:4]])
            links = [(int(parts[10 + 2 * k]), float(parts[11 + 2 * k]))
                     for k in range(int(parts[9]))]
        except (ValueError, IndexError):
            continue
        bone = max(links, key=lambda bw: bw[1])[0] if links else int(parts[0])
        vertices.append((pos, bone))
    return nodes, worlds, vertices


def _nearest_bone(anchor: Sequence[float], seen, vertices) -> int:
    if not vertices:
        return 0
    k = int(np.argmin(((seen - np.asarray(anchor, float)) ** 2).sum(axis=1)))
    return vertices[k][1]


def _mount(bone: int, nodes, worlds, downs) -> rig_mod.Mount:
    held = _held_bone(bone, nodes, downs or {})
    if held is not None and held in worlds:
        rest, every = downs[nodes[held][0].lower()]
        turn = worlds[held][:3, :3]
        every = every @ turn.T
        rotation = pose.hang_rotation(turn @ rest, every)
    else:
        every, rotation = None, pose.hang_rotation(pose.WORLD_DOWN)
    return rig_mod.Mount(nodes[bone][0] if bone in nodes else nodes[min(nodes)][0], rotation, every)


def _held_bone(bone: int, nodes, downs) -> Optional[int]:
    """Кость, по которой известно, как модель повёрнута в руках: сама кость
    брелка или ближайший её предок из анимаций, иначе weapon_bone"""
    b = bone
    while b in nodes:
        if nodes[b][0].lower() in downs:
            return b
        b = nodes[b][1]
    weapon = next((k for k, (name, _p) in nodes.items() if name.lower() == "weapon_bone"), None)
    return weapon if "weapon_bone" in downs else None


def _with_rig(lines: List[str], nodes, worlds, rig: rig_mod.Rig) -> List[str]:
    ids = {name: b for b, (name, _p) in nodes.items()}
    world_of: Dict[str, np.ndarray] = {name: worlds[b] for name, b in ids.items() if b in worlds}
    node_lines, skel_lines = [], []
    for bone in rig.bones:
        ids[bone.name] = max(ids.values()) + 1
        world_of[bone.name] = bone.world
        local = np.linalg.inv(world_of[bone.parent]) @ bone.world
        rx, ry, rz = _euler(local[:3, :3])
        node_lines.append(f'  {ids[bone.name]} "{bone.name}" {ids[bone.parent]}\n')
        skel_lines.append(f"    {ids[bone.name]} {local[0, 3]:.6f} {local[1, 3]:.6f} "
                          f"{local[2, 3]:.6f} {rx:.6f} {ry:.6f} {rz:.6f}\n")
    tri_lines = []
    for material, verts in rig.mesh.triangles:
        tri_lines.append(material + "\n")
        for p, n, uv, links in verts:
            lk = " ".join(f"{ids[b]} {w:.6f}" for b, w in links)
            tri_lines.append(f"  {ids[links[0][0]]} {p[0]:.6f} {p[1]:.6f} {p[2]:.6f} "
                             f"{n[0]:.6f} {n[1]:.6f} {n[2]:.6f} {uv[0]:.6f} {uv[1]:.6f} "
                             f"{len(links)} {lk}\n")

    out = list(lines)
    tri_start = _index(out, "triangles")
    if tri_start >= 0:
        end = max(i for i, line in enumerate(out) if line.strip() == "end")
        out[end:end] = tri_lines
    else:
        out += ["triangles\n", *tri_lines, "end\n"]
    skel = _index(out, "skeleton")
    time0 = next(i for i in range(skel + 1, len(out)) if out[i].strip().lower().startswith("time"))
    out[time0 + 1:time0 + 1] = skel_lines
    node_end = next(i for i in range(_index(out, "nodes") + 1, len(out)) if out[i].strip() == "end")
    out[node_end:node_end] = node_lines
    return out


def _index(lines: List[str], name: str) -> int:
    return next((i for i, line in enumerate(lines) if line.strip() == name), -1)


def _euler(rot: np.ndarray) -> Tuple[float, float, float]:
    """Углы SMD (X, Y, Z) для R = Rz * Ry * Rx"""
    b = math.asin(max(-1.0, min(1.0, -rot[2][0])))
    if abs(math.cos(b)) > 1e-6:
        return math.atan2(rot[2][1], rot[2][2]), b, math.atan2(rot[1][0], rot[0][0])
    return 0.0, b, math.atan2(-rot[0][1], rot[1][1])
