"""Кубмапа игры картинкой: шесть граней строкой +X -X +Y -Y +Z -Z, как в VTF"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Sequence

from src.shared.logging_config import get_logger

logger = get_logger(__name__)


def strip(name: str, vpks: Sequence[str]) -> str:
    """PNG с гранями кубмапы `name`, пусто - её нет или она не читается"""
    import numpy as np
    from PIL import Image

    from src.services.game_vpk_reader import GameVpkReader
    from src.services.vtflib_wrapper import VTFLib

    out = Path(tempfile.gettempdir()) / 'tf2sg_mapview' / ('env_' + name.replace('/', '_') + '.png')
    if out.exists():
        return str(out)
    with GameVpkReader(list(vpks)) as reader:
        data = reader.find_vtf_for_basetexture(name)
    if not data:
        return ''
    out.parent.mkdir(parents=True, exist_ok=True)
    vtf = out.with_suffix('.vtf')
    vtf.write_bytes(data)
    try:
        faces = []
        for face in range(6):
            raw, w, h = VTFLib.read_vtf_as_rgba(str(vtf), face)
            faces.append(np.frombuffer(raw, np.uint8).reshape(h, w, 4)[..., :3])
        Image.fromarray(np.concatenate(faces, axis=1)).save(out)
    except Exception as exc:                               # noqa: BLE001
        logger.warning(f'[maps] кубмапа {name} не читается: {exc}')
        return ''
    finally:
        vtf.unlink(missing_ok=True)
    return str(out)
