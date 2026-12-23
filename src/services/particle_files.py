"""Свои файлы эффектов: лежат в папке работ, рядом с черновиками предметов

Там же, а не в общей папке данных: dev-сервер со своей папкой работ не
трогает файлы человека
"""

import re
from pathlib import Path
from typing import Dict, List

from src.services import work_store
from src.shared.file_utils import write_bytes_atomic
from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def own_dir() -> Path:
    return work_store.work_dir() / 'particles'


def list_own() -> List[Dict[str, str]]:
    folder = own_dir()
    if not folder.is_dir():
        return []
    return [{'key': str(p), 'name': p.stem}
            for p in sorted(folder.glob('*.pcf'), key=lambda p: p.stem.lower())]


def is_own(path: str) -> bool:
    try:
        return Path(path).resolve().parent == own_dir().resolve()
    except (OSError, ValueError):
        return False


def own_twin(path: str) -> str:
    """Свой файл, копией которого оказался открытый с диска: страница
    открывает файл через временную копию, а свои текстуры лежат только
    рядом с оригиналом"""
    p = Path(path)
    twin = own_dir() / p.name
    try:
        if not is_own(path) and twin.is_file() and twin.read_bytes() == p.read_bytes():
            return str(twin)
    except OSError:
        pass
    return path


def textures_dir(pcf_path: str) -> Path:
    """Свои текстуры файла рядом с ним, раскладкой как в моде (materials/...)

    В PCF только имена материалов: без этой папки после перезапуска
    приложения свои текстуры терялись бы и в превью, и в сборке
    """
    p = Path(pcf_path)
    return p.parent / f'{p.stem}.files'


def _inside(folder: Path, path: Path) -> bool:
    """Имя материала из чужого PCF или путь из VMT может увести «..» наружу"""
    return path.resolve().is_relative_to(folder.resolve())


def save_textures(pcf, pcf_path: str) -> None:
    from src.services.particle_editor.export import active_custom_files

    folder = textures_dir(pcf_path)
    files = active_custom_files(pcf)
    for rel, data in files.items():
        dest = folder / rel
        if not _inside(folder, dest):
            logger.warning(f"Своя текстура {rel} вне папки файла, не сохранена")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(dest, data)
    # После записи: на полном диске прежние текстуры ещё нужны
    keep = {rel.lower() for rel in files}
    if folder.is_dir():
        for old in list(folder.rglob('*')):
            if old.is_file() and old.relative_to(folder).as_posix().lower() not in keep:
                old.unlink()


def load_textures(pcf, pcf_path: str) -> None:
    """Возвращает документу свои текстуры файла, как будто их только что
    заменили картинками: превью, сброс и сборка видят их одинаково"""
    from src.services import vmt_parse
    from src.services.particle_editor.materials import _is_additive, _vtf_to_png
    from src.services.particle_editor.pcf_format import norm_mat
    from src.services.particle_editor.vtf_sheet import parse_vtf_sheet

    materials = textures_dir(pcf_path) / 'materials'
    if not materials.is_dir():
        return
    for vmt_file in materials.rglob('*.vmt'):
        # Битая текстура не должна мешать открыть сам эффект: он останется
        # на игровой, как будто свою не ставили
        try:
            key = norm_mat(vmt_file.relative_to(materials).as_posix())
            vmt_raw = vmt_file.read_bytes()
            vmt = vmt_parse.parse(vmt_raw.decode('utf-8', 'replace'))
            tex_rel = norm_mat(vmt.path('basetexture') or '', '.vtf')[:-4]
            vtf_file = materials / f'{tex_rel}.vtf'
            if not tex_rel or not _inside(materials, vtf_file) or not vtf_file.is_file():
                continue
            vtf_raw = vtf_file.read_bytes()
            png = _vtf_to_png(vtf_raw)
            if png is None:
                continue
            info = {
                'dataUrl': png[0], 'width': png[1], 'height': png[2],
                'sheet': parse_vtf_sheet(vtf_raw), 'additive': _is_additive(vmt),
                'shader': vmt.shader,
            }
        except Exception as exc:                     # noqa: BLE001 - чужой файл на диске
            logger.warning(f"Своя текстура {vmt_file} пропущена: {exc}")
            continue
        pcf.custom_files[f'materials/{key}'] = vmt_raw
        pcf.custom_files[f'materials/{tex_rel}.vtf'] = vtf_raw
        pcf._overwritten[key] = {'tex_rel': tex_rel, 'material': key}
        pcf._custom_material_info[key] = info


def create(name: str) -> Dict[str, str]:
    """Новый файл с одним эффектом-заготовкой того же имени

    Имя только латиницей, цифрами и подчёркиванием: оно уходит в манифест
    частиц и в путь внутри VPK
    """
    from src.services.particle_editor.structure import new_root
    from src.services.particle_editor_service import ParticleEditorService

    clean = re.sub(r'[^A-Za-z0-9_-]+', '_', str(name or '').strip()).strip('_')
    if not clean:
        return {'error': 'Имя файла - латиницей, цифрами и _'}
    path = own_dir() / f'{clean}.pcf'
    if path.exists():
        return {'error': f'Файл {clean}.pcf уже есть'}
    path.parent.mkdir(parents=True, exist_ok=True)
    svc = ParticleEditorService()
    svc.root = new_root(clean)
    svc.save(str(path))
    return {'key': str(path), 'name': clean}
