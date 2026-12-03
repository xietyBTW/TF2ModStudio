"""
Кадры анимированной игровой текстуры рядом с её картинкой

Многокадровую текстуру игра листает прокси AnimatedTexture (лампочки знака
«Crossing Guard», огоньки гирлянд). Превью держит материал одной картинкой, а
кадры и скорость лежат рядом с ней файлом: картинка ходит по состоянию показа
под разными именами (команда, стиль, сцена), и отдельный список пришлось бы
возить за ней всюду
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def _side(png: str) -> str:
    return f'{png}.frames.json'


def count(vtf_data: Optional[bytes]) -> int:
    """Число кадров VTF из заголовка (uint16 по смещению 24): до разбора всех
    кадров, который стоит секунды"""
    if not vtf_data or len(vtf_data) < 26 or vtf_data[:4] != b'VTF\0':
        return 1
    return int.from_bytes(vtf_data[24:26], 'little')


def keep(png: Optional[str], vtf_data: Optional[bytes], fps: Optional[float],
         tint=None) -> None:
    """Раскладывает кадры рядом с `png`. `fps` пуст - игра текстуру не листает
    и рисует первый кадр: превью не должно мигать там, где в игре всё стоит"""
    if not (png and fps) or count(vtf_data) < 2:
        return
    from src.services import vmt_tint
    from src.services import vtf_preview_service as vps

    try:
        stem = os.path.splitext(os.path.basename(png))[0]
        frames = vps.vtf_bytes_to_frame_pngs(vtf_data, os.path.dirname(png), f'{stem}_frame')
        for frame in frames:
            vmt_tint.apply_to_png(frame, tint)
        put(png, frames, fps)
    except Exception as exc:                              # noqa: BLE001 - кадр один и так есть
        logger.warning(f'[frames] кадры {os.path.basename(png)} не разобраны: {exc}')


def put(png: str, frames: List[str], fps: Optional[float]) -> None:
    """Запоминает готовые кадры картинки `png`"""
    if len(frames) > 1 and fps:
        with open(_side(png), 'w', encoding='utf-8') as f:
            json.dump({'frames': frames, 'fps': float(fps)}, f)


def of(png: Optional[str]) -> Optional[Dict[str, Any]]:
    """{still, frames, fps} картинки или None - она неподвижна"""
    if not png or not os.path.isfile(_side(png)):
        return None
    try:
        with open(_side(png), encoding='utf-8') as f:
            data = json.load(f)
        return {'still': png, 'frames': list(data['frames']), 'fps': float(data['fps'])}
    except (OSError, ValueError, KeyError):
        return None


def for_pictures(pictures: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """{имя: {still, frames, fps}} для анимированных из {имя: картинка}"""
    found = {name: of(png) for name, png in (pictures or {}).items()}
    return {name: anim for name, anim in found.items() if anim}
