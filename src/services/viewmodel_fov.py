"""
FOV вида от первого лица: выбор человека или viewmodel_fov из его игры

Числа здесь игровые, в угол камеры их переводит js/viewer_camera.js
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict

from src.config.app_config import AppConfig
from src.services.viewmodel_scene import VIEWMODEL_RIG

MIN_FOV, MAX_FOV = 50, 130

#: Настоящий config.cfg - килобайты, а читается он на каждую сцену
_MAX_BYTES = 1 << 20

#: Строка целиком: внутри bind тоже бывает viewmodel_fov
_LINE = re.compile(
    rb'^[ \t]*"?viewmodel_fov"?[ \t]+"?(\d{1,9}(?:\.\d{1,9})?)"?[ \t\r]*(?://.*)?$',
    re.IGNORECASE | re.MULTILINE)


def _clamp(value: float) -> int:
    return round(min(MAX_FOV, max(MIN_FOV, value)))


def game_fov(root: str) -> int:
    """viewmodel_fov из config.cfg игры, без строки в нём - игровое умолчание"""
    try:
        with open(os.path.join(root, 'tf', 'cfg', 'config.cfg'), 'rb') as f:
            found = _LINE.findall(f.read(_MAX_BYTES))
    except (OSError, ValueError):
        found = []
    # Игра выполняет файл сверху вниз, действует последняя строка
    return _clamp(float(found[-1])) if found else VIEWMODEL_RIG['fov']


def rig() -> Dict[str, Any]:
    """Камера вида от первого лица: fov - что показать, game_fov - к чему вернуться"""
    game = game_fov(AppConfig.get_tf2_game_folder() or '')
    own = AppConfig.get('viewmodel_fov')
    return {**VIEWMODEL_RIG, 'game_fov': game,
            'fov': _clamp(own) if isinstance(own, int) and own else game}
