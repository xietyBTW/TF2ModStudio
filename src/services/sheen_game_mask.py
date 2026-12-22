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
_COLS = 10


_film = None


def _frames(vtf: bytes) -> list:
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
        frames = _frames(found.data) if found else []
        if frames:
            # Прозрачность блеска игра берёт из красного канала
            _film = np.stack([f[..., 0] for f in frames])
    return _film


def sheet(vtf: bytes, folder: Path) -> Optional[dict]:
    """{'image', 'thumb', 'frames', 'cols', 'cell_w', 'cell_h'}, None - VTF не прочитан"""
    import numpy as np
    from PIL import Image

    frames = _frames(vtf)
    if not frames:
        return None
    h, w = frames[0].shape[:2]
    grid = np.zeros((-(-len(frames) // _COLS) * h, _COLS * w, 3), np.uint8)
    for i, frame in enumerate(frames):
        r, c = divmod(i, _COLS)
        grid[r * h:(r + 1) * h, c * w:(c + 1) * w] = frame
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, pic in (("image", grid), ("thumb", max(frames, key=lambda f: int(f.sum())))):
        path = folder / f"game_{name}.png"
        part = path.with_name(f"{path.stem}.{secrets.token_hex(4)}.part")
        Image.fromarray(pic).save(part, format="PNG", compress_level=1)
        part.replace(path)
        out[name] = str(path)
    return {**out, "frames": len(frames), "cols": _COLS, "cell_w": w, "cell_h": h}
