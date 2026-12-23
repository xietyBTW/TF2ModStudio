"""Чтение glTF и GLB в Mesh. Ошибки файла - MeshImportError"""

from __future__ import annotations

import base64
import json
import os
import struct
import tempfile
from typing import Dict, List, Optional
from urllib.parse import unquote

import numpy as np

from src.services import smd_pose
from src.services.mesh_import_service import (
    COLS, Mesh, MeshImportError, assemble, beside, material_name)
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

# glTF: componentType -> numpy dtype
_DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16,
                5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_TYPE_SIZE = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4,
                   'MAT4': 16, 'MAT3': 9, 'MAT2': 4}
_MIME_EXT = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp'}
_BROKEN = 'glTF повреждён или использует расширение, которое не поддерживается ({})'


def load(path: str) -> Mesh:
    with open(path, 'rb') as f:
        data = f.read()
    base_dir = os.path.dirname(path)
    buffers: List[bytes] = []
    if data[:4] == b'glTF':
        # GLB: заголовок 12 байт, дальше чанки (длина, тип, данные)
        _, _, total = struct.unpack_from('<III', data, 0)
        pos, doc, bin_chunk = 12, None, b''
        while pos + 8 <= min(total, len(data)):
            length, kind = struct.unpack_from('<II', data, pos)
            chunk = data[pos + 8:pos + 8 + length]
            if kind == 0x4E4F534A:
                doc = json.loads(chunk.decode('utf-8'))
            elif kind == 0x004E4942:
                bin_chunk = chunk
            pos += 8 + length
        if doc is None:
            raise MeshImportError('GLB без JSON-описания')
        for i, b in enumerate(doc.get('buffers') or []):
            buffers.append(_buffer(b, base_dir, bin_chunk if i == 0 else None))
    else:
        try:
            doc = json.loads(data.decode('utf-8'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise MeshImportError(f'glTF не разобран: {exc}')
        for b in doc.get('buffers') or []:
            buffers.append(_buffer(b, base_dir, None))

    def view_bytes(view_idx: int, offset: int = 0, length: Optional[int] = None) -> bytes:
        view = doc['bufferViews'][view_idx]
        buf = buffers[view['buffer']]
        start = view.get('byteOffset', 0) + offset
        span = view['byteLength'] - offset if length is None else length
        return buf[start:start + span]

    def accessor(idx: int) -> np.ndarray:
        acc = doc['accessors'][idx]
        dtype = np.dtype(_DTYPES[acc['componentType']]).newbyteorder('<')
        width = _TYPE_SIZE[acc['type']]
        count = acc['count']
        if 'bufferView' not in acc:       # сжатие Draco: вершины не здесь
            raise MeshImportError(_BROKEN.format('accessor'))
        view = doc['bufferViews'][acc['bufferView']]
        row = dtype.itemsize * width
        stride = view.get('byteStride') or row
        raw = view_bytes(acc['bufferView'], acc.get('byteOffset', 0), stride * (count - 1) + row)
        if stride < row or len(raw) < stride * (count - 1) + row:
            raise MeshImportError(_BROKEN.format('buffer'))
        if stride == row:
            vals = np.frombuffer(raw, dtype=dtype, count=count * width).reshape(count, width)
        else:
            vals = np.lib.stride_tricks.as_strided(
                np.frombuffer(raw, dtype=np.uint8), shape=(count, row), strides=(stride, 1)
            ).copy().view(dtype).reshape(count, width)
        out = vals.astype(np.float32)
        if acc.get('normalized') and dtype.kind in 'iu':
            out = np.maximum(out / np.iinfo(dtype).max, -1.0)
        return out

    materials = doc.get('materials') or []
    has_uv = [False]
    # Один материал может прийти из нескольких примитивов: сливаем в одну
    # группу по имени, чтобы studiomdl не получил дубли
    pending: Dict[str, List[np.ndarray]] = {}
    pending_skin: Dict[str, List[np.ndarray]] = {}
    order: List[str] = []

    # Кости: все суставы всех скинов, по имени узла. Номер в `bones` -
    # общий для модели, у примитива JOINTS_0 нумерует суставы своего скина
    nodes = doc.get('nodes') or []
    bones: List[str] = []
    bone_of_node: Dict[int, int] = {}
    for sk in doc.get('skins') or []:
        for j in sk.get('joints') or []:
            if j not in bone_of_node and j < len(nodes):
                bone_of_node[j] = len(bones)
                bones.append(nodes[j].get('name') or f'bone_{j}')
    any_skin = bool(bones)

    def skin_rows(prim: dict, node: dict, idx: np.ndarray,
                  bone_parent: Optional[int]) -> np.ndarray:
        """(3T, 8): 4 номера костей + 4 веса на угол"""
        attrs = prim.get('attributes') or {}
        rows = np.zeros((len(idx), 8), np.float32)
        if 'skin' in node and 'JOINTS_0' in attrs and 'WEIGHTS_0' in attrs:
            joints = doc['skins'][node['skin']].get('joints') or []
            lut = np.array([bone_of_node.get(j, 0) for j in joints] or [0], np.float32)
            jn = np.clip(accessor(attrs['JOINTS_0'])[:, :4].astype(np.int64), 0, len(lut) - 1)
            wt = accessor(attrs['WEIGHTS_0'])[:, :4]
            total = wt.sum(axis=1, keepdims=True)
            wt = wt / np.where(total == 0, 1.0, total)
            rows[:, :4] = lut[jn][idx]
            rows[:, 4:] = wt[idx]
        else:
            # Меш без скина, но под костью (в Blender - «parent to bone»):
            # целиком на неё, без кости - на первую, дальше её пересадит хват
            rows[:, 0] = bone_parent if bone_parent is not None else 0
            rows[:, 4] = 1.0
        return rows

    seen: set = set()

    def visit(node_idx: int, parent: np.ndarray, bone_parent: Optional[int]) -> None:
        if node_idx in seen:      # родитель у узла один, иначе обход не кончится
            raise MeshImportError(_BROKEN.format(f'node {node_idx}'))
        seen.add(node_idx)
        node = doc['nodes'][node_idx]
        world = parent @ _node_matrix(node)
        rot = world[:3, :3]
        if node_idx in bone_of_node:
            bone_parent = bone_of_node[node_idx]
        if 'mesh' in node:
            for prim in doc['meshes'][node['mesh']].get('primitives') or []:
                if prim.get('mode', 4) != 4:
                    continue                 # линии/точки/полосы - не наш случай
                attrs = prim.get('attributes') or {}
                if 'POSITION' not in attrs:
                    continue
                if 'skin' in node:
                    # По спецификации glTF скиннутый меш лежит в пространстве
                    # скелета, трансформ его узла не применяется
                    world = np.eye(4)
                    rot = world[:3, :3]
                pos = accessor(attrs['POSITION'])[:, :3] @ rot.T + world[:3, 3]
                nrm = None
                if 'NORMAL' in attrs:
                    nrm = accessor(attrs['NORMAL'])[:, :3] @ np.linalg.inv(rot).T
                    length = np.linalg.norm(nrm, axis=1, keepdims=True)
                    nrm = nrm / np.where(length == 0, 1.0, length)
                uv = None
                if 'TEXCOORD_0' in attrs:
                    uv = accessor(attrs['TEXCOORD_0'])[:, :2].copy()
                    uv[:, 1] = 1.0 - uv[:, 1]        # glTF сверху вниз, SMD снизу вверх
                    has_uv[0] = True
                if 'indices' in prim:
                    idx = accessor(prim['indices'])[:, 0].astype(np.int64)
                else:
                    idx = np.arange(len(pos))
                idx = idx[:len(idx) - len(idx) % 3]
                if (idx >= len(pos)).any():
                    raise MeshImportError(_BROKEN.format('index out of range'))
                mi = prim.get('material')
                raw_name = (materials[mi].get('name') if mi is not None
                            and mi < len(materials) else '') or f'material_{mi or 0}'
                material = material_name(raw_name, (mi or 0) + 1)
                if material not in pending:
                    pending[material] = []
                    order.append(material)
                pending[material].append(assemble(
                    pos[idx].astype(np.float32),
                    None if nrm is None else nrm[idx].astype(np.float32),
                    None if uv is None else uv[idx]))
                if any_skin:
                    pending_skin.setdefault(material, []).append(
                        skin_rows(prim, node, idx, bone_parent))
        for child in node.get('children') or []:
            visit(child, world, bone_parent)

    scene_idx = doc.get('scene', 0)
    scenes = doc.get('scenes') or []
    roots = (scenes[scene_idx].get('nodes') if scene_idx < len(scenes)
             else sorted(set(range(len(nodes)))
                         - {c for n in nodes for c in n.get('children') or []}))
    try:
        for r in roots or []:
            visit(r, np.eye(4), None)
    except (KeyError, IndexError, ValueError, struct.error) as exc:
        raise MeshImportError(_BROKEN.format(exc))

    chunks, skins, groups, first = [], [], [], 0
    for material in order:
        block = np.vstack(pending[material])
        chunks.append(block)
        if any_skin:
            skins.append(np.vstack(pending_skin[material]))
        count = len(block) // 3
        groups.append((material, first, count))
        first += count
    mesh = Mesh(corners=np.vstack(chunks) if chunks else np.zeros((0, COLS), np.float32),
                groups=groups, has_uv=has_uv[0], bones=bones,
                skin=np.vstack(skins) if skins else None)
    mesh.textures = _textures(doc, base_dir, view_bytes, materials, set(order))
    return mesh


def _textures(doc: dict, base_dir: str, view_bytes, materials: list,
                   wanted: set) -> Dict[str, str]:
    """baseColorTexture каждого материала -> файл картинки (встроенную пишем во
    временный файл: приложение кладёт текстуры по пути)"""
    out: Dict[str, str] = {}
    images = doc.get('images') or []
    textures = doc.get('textures') or []
    tmp = None
    for mi, mat in enumerate(materials):
        name = material_name(mat.get('name') or f'material_{mi}', mi + 1)
        if name not in wanted or name in out:
            continue
        tex = ((mat.get('pbrMetallicRoughness') or {}).get('baseColorTexture') or {}).get('index')
        if tex is None or tex >= len(textures):
            continue
        src = textures[tex].get('source')
        if src is None or src >= len(images):
            continue
        img = images[src]
        try:
            if img.get('uri', '').startswith('data:'):
                header, payload = img['uri'].split(',', 1)
                ext = _MIME_EXT.get(header[5:].split(';')[0], '.png')
                tmp = tmp or tempfile.mkdtemp(prefix='tf2_mesh_tex_')
                path = os.path.join(tmp, f'{name}{ext}')
                with open(path, 'wb') as f:
                    f.write(base64.b64decode(payload))
            elif img.get('uri'):
                path = beside(base_dir, unquote(img['uri']))
                if not os.path.isfile(path):
                    continue
            elif 'bufferView' in img:
                ext = _MIME_EXT.get(img.get('mimeType', ''), '.png')
                tmp = tmp or tempfile.mkdtemp(prefix='tf2_mesh_tex_')
                path = os.path.join(tmp, f'{name}{ext}')
                with open(path, 'wb') as f:
                    f.write(view_bytes(img['bufferView']))
            else:
                continue
        except (OSError, ValueError, KeyError, IndexError) as exc:
            logger.debug(f"текстура glTF не извлечена ({name}): {exc}")
            continue
        out[name] = path
    return out


def _buffer(desc: dict, base_dir: str, glb_bin: Optional[bytes]) -> bytes:
    uri = desc.get('uri')
    if not uri:
        if glb_bin is None:
            raise MeshImportError('glTF ссылается на буфер, которого нет в файле')
        return glb_bin
    if uri.startswith('data:'):
        return base64.b64decode(uri.split(',', 1)[1])
    full = beside(base_dir, unquote(uri))
    if not os.path.isfile(full):
        raise MeshImportError(
            f'Рядом с glTF нет файла {uri} - сохраните модель как GLB (один файл)')
    with open(full, 'rb') as f:
        return f.read()


def _node_matrix(node: dict) -> np.ndarray:
    if 'matrix' in node:
        return np.array(node['matrix'], np.float64).reshape(4, 4).T   # column-major
    m = np.eye(4)
    m[:3, :3] = (smd_pose.quat_matrix(node.get('rotation', [0, 0, 0, 1]))
                 * np.array(node.get('scale', [1, 1, 1]), np.float64)[None, :])
    m[:3, 3] = node.get('translation', [0, 0, 0])
    return m
