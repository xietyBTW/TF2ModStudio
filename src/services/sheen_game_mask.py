"""
Игровой узор блеска: 60 кадров `animatedsheen0` из VPK игры, для превью
эффекта (`sheet`) и для слоя «Как в игре» в конструкторе (`film`)

Лист кадров той же раскладки, что у конструктора (sheen_builder.preview_sheet):
страница проигрывает оба одинаково
"""

from __future__ import annotations

import io
import secrets
from pathlib import Path
from typing import Optional

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

TEXTURE = "effects/animatedsheen/animatedsheen0"

_film = None


def frames(vtf: bytes) -> list:
    """Кадры RGB, пусто - VTF не прочитан"""
    import numpy as np
    from srctools.vtf import VTF

    try:
        tex = VTF.read(io.BytesIO(vtf))
        tex.load()
        return [np.frombuffer(bytes(f), np.uint8).reshape(f.height, f.width, 4)[..., :3]
                for f in (tex.get(frame=i) for i in range(tex.frame_count))]
    except (ValueError, KeyError, OSError):
        return []


def film():
    """Кадры маски (n, h, w) 0..255 uint8, None - игра не найдена. Хранится
    одна прочитанная копия: неудача не запоминается, папку игры могут задать
    позже"""
    global _film
    if _film is None:
        import numpy as np

        from src.config.app_config import AppConfig
        from src.services.game_vpk_reader import GameVpkReader
        from src.services.tf2_paths import TF2Paths

        root = (AppConfig.load_config().get("tf2_game_folder") or "").strip()
        try:
            _, misc, _ = TF2Paths.resolve(root)
            with GameVpkReader([TF2Paths.resolve_textures_vpk(root), misc]) as reader:
                found = reader.find_texture(TEXTURE)
        except Exception as exc:                           # noqa: BLE001 - путь задаёт пользователь
            logger.warning(f"[sheen] маска игры не прочитана: {exc}")
            return None
        made = frames(found.data) if found else []
        if made:
            # Прозрачность блеска игра берёт из красного канала
            _film = np.stack([f[..., 0] for f in made])
    return _film


def sheet(vtf: bytes, folder: Path) -> Optional[dict]:
    """{'image', 'thumb', 'frames', 'cols', 'cell_w', 'cell_h'}, None - VTF не прочитан"""
    from PIL import Image

    from src.services import fast_png
    from src.services.sheen_builder import write_sheet

    made = frames(vtf)
    if not made:
        return None
    thumb = folder / "game_thumb.png"
    folder.mkdir(parents=True, exist_ok=True)
    part = thumb.with_name(f"game_thumb.{secrets.token_hex(4)}.part")
    fast_png.save(Image.fromarray(max(made, key=lambda f: int(f.sum()))), part)
    part.replace(thumb)
    return {**write_sheet(made, len(made), folder / "game_image.png"), "thumb": str(thumb)}
