"""
Конвертер SMD (Valve Model Data) -> OBJ для 3D Preview

SMD - текстовый формат Source Engine для хранения 3D-геометрии.
OBJ - универсальный текстовый формат, читаемый Three.js

Формат вершины SMD:
    parent_bone  x y z  nx ny nz  u v  [links...]

UV:
    Source Engine SMD хранит UV в OpenGL convention (v=0 снизу) - флип НЕ нужен.
    Three.js TextureLoader по умолчанию делает flipY сам - ещё один флип сломает UV

Система координат:
    Оружия (Z-up): правая система, Z-up (x=вправо, y=вперёд, z=вверх)
    Персонажи (Y-up): SMD уже в Y-up - $upaxis Y в QC, Crowbar экспортирует как есть.
    Three.js OBJ: правая система, Y-up (x=вправо, y=вверх, z=к зрителю)

    Конвертация Z-up -> Y-up: (x, y, z) -> (x, z, -y)   [оружия]
    Конвертация Y-up -> Y-up: (x, y, z) -> (x, y, -z)   [персонажи, зеркало Z для
                                                          корректной ориентации]
"""

import base64
import hashlib
import json
import os
import tempfile
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from src.services import preview_disk_cache, smd_mesh
from src.services.part_materials import SOURCES_PREFIX
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class MeshPart:
    """Один меш сцены со своей позой

    Обычная модель - это одна часть. Вьюмодель - две (руки и оружие): скелеты
    разные, матрицы скиннинга считаются отдельно (см. viewmodel_pose), а сцена
    и оси общие
    """

    smd_path: str
    #: Бодигруппы и прочие части, разделяющие скелет с основным мешем
    extra_smd_paths: Sequence[str] = ()
    #: {кость: матрица} - готовые матрицы скиннинга. None - меш как есть
    skinning: Optional[dict] = None
    #: Если задан - оставить только эти материалы
    include_mats: Optional[set] = None
    #: Приставка к именам материалов части: так вьювер отличает призрак
    #: оригинала (`ghost:`) от самой модели, даже если имена совпали
    material_prefix: str = ''
    #: Какие из extra_smd_paths - «поздние» детали (снаряд в оружии): их
    #: треугольники помечаются в OBJ строкой LATE_PREFIX, и части модели
    #: нумеруют их куски после кусков основной модели (mesh_parts_service)
    late_smd_paths: Sequence[str] = ()


#: Строка шапки OBJ: с какого номера треугольника материала начинаются
#: «поздние» детали (`мат=номер|…`)
LATE_PREFIX = '# Late:'
#: Строки в конце OBJ: точки материала из SMD до позы, float32 в base64. По
#: ним игра кладёт маску блеска (sheen_shape), а в `v` они уже сдвинуты
REST_PREFIX = '# Rest:'

#: Последние готовые OBJ: {ключ входа: (OBJ, MTL, материалы)}. Каталог щёлкают
#: туда-обратно, а разбор SMD и запись OBJ - 0,4 с на модель, вход тот же -
#: те же файлы. Только в памяти: по паре мегабайт на модель
_recent: "OrderedDict[bytes, Tuple[bytes, bytes, Tuple[str, ...]]]" = OrderedDict()
_RECENT_MAX = 8
_recent_lock = threading.Lock()


def _convert_key(parts: Sequence[MeshPart], obj_path: str, source_zup: bool,
                 keep_source_axes: bool) -> Optional[bytes]:
    """Отпечаток всего, от чего зависит OBJ; None - запоминать нельзя"""
    items = []
    for part in parts:
        stamps = []
        for path in (part.smd_path, *part.extra_smd_paths):
            try:
                st = os.stat(path)
            except OSError:
                return None
            stamps.append((path, st.st_mtime_ns, st.st_size))
        skinning = sorted(part.skinning.items()) if part.skinning else None
        items.append((stamps, tuple(part.late_smd_paths),
                      sorted(part.include_mats) if part.include_mats is not None else None,
                      part.material_prefix, skinning))
    # Имя файла входит в OBJ ссылкой на MTL. REST_PREFIX - версия записи: OBJ
    # без этих строк из запаса на диске не годятся
    raw = repr((REST_PREFIX, items, os.path.basename(obj_path), source_zup, keep_source_axes))
    return hashlib.blake2b(raw.encode('utf-8'), digest_size=16).digest()


