"""Свои файлы эффектов: лежат в папке работ, рядом с черновиками предметов

Там же, а не в общей папке данных: dev-сервер со своей папкой работ не
трогает файлы человека
"""

import re
from pathlib import Path
from typing import Dict, List

from src.services import work_store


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
