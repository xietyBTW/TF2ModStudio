"""
Быстрое DXT-сжатие кадров анимации (Intel ISPC Texture Compressor)

VTFLib жмёт кадр 1024 почти секунду, и гифка из 60 кадров 2048 собиралась
минуты. ISPC в десятки раз быстрее и уступает libsquish 1-2 дБ, что в
движении не видно. Обычные текстуры остаются на libsquish (vtf_writer)
"""

from typing import Optional

import numpy as np

from src.services.vtflib_wrapper import VTFImageFormat
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

try:
    import ispc_texcomp
except ImportError:
    # Колеса нет - кадры сожмёт сама VTFLib, в десятки раз медленнее. Без
    # этой строки в логе долгую сборку гифки было не объяснить
    ispc_texcomp = None
    logger.warning("ispc_texcomp не установлен: кадры анимации сожмёт VTFLib (медленно)")

#: Байт на блок 4x4. DXT1 с прозрачностью ISPC не умеет: её жмёт VTFLib
_BLOCK = {VTFImageFormat.DXT1: 8, VTFImageFormat.DXT5: 16}


def compress(rgba: bytes, width: int, height: int, fmt: int) -> Optional[bytes]:
    """Блоки DXT кадра RGBA8888, None - формат не тот или ISPC нет"""
    block = _BLOCK.get(fmt)
    if not block or ispc_texcomp is None:
        return None
    pw, ph = -(-width // 4) * 4, -(-height // 4) * 4
    if (pw, ph) != (width, height):
        # Неполный край блока - повтором крайних пикселей, как у кодировщиков
        img = np.frombuffer(rgba, np.uint8).reshape(height, width, 4)
        rgba = np.pad(img, ((0, ph - height), (0, pw - width), (0, 0)), mode='edge').tobytes()
    encode = ispc_texcomp.compress_blocks_bc1 if block == 8 else ispc_texcomp.compress_blocks_bc3
    blocks = encode(ispc_texcomp.RGBASurface(bytes(rgba), pw, ph))
    # Буфер ISPC рассчитан на байт на пиксель и у DXT1: блоки лежат в начале
    return blocks[:pw * ph // 16 * block]