def _keep_recent(key: bytes, made: Tuple[bytes, bytes, Tuple[str, ...]]) -> None:
    with _recent_lock:
        _recent[key] = made
        while len(_recent) > _RECENT_MAX:
            _recent.popitem(last=False)


def _keeps_on_disk(parts: Sequence[MeshPart]) -> bool:
    """
    Класть ли OBJ в запас на диске (preview_disk_cache)

    Только модели из постоянных папок. У своей модели и у копии с подменой
    деталей путь временный и больше не повторится: запись легла бы зря
    """
    temp = os.path.normcase(os.path.abspath(tempfile.gettempdir())) + os.sep
    return not any(
        os.path.normcase(os.path.abspath(path)).startswith(temp)
        for part in parts for path in (part.smd_path, *part.extra_smd_paths))


def _to_blob(made: Tuple[bytes, bytes, Tuple[str, ...]]) -> bytes:
    """OBJ, MTL и материалы одной записью: строка-заголовок и оба файла подряд"""
    obj_bytes, mtl_bytes, names = made
    head = json.dumps({"names": list(names), "obj": len(obj_bytes),
                       "mtl": len(mtl_bytes)})
    return head.encode("ascii") + b"\n" + obj_bytes + mtl_bytes


def _from_blob(blob: Optional[bytes]) -> Optional[Tuple[bytes, bytes, Tuple[str, ...]]]:
    """Запись обратно; None, если её нет или она не сходится с заголовком"""
    if not blob:
        return None
    head, sep, body = blob.partition(b"\n")
    try:
        info = json.loads(head)
        names = tuple(str(name) for name in info["names"])
        obj_size, mtl_size = int(info["obj"]), int(info["mtl"])
    except (ValueError, KeyError, TypeError):
        return None
    if not sep or obj_size <= 0 or mtl_size < 0 or len(body) != obj_size + mtl_size:
        return None
    return body[:obj_size], body[obj_size:], names


def _mtl_text(names: Sequence[str]) -> str:
    return "".join(
        f"newmtl {mat}\nKa 1.0 1.0 1.0\nKd 1.0 1.0 1.0\nKs 0.1 0.1 0.1\nNs 32.0\n"
        f"map_Kd {f'{mat}.png' if len(names) > 1 else 'texture.png'}\n\n" for mat in names)


def _source_files(parts: Sequence[MeshPart]) -> List[str]:
    """Все SMD по порядку, с бодигруппами: номер треугольника в OBJ ведёт к
    треугольнику в них - по нему сборка делает часть своим материалом
    (part_materials.SOURCES_PREFIX)"""
    files = []
    for p in parts:
        # Призрак оригинала - ориентир подгонки, не часть модели: его
        # файл в источники не идёт, иначе сборка искала бы его в моде
        if p.material_prefix:
            continue
        home = os.path.dirname(os.path.abspath(p.smd_path))
        for path in (p.smd_path, *p.extra_smd_paths):
            if path != p.smd_path and not os.path.exists(path):
                continue
            # SMD чужой модели - пушка-носитель праздничного оружия:
            # она в конце OBJ и в сборку этой модели не входит. Номера
            # своих треугольников она не сдвигает, источником не числим
            if os.path.dirname(os.path.abspath(path)) != home:
                break
            files.append(os.path.basename(path))
    return files


#: Оси Three.js из осей SMD: какой столбец и с каким знаком. Оружие и руки
#: лежат Z вверх, персонажи ($upaxis Y) уже Y вверх, у них зеркалится Z, чтобы
#: персонаж смотрел на зрителя. Превью частиц остаётся в осях Source
_AXES = {"source": ((0, 1, 2), (1, 1, 1)),
         "zup": ((0, 2, 1), (1, 1, -1)),
         "yup": ((0, 1, 2), (1, 1, -1))}


