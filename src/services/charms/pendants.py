"""Подвеска-модель: игровой предмет или свой файл вместо кубика

Источник пишется строкой: `game:<путь MDL в VPK>`, `weapon:<режим оружия>`
(модель ищется как у превью), `own:<id>` - запись «Моих брелков» (library.py)
или `file:<путь на диске>` - так писали работы до библиотеки.
Геометрия приводится к одному виду: верх модели в нуле, висит вдоль +Z (так
смотрит кость брелка), самая большая полуось равна 1 - Rig растягивает её до
размера брелка. Треугольников не больше `detail`: шапка на пять тысяч
треугольников на кольце ножа - лишний вес, и упрощение то же, что у своей
модели оружия (meshoptimizer)

Материалы - что нужно сборке и превью: у игрового предмета VMT игры (сборка
кладёт копию, текстуры остаются игровыми), у своего файла картинка (сборка
делает из неё VTF)
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.services import mesh_import_service as mi
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

DETAIL_RANGE = (100, 5000)
FILE_EXTENSIONS = (".obj", ".glb", ".gltf", ".smd")

#: Модель Z-вверх (Source, SMD) и Y-вверх (OBJ/GLB после импорта) -> верх в -Z.
#: Повороты, а не отражения: обход треугольников остаётся прежним
_Z_UP = np.diag([1.0, -1.0, -1.0])
_Y_UP = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])


class PendantError(ValueError):
    """Модель подвески не прочитана. Текст - человеку"""


@dataclass(frozen=True)
class Material:
    vmt: str = ""            # текст VMT игры
    image: str = ""          # своя картинка
    preview: str = ""        # картинка для превью
    blue: str = ""           # VMT синей команды, пусто - у команд он один
    blue_preview: str = ""
    paintable: bool = False  # предмет красят банкой


@dataclass(frozen=True)
class Pendant:
    corners: np.ndarray                                   # (3T, 8): позиция, нормаль, UV
    groups: Tuple[Tuple[str, int, int], ...]              # (материал, первый, сколько)
    materials: Dict[str, Material] = field(default_factory=dict)


_raw: Dict[tuple, tuple] = {}          # (источник, mtime, краска) -> (Mesh, материалы, оси)
_cache: Dict[tuple, Pendant] = {}
# ponytail: один замок на все загрузки - превью и призрак не пишут одни и те же
# картинки разом; загрузка долей секунды, своя блокировка на ключ, если станет тесно
_lock = threading.Lock()


def load(source: str, detail: int, misc_vpk: str = "", textures_vpk: str = "",
         out_dir: str = "", tf2_root: str = "", paint: Sequence[str] = ()) -> Pendant:
    """Подвеска из источника, уже приведённая и упрощённая. Ошибки - PendantError"""
    kind, _, ref = (source or "").partition(":")
    stamp = (source, _stamp(kind, ref), tuple(paint))
    with _lock:
        hit = _cache.get((*stamp, int(detail)))
        if hit is not None:
            return hit
        try:
            raw = _raw.get(stamp) or _read(kind, ref, misc_vpk, textures_vpk,
                                           _own_dir(out_dir, source + "|".join(paint)), tf2_root, paint)
            mesh, materials, up = raw
            if mesh.triangle_count > detail:
                mesh = mi.simplify(mesh, int(detail))
        except PendantError:
            raise
        except Exception as e:  # noqa: BLE001 - битая модель не должна ронять сборку и превью
            logger.exception(f"[брелки] подвеска {source}")
            raise PendantError("Модель брелка не прочитана") from e
        if len(_cache) > 32:
            _cache.clear()
            _raw.clear()
        _raw[stamp] = raw
        pendant = Pendant(normalize(mesh.corners, up), tuple(mesh.groups), materials)
        _cache[(*stamp, int(detail))] = pendant
        return pendant


def _own_dir(out_dir: str, source: str) -> str:
    """Своя папка картинок у каждого источника: у разных предметов бывает
    одинаковое имя материала, и картинки перезаписывали бы друг друга"""
    import hashlib

    return os.path.join(out_dir, hashlib.sha1(source.lower().encode("utf-8")).hexdigest()[:12])


def _read(kind: str, ref: str, misc_vpk: str, textures_vpk: str, out_dir: str, tf2_root: str,
          paint: Sequence[str]):
    if kind == "weapon":
        kind, ref = "game", _weapon_mdl(ref, misc_vpk, tf2_root)
    if kind == "game":
        return _game(ref, misc_vpk, textures_vpk, out_dir, paint)
    if kind == "own":
        from src.services.charms import library
        return library.load(ref)
    if kind == "file":
        return read_file(ref, out_dir)
    raise PendantError("Неизвестный источник модели брелка")


def _stamp(kind: str, ref: str) -> float:
    try:
        return os.path.getmtime(ref) if kind == "file" else 0.0
    except OSError:
        return 0.0


def _weapon_mdl(mode: str, misc_vpk: str, tf2_root: str) -> str:
    from src.domain.preview.model_key import model_key_for
    from src.services import model_locator

    candidates = model_locator.weapon_candidates(mode, model_key_for(mode) or "", tf2_root)
    path, _err = model_locator.first_existing(misc_vpk, candidates)
    if not path:
        raise PendantError("Модель оружия не найдена в игре")
    return path


def _game(mdl_path: str, misc_vpk: str, textures_vpk: str, out_dir: str, paint: Sequence[str]):
    from src.services import mdl_mesh, qc_skin_parser
    from src.services.game_vpk_reader import GameVpkReader
    reader = GameVpkReader([misc_vpk, textures_vpk])
    try:
        base = mdl_path[:-4] if mdl_path.lower().endswith(".mdl") else mdl_path
        mdl, vvd = reader.read(base + ".mdl"), reader.read(base + ".vvd")
        vtx = next((d for ext in (".dx90.vtx", ".dx80.vtx", ".sw.vtx")
                    if (d := reader.read(base + ext))), None)
        if not (mdl and vvd and vtx):
            raise PendantError("Модель предмета не найдена в игре")
        # Модель 0 каждой части тела - то, что видно без переключения bodygroup
        tris = [t for m in mdl_mesh.read_meshes(mdl, vvd, vtx) if m.model == 0 for t in m.tris]
        names, cds = mdl_mesh.materials(mdl)
        cdmaterials = qc_skin_parser.resolve_cdmaterials(cds)
        used = sorted({t.material for t in tris})
        materials = _game_materials(reader, used, names, cdmaterials, mdl_mesh.skins(mdl, names),
                                    out_dir, paint)
    finally:
        reader.close()
    return _mesh([(t.material, t.verts) for t in tris]), materials, _Z_UP


def _game_materials(reader, used, names, cdmaterials, skins, out_dir: str,
                    paint: Sequence[str]) -> Dict[str, Material]:
    """Материалы предмета, красные и синие. Краска вписана в VMT: предмета, на
    который игра надевает банку, у брелка нет"""
    from src.services import item_paint
    from src.services.material_resolver import MaterialResolver
    from src.shared.skin_rows import blue_row

    os.makedirs(out_dir, exist_ok=True)
    game = MaterialResolver(reader, out_dir)
    full = {n.rsplit("/", 1)[-1].lower(): n for n in names}
    blues = dict(zip(skins[0], skins[blue_row(skins, 0)])) if skins else {}
    out: Dict[str, Material] = {}
    for name in used:
        red = full.get(name.lower(), name)
        sides = []
        for mat, color, tag in ((red, paint[0] if paint else "", ""),
                                (blues.get(red) or red, paint[-1] if paint else "", "_blue")):
            found = game.describe(mat, cdmaterials)
            raw = reader.read(found.vmt_path) if found.vmt_path else None
            text = raw.decode("utf-8", "replace") if raw else ""
            look = item_paint.painted(text, color)
            if tag and look == sides[0][0]:
                break
            shown = (game.resolve(mat, cdmaterials) if look == text else
                     MaterialResolver(item_paint.Reader(reader, {f"{name}{tag}": look}), out_dir)
                     .resolve(f"{name}{tag}", []))
            sides.append((look, shown.png_path or "", item_paint.paintable(text)))
        out[name] = Material(vmt=sides[0][0], preview=sides[0][1], paintable=any(s[2] for s in sides),
                             **({"blue": sides[1][0], "blue_preview": sides[1][1]} if sides[1:] else {}))
    return out


def read_file(path: str, out_dir: str):
    """(Mesh, материалы, оси) файла человека, картинки - PNG в out_dir"""
    if not os.path.isfile(path):
        raise PendantError("Файл модели брелка не найден")
    if path.lower().endswith(".smd"):
        return _mesh(_smd_triangles(path)), {}, _Z_UP
    try:
        mesh = mi.load_mesh(path)
    except mi.MeshImportError as e:
        raise PendantError(str(e)) from e
    materials = {}
    for name, f in mesh.textures.items():
        png = _png_copy(f, out_dir, name) if f and os.path.isfile(f) else ""
        if png:
            # Сборке - уже прочитанная копия: исходник могли сдвинуть, а
            # временную папку картинок GLB никто не хранит
            materials[name] = Material(image=png, preview=png)
    return mesh, materials, _Y_UP


def _png_copy(image: str, out_dir: str, material: str) -> str:
    """Своя картинка в PNG рядом с кэшем: браузер не читает TGA, а сервер
    страницы не отдаёт файлы откуда угодно с диска. Не читается - ""
    (подвеска тогда цвета брелка)"""
    import re

    from PIL import Image

    out = os.path.join(out_dir, re.sub(r"[^\w.-]+", "_", material) + ".png")
    os.makedirs(out_dir, exist_ok=True)
    try:
        with Image.open(image) as img:
            img.convert("RGBA").save(out)
    except (OSError, ValueError) as e:
        logger.warning(f"[брелки] картинка {image}: {e}")
        return ""
    return out


def _smd_triangles(path: str) -> List[Tuple[str, list]]:
    """(материал, три вершины (позиция, нормаль, UV)) из секции triangles"""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    try:
        i = next(k for k, line in enumerate(lines) if line.strip() == "triangles") + 1
    except StopIteration:
        raise PendantError("В SMD нет треугольников") from None
    out = []
    while i + 3 < len(lines) and lines[i].strip() != "end":
        try:
            verts = [[float(v) for v in lines[i + k].split()[1:9]] for k in (1, 2, 3)]
            out.append((lines[i].strip(), [(v[0:3], v[3:6], v[6:8]) for v in verts]))
        except (ValueError, IndexError):
            pass
        i += 4
    return out


def _mesh(tris) -> mi.Mesh:
    """Треугольники подряд по материалам - в виде Mesh импорта"""
    by: Dict[str, list] = {}
    for material, verts in tris:
        by.setdefault(material, []).extend(
            [*v[0], *v[1], *v[2]] for v in verts)
    rows, groups, first = [], [], 0
    for material, corners in by.items():
        rows.extend(corners)
        groups.append((material, first, len(corners) // 3))
        first += len(corners) // 3
    if not rows:
        raise PendantError("В модели нет ни одного треугольника")
    return mi.Mesh(corners=np.array(rows, np.float32), groups=groups)


def normalize(corners: np.ndarray, up: np.ndarray) -> np.ndarray:
    out = np.array(corners, np.float64)
    out[:, 0:3] = out[:, 0:3] @ up.T
    out[:, 3:6] = out[:, 3:6] @ up.T
    lo, hi = out[:, 0:3].min(axis=0), out[:, 0:3].max(axis=0)
    out[:, 0:2] -= (lo[:2] + hi[:2]) / 2
    out[:, 2] -= lo[2]                          # верх модели - в точке подвеса
    half = float(np.max(hi - lo)) / 2 or 1.0
    out[:, 0:3] /= half
    return out
