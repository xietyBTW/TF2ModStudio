"""«Мои брелки»: выбранный файл модели остаётся в приложении

Брелок ссылается на запись источником `own:<id>`, а не на файл человека: файл
переложат или чистка сотрёт загрузку из браузера, и в моде вместо модели
повис бы кубик. Запись - уже разобранная модель (упрощённая до предела
ручки деталей), её картинки и миниатюра

Убранная из списка запись остаётся на диске: на неё ссылаются работы
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from src.services import mesh_import_service as mi
from src.shared.file_utils import write_bytes_atomic
from src.shared.logging_config import get_logger
from src.shared.paths import data_dir

logger = get_logger(__name__)

_ID = re.compile(r"^[0-9a-f]{12}$")
_MESH, _META, _THUMB = "mesh.npz", "meta.json", "thumb.png"


def library_dir() -> Path:
    return data_dir() / "charms"


def add(path: str) -> Dict[str, Any]:
    """Файл модели - в библиотеку. Тот же файл второй раз не плодится.
    Не читается - pendants.PendantError"""
    from src.services.charms import pendants

    if not os.path.isfile(path):
        raise pendants.PendantError("Файл модели брелка не найден")
    digest = hashlib.sha1(Path(path).read_bytes())
    tmp = Path(tempfile.mkdtemp(prefix="tf2sg_charm_"))
    try:
        mesh, materials, up = pendants.read_file(path, str(tmp))
        # Картинка OBJ лежит отдельно: поменяли её - это уже другой брелок
        for name in sorted(materials):
            digest.update(Path(materials[name].image).read_bytes())
        entry_id = digest.hexdigest()[:12]
        if mesh.triangle_count > pendants.DETAIL_RANGE[1]:
            mesh = mi.simplify(mesh, pendants.DETAIL_RANGE[1])
        np.savez_compressed(tmp / _MESH, corners=mesh.corners, up=up)
        meta = {
            "name": re.sub(r"\.[^.]+$", "", os.path.basename(path))[:120],
            "groups": [[n, int(a), int(b)] for n, a, b in mesh.groups],
            "textures": {n: os.path.basename(m.image) for n, m in materials.items()},
        }
        pendant = pendants.Pendant(pendants.normalize(mesh.corners, up), tuple(mesh.groups),
                                   materials)
        from src.services.charms import thumb
        thumb.draw(pendant).save(tmp / _THUMB)
        target = library_dir() / entry_id
        if not (target / _META).is_file():
            shutil.copytree(tmp, target, dirs_exist_ok=True)
            # Последним: по нему брелок попадает в список, и недокопированный
            # туда не встанет
            write_bytes_atomic(target / _META,
                               json.dumps(meta, ensure_ascii=False).encode("utf-8"))
        else:
            _set_hidden(target, False)
        return _entry(target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def entries() -> List[Dict[str, Any]]:
    """Записи списка, новые первыми"""
    root = library_dir()
    if not root.is_dir():
        return []
    found = []
    for folder in root.iterdir():
        meta = _meta(folder)
        if meta and not meta.get("hidden"):
            found.append(((folder / _MESH).stat().st_mtime, folder))
    return [_entry(folder) for _t, folder in sorted(found, key=lambda f: -f[0])]


def hide(entry_id: str) -> None:
    folder = _folder(entry_id)
    if folder and _meta(folder):
        _set_hidden(folder, True)


def load(entry_id: str):
    """(Mesh, материалы, оси) записи - как у pendants.read_file"""
    from src.services.charms import pendants

    folder = _folder(entry_id)
    meta = _meta(folder) if folder else None
    if not meta:
        raise pendants.PendantError("Модель брелка не прочитана")
    with np.load(folder / _MESH, allow_pickle=False) as data:
        corners, up = data["corners"], data["up"]
    materials = {}
    for name, file in (meta.get("textures") or {}).items():
        image = str(folder / os.path.basename(file))
        if os.path.isfile(image):
            materials[name] = pendants.Material(image=image, preview=image)
    groups = [(str(n), int(a), int(b)) for n, a, b in meta.get("groups") or ()]
    return mi.Mesh(corners=corners, groups=groups), materials, up


def _folder(entry_id: str):
    return library_dir() / entry_id if _ID.match(entry_id or "") else None


def _meta(folder: Path) -> Dict[str, Any]:
    try:
        meta = json.loads((folder / _META).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return meta if isinstance(meta, dict) and (folder / _MESH).is_file() else {}


def _set_hidden(folder: Path, hidden: bool) -> None:
    meta = {**_meta(folder), "hidden": hidden}
    tmp = folder / (_META + ".tmp")
    tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, folder / _META)


def _entry(folder: Path) -> Dict[str, Any]:
    thumb = folder / _THUMB
    return {"id": folder.name, "model": "own:" + folder.name,
            "name": _meta(folder).get("name") or folder.name,
            "thumb": str(thumb) if thumb.is_file() else ""}