def _obj_blocks(mesh: Dict[str, smd_mesh.Triangles], axes: str) -> Iterator[str]:
    """Вершины, развёртка, нормали и грани OBJ текстом"""
    whole = smd_mesh.join(list(mesh.values()))
    if axes == "yup":
        # Отражение меняет обход граней: без обратного порядка вершин лицевые
        # смотрели бы внутрь, и вьювер, отсекающий изнанку как игра,
        # выворачивал бы тело. Номера треугольников те же
        whole = whole.take(np.arange(len(whole.pos)).reshape(-1, 3)[:, ::-1].ravel())
    order, signs = _AXES[axes]
    # UV не переворачиваем: Three.js сам делает flipY
    yield _rows("v %.6f %.6f %.6f\n", whole.pos[:, order] * signs) + "\n"
    yield _rows("vt %.6f %.6f\n", whole.uv) + "\n"
    yield _rows("vn %.6f %.6f %.6f\n", whole.nrm[:, order] * signs) + "\n"
    first = 1
    for mat, tris in mesh.items():
        # Вершина, развёртка и нормаль под одним номером
        numbers = np.arange(first, first + len(tris.pos)).repeat(3).reshape(-1, 9)
        first += len(tris.pos)
        yield f"g {mat}\nusemtl {mat}\n"
        yield _rows("f %d/%d/%d %d/%d/%d %d/%d/%d\n", numbers) + "\n"
    for mat, tris in mesh.items():
        if tris.rest is not None and axes == "zup":
            packed = base64.b64encode(tris.rest.astype("<f4").tobytes()).decode("ascii")
            yield f"{REST_PREFIX} {packed} {mat}\n"


def _rows(line: str, values: np.ndarray) -> str:
    # Один большой формат втрое быстрее строки на вершину
    return line * len(values) % tuple(values.ravel().tolist())


