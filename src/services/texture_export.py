"""
Одна текстура карточки - в папку экспорта

Источник - картинка, которую приложение уже показывает: файл на диске или
байты PNG. Формат - из настроек. VTF игры отдаём файлом как есть, остальное
сжимаем в DXT: DXT5, если в альфе что-то есть, иначе DXT1
"""

from __future__ import annotations

import io
import re
import shutil
from pathlib import Path
from typing import Union

from PIL import Image

_EXT = {'PNG': 'png', 'TGA': 'tga', 'JPG': 'jpg', 'JPEG': 'jpg', 'VTF': 'vtf'}


def file_stem(name: str) -> str:
    """Имя файла из имени материала: без папок, расширения и запрещённых знаков"""
    base = re.split(r'[\\/]', name or '')[-1]
    base = re.sub(r'\.(vmt|vtf|png)$', '', base, flags=re.IGNORECASE)
    base = re.sub(r'[<>:"|?*\x00-\x1f]', '_', base).strip(' .')
    return base or 'texture'


def free_path(folder: Path, stem: str, ext: str) -> Path:
    """Не затираем прошлый экспорт: второй файл получает номер"""
    path = folder / f'{stem}.{ext}'
    n = 2
    while path.exists():
        path = folder / f'{stem}_{n}.{ext}'
        n += 1
    return path


def _open(source: Union[str, bytes]) -> Image.Image:
    if isinstance(source, bytes):
        return Image.open(io.BytesIO(source))
    if source.lower().endswith('.vtf'):
        from src.services.vtflib_wrapper import VTFLib
        rgba, w, h = VTFLib.read_vtf_as_rgba(source)
        return Image.frombytes('RGBA', (w, h), rgba)
    return Image.open(source)


def export_image(source: Union[str, bytes], folder, name: str, fmt: str = 'PNG') -> Path:
    """Сохраняет картинку как `<имя>.<формат>` и отдаёт путь к файлу"""
    ext = _EXT.get((fmt or '').upper(), 'png')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = free_path(folder, file_stem(name), ext)
    if ext == 'vtf' and isinstance(source, str) and source.lower().endswith('.vtf'):
        shutil.copyfile(source, target)
        return target
    with _open(source) as img:
        if ext == 'vtf':
            from src.services import vtf_writer
            rgba = img.convert('RGBA')
            opaque = rgba.getchannel('A').getextrema()[0] == 255
            vtf_writer.write_vtf(rgba, target, 'DXT1' if opaque else 'DXT5')
        elif ext == 'jpg':
            img.convert('RGB').save(target, quality=95)
        else:
            img.convert('RGBA').save(target)
    return target
