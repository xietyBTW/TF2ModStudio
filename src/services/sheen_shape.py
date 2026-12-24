"""
Исходные точки модели из OBJ превью: по ним игра кладёт маску блеска, а
конструктор узора рисует оружие сбоку под плиткой

Порядок тот же, что у мешей вьювера: три вершины на треугольник, материал
подряд (smd_to_obj_service._obj_blocks)
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple

import numpy as np

from src.services.smd_to_obj_service import REST_PREFIX

_cache: Tuple[Optional[tuple], Dict[str, np.ndarray]] = (None, {})


def points(obj_path: str, fit: Optional[dict] = None) -> Dict[str, np.ndarray]:
    """{меш: точки (n, 3) в осях SMD, до позы}. `fit` - подгонка своей модели:
    в игру она уходит уже запечённой, а в кадре её крутит вьювер"""
    global _cache
    try:
        st = os.stat(obj_path)
    except OSError:
        return {}
    key = (obj_path, st.st_mtime_ns, st.st_size, repr(fit))
    if _cache[0] == key:
        return _cache[1]
    made = _read(obj_path)
    if fit:
        from src.services.mesh_import_service import Fit
        f = Fit.from_dict(fit)
        turn = np.asarray(f.matrix(), np.float32).T * np.float32(f.scale)
        made = {name: pos @ turn + np.float32(f.offset) for name, pos in made.items()}
    _cache = key, made
    return made


def _read(obj_path: str) -> Dict[str, np.ndarray]:
    rows, faces, rest, mesh = [], {}, {}, ''
    with open(obj_path, encoding='utf-8', errors='replace') as f:
        for line in f:
            if line.startswith('v '):
                rows.append(line)
            elif line.startswith('f '):
                faces[mesh] = faces.get(mesh, 0) + 1
            elif line.startswith('g '):
                mesh = line[2:].strip()
            elif line.startswith(REST_PREFIX):
                packed, _, name = line[len(REST_PREFIX):].strip().partition(' ')
                rest[name] = np.frombuffer(base64.b64decode(packed), '<f4').reshape(-1, 3)
    if not rows:
        return {}
    xyz = np.array(' '.join(rows).replace('v ', '').split(), np.float32).reshape(-1, 3)
    # Обратно к осям SMD: OBJ оружия - (x, z, -y)
    raw = np.stack([xyz[:, 0], -xyz[:, 2], xyz[:, 1]], axis=1)
    out, start = {}, 0
    for name, count in faces.items():
        out[name] = rest.get(name, raw[start:start + count * 3])
        start += count * 3
    return out


def side_view(shapes: Iterable[np.ndarray], aspect: float, out_png: Path, height: int = 192) -> str:
    """
    Оружие сбоку на прозрачном фоне, в пропорции плитки узора

    `shapes` - (n, 3) по три вершины на треугольник: место в плитке 0…1 и
    глубина к зрителю в долях высоты плитки
    """
    from PIL import Image, ImageDraw

    tris = np.concatenate([s.reshape(-1, 3, 3) for s in shapes]) * np.float32([aspect, 1, 1])
    normal = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    length = np.linalg.norm(normal, axis=1)
    keep = length > 1e-9
    tris, normal = tris[keep], normal[keep] / length[keep, None]
    # Свет сверху и от зрителя; порядок вершин у моделей бывает любой
    facing = np.where(normal[:, 2:] < 0, -1, 1) * normal
    light = np.clip(0.3 + 0.45 * facing[:, 2] - 0.35 * facing[:, 1], 0.12, 1)
    k = height * 2
    img = Image.new("RGBA", (max(2, round(k * aspect)), k), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i in np.argsort(tris[:, :, 2].mean(axis=1)):
        grey = int(38 + 92 * light[i])
        draw.polygon([(float(x) * k, float(y) * k) for x, y, _z in tris[i]], fill=(grey, grey, grey, 255))
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.resize((img.width // 2, img.height // 2), Image.LANCZOS).save(out_png)
    return str(out_png)