class SmdToObjService:
    """Конвертирует SMD файл в OBJ + MTL для Three.js"""

    @staticmethod
    def convert(
        smd_path: str,
        obj_path: str,
        include_mats: Optional[set] = None,
        extra_smd_paths: Optional[list] = None,
        source_zup: bool = True,
        keep_source_axes: bool = False,
        pose_smd_path: Optional[str] = None,
        on_player: bool = False,
        late_smd_paths: Optional[list] = None,
    ) -> Tuple[bool, List[str]]:
        """
        Конвертирует SMD -> OBJ + MTL с поддержкой нескольких материалов

        MTL файл создаётся рядом с OBJ.
        При одном материале - ссылается на «texture.png».
        При нескольких - каждый материал ссылается на «{mat_name}.png»

        Args:
            smd_path:     Путь к входному .smd файлу
            obj_path:     Путь к выходному .obj файлу
            include_mats: Если задан - оставляем только эти материалы.
                          Используется для моделей рук, чтобы исключить костюм
                          и оставить только нужные меши.
            keep_source_axes: True - не трогать оси вообще. Нужно превью
                          частиц: его сцена живёт в координатах Source (Z-up,
                          камера с up=(0,0,1)), и модель обязана попасть в ту же
                          систему, что и контрол-пойнты с частицами.
            source_zup:   True (по умолчанию) - применять конвертацию Z-up->Y-up
                          для оружий и рук. False - для персонажей ($upaxis Y),
                          SMD уже в Y-up и только зеркалим Z для Three.js.
            pose_smd_path: SMD анимации, первый кадр которой задаёт позу. Игра
                          всегда проигрывает последовательность, и reference-меш
                          - не то, что видит игрок: у Мутировавшего молока хлеб
                          в bind-позе торчит из банки. Не задан или поза
                          совпадает с bind - меш остаётся как есть.
            on_player:    Косметика: перенести в позу игрока, как делает
                          bonemerge (см. cosmetic_pose). В MDL шапка лежит как
                          автору было удобно, и без переноса стоит боком.
            late_smd_paths: Какие из extra_smd_paths - снаряд в оружии: части
                          модели нумеруют его куски после основной (LATE_PREFIX)

        Returns:
            (success, material_names) где material_names - список уникальных
            имён материалов в том порядке, в котором они встречаются в SMD
        """
        return SmdToObjService.convert_parts(
            [MeshPart(
                smd_path=smd_path,
                extra_smd_paths=tuple(extra_smd_paths or ()),
                skinning=SmdToObjService._skinning(smd_path, pose_smd_path, on_player),
                include_mats=include_mats,
                late_smd_paths=tuple(late_smd_paths or ()),
            )],
            obj_path,
            source_zup=source_zup,
            keep_source_axes=keep_source_axes,
        )

    @staticmethod
    def convert_parts(
        parts: Sequence["MeshPart"],
        obj_path: str,
        *,
        source_zup: bool = True,
        keep_source_axes: bool = False,
    ) -> Tuple[bool, List[str]]:
        """
        Собирает ОДИН OBJ + MTL из нескольких мешей с разными позами

        Нужно там, где в кадре несколько моделей сразу: вьюмодель - это руки
        класса и оружие, у каждого свой скелет и своя матрица скиннинга, но
        общее пространство и одна сцена

        Оси задаются на всю сцену, а не на часть: части уже приведены в одно
        пространство своими позами, и разная конвертация развалила бы кадр

        Имена материалов у частей обязаны различаться - по ним вьювер потом
        раскладывает текстуры. Совпадение логируется: значит, пользовательская
        текстура ляжет сразу на обе части

        Returns:
            (успех, имена материалов) - в порядке появления, части за частью
        """
        key = _convert_key(parts, obj_path, source_zup, keep_source_axes)
        mtl_path = os.path.splitext(obj_path)[0] + '.mtl'
        with _recent_lock:
            hit = _recent.get(key) if key else None
            if hit:
                _recent.move_to_end(key)
        on_disk = key is not None and _keeps_on_disk(parts)
        if not hit and on_disk:
            hit = _from_blob(preview_disk_cache.get('obj', key))
            if hit:
                _keep_recent(key, hit)
        if hit:
            obj_bytes, mtl_bytes, names = hit
            os.makedirs(os.path.dirname(obj_path) or '.', exist_ok=True)
            with open(obj_path, 'wb') as f:
                f.write(obj_bytes)
            with open(mtl_path, 'wb') as f:
                f.write(mtl_bytes)
            return True, list(names)

        ok, names = SmdToObjService._convert_parts(
            parts, obj_path, source_zup=source_zup, keep_source_axes=keep_source_axes)
        if ok and key:
            with open(obj_path, 'rb') as f:
                obj_bytes = f.read()
            with open(mtl_path, 'rb') as f:
                mtl_bytes = f.read()
            made = (obj_bytes, mtl_bytes, tuple(names))
            _keep_recent(key, made)
            if on_disk:
                preview_disk_cache.put('obj', key, _to_blob(made))
        return ok, names

    @staticmethod
    def _convert_parts(
        parts: Sequence["MeshPart"],
        obj_path: str,
        *,
        source_zup: bool = True,
        keep_source_axes: bool = False,
    ) -> Tuple[bool, List[str]]:
        names = [os.path.basename(p.smd_path) for p in parts]
        try:
            mesh, late_at = SmdToObjService._scene_mesh(parts)
            if not mesh:
                logger.warning(f"SMD→OBJ: нет треугольников ({names})")
                return False, []
            mtl_path = os.path.splitext(obj_path)[0] + ".mtl"
            with open(mtl_path, "w", encoding="utf-8") as f:
                f.write(_mtl_text(list(mesh)))
            with open(obj_path, "w", encoding="utf-8") as f:
                f.write(f"# Converted from {', '.join(names)}\n")
                f.write(f"{SOURCES_PREFIX} {'|'.join(_source_files(parts))}\n")
                if late_at:
                    f.write(f"{LATE_PREFIX} "
                            f"{'|'.join(f'{m}={n}' for m, n in late_at.items())}\n")
                f.write(f"mtllib {os.path.basename(mtl_path)}\n\n")
                axes = "source" if keep_source_axes else "zup" if source_zup else "yup"
                for block in _obj_blocks(mesh, axes):
                    f.write(block)
            logger.info(f"SMD→OBJ: {sum(map(len, mesh.values()))} треугольников, "
                        f"{len(mesh)} матер. → {os.path.basename(obj_path)}")
            return True, list(mesh)
        except Exception as exc:
            logger.error(f"Ошибка SMD→OBJ ({names}): {exc}", exc_info=True)
            return False, []

    @staticmethod
    def _scene_mesh(parts: Sequence["MeshPart"]) -> Tuple[Dict[str, smd_mesh.Triangles], Dict[str, int]]:
        """Все части сцены вместе и {материал: номер первого «позднего» треугольника}"""
        meshes: List[Dict[str, smd_mesh.Triangles]] = []
        sizes: Dict[str, int] = {}
        late_at: Dict[str, int] = {}
        for part in parts:
            mesh, late = SmdToObjService._part_mesh(part)
            for mat, tris in mesh.items():
                if mat in sizes:
                    logger.warning(f"SMD→OBJ: материал '{mat}' есть у нескольких частей "
                                   f"сцены - они получат одну текстуру")
                if mat in late:
                    late_at.setdefault(mat, sizes.get(mat, 0) + late[mat])
                sizes[mat] = sizes.get(mat, 0) + len(tris)
            meshes.append(mesh)
        return smd_mesh.merge(meshes), late_at

    # Внутренние методы

    @staticmethod
    def scan_material_names(smd_paths: Sequence[str]) -> set:
        """
        Имена материалов из SMD без разбора вершин - в 10-30 раз быстрее

        Нужно там, где важен только состав модели: подобрать превью-фильтр или
        понять, какие меши сцены чьи
        """
        result: set = set()
        for path in smd_paths:
            if not path or not os.path.exists(path):
                continue
            try:
                result.update(smd_mesh.triangle_lines(path)[::4])
            except Exception as exc:
                logger.debug(f"SMD: не прочитать материалы {path}: {exc}")
        return result

    @staticmethod
    def _part_mesh(part: "MeshPart") -> Tuple[Dict[str, smd_mesh.Triangles], Dict[str, int]]:
        """Треугольники одной части сцены: меш + бодигруппы, уже в своей позе,
        и {материал: номер первого треугольника «поздних» деталей}"""
        late_paths = {os.path.normcase(os.path.abspath(p)) for p in part.late_smd_paths}
        meshes = [smd_mesh.read(part.smd_path)]
        sizes = {mat: len(tris) for mat, tris in meshes[0].items()}
        late: Dict[str, int] = {}
        # Бодигруппы (доп. геометрия из отдельных SMD) делят скелет с основным
        # мешем, поэтому доливаются ДО применения позы
        for extra in part.extra_smd_paths:
            if not os.path.exists(extra):
                logger.warning(f"SMD→OBJ: extra SMD не найден: {extra}")
                continue
            meshes.append(smd_mesh.read(extra))
            is_late = os.path.normcase(os.path.abspath(extra)) in late_paths
            for mat, tris in meshes[-1].items():
                if is_late:
                    late.setdefault(mat, sizes.get(mat, 0))
                sizes[mat] = sizes.get(mat, 0) + len(tris)

        mesh = smd_mesh.merge(meshes)
        smd_mesh.pose(mesh, part.skinning, os.path.basename(part.smd_path))
        if part.include_mats is not None:
            mesh = {k: v for k, v in mesh.items() if k in part.include_mats}
        prefix = part.material_prefix
        return ({prefix + k: v for k, v in mesh.items()},
                {prefix + k: v for k, v in late.items() if k in mesh})

    @staticmethod
    def _skinning(ref_smd: str, pose_smd: Optional[str],
                  on_player: bool) -> Optional[dict]:
        """Поза анимации, а поверх неё - перенос косметики на игрока"""
        mats = SmdToObjService._pose_matrices(ref_smd, pose_smd)
        if not on_player:
            return mats
        try:
            from src.services import cosmetic_pose
            return cosmetic_pose.on_player(ref_smd, mats)
        except Exception as exc:
            logger.debug(f"SMD→OBJ: на игрока не поставлена: {exc}")
            return mats

    @staticmethod
    def _pose_matrices(ref_smd: str, pose_smd: Optional[str]) -> Optional[dict]:
        """Матрицы скиннинга по SMD анимации той же модели (кости по номерам)"""
        if not pose_smd:
            return None
        try:
            from src.services import smd_pose
            return smd_pose.skinning_matrices(ref_smd, pose_smd)
        except Exception as exc:
            logger.debug(f"SMD→OBJ: поза не посчитана: {exc}")
            return None
