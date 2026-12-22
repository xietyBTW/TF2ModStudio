"""Миниатюра модели брелка для списка: треугольники от дальних к ближним,
цвет - картинка в середине треугольника, свет сверху"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

SIZE = 160
_OVER = 2            # рисуется вдвое крупнее и сжимается - края без лесенки
_YAW, _PITCH = math.radians(35), math.radians(20)
_GREY = (184, 184, 184)


def draw(pendant) -> Image.Image:
    corners = np.asarray(pendant.corners, float)
    # Подвеска висит вдоль +Z: в кадре это вниз
    cy, sy, cp, sp = math.cos(_YAW), math.sin(_YAW), math.cos(_PITCH), math.sin(_PITCH)
    turn = (np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
            @ np.array([[cy, -sy, 0], [0, 0, 1.0], [-sy, -cy, 0]]))
    pos = (corners[:, 0:3] @ turn.T).reshape(-1, 3, 3)
    nrm = (corners[:, 3:6] @ turn.T).reshape(-1, 3, 3).mean(axis=1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-6)[:, None]
    uv = corners[:, 6:8].reshape(-1, 3, 2).mean(axis=1)

    color = np.empty((len(pos), 3))
    for name, first, count in pendant.groups:
        color[first:first + count] = _colors(pendant.materials.get(name), uv[first:first + count])
    light = np.clip(nrm @ (np.array([-0.4, -0.7, -0.6]) / math.sqrt(1.01)), 0, 1)
    color *= (0.45 + 0.65 * light)[:, None]

    side = SIZE * _OVER
    lo, hi = pos.reshape(-1, 3).min(axis=0), pos.reshape(-1, 3).max(axis=0)
    scale = side * 0.86 / max(hi[0] - lo[0], hi[1] - lo[1], 1e-6)
    flat = (pos[:, :, :2] - (lo[:2] + hi[:2]) / 2) * scale + side / 2
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    pen = ImageDraw.Draw(img)
    for t in np.argsort(-pos[:, :, 2].mean(axis=1)):
        pen.polygon([tuple(p) for p in flat[t]],
                    fill=tuple(int(min(255, c)) for c in color[t]) + (255,))
    return img.resize((SIZE, SIZE), Image.LANCZOS)


def _colors(material, uv: np.ndarray) -> np.ndarray:
    image = material.preview if material else ""
    if not image:
        return np.tile(np.array(_GREY, float), (len(uv), 1))
    try:
        with Image.open(image) as img:
            px = np.asarray(img.convert("RGB"), float)
    except (OSError, ValueError):
        return np.tile(np.array(_GREY, float), (len(uv), 1))
    h, w = px.shape[:2]
    # V в SMD снизу вверх
    x = np.floor((uv[:, 0] % 1.0) * w).astype(int) % w
    y = np.floor(((1.0 - uv[:, 1]) % 1.0) * h).astype(int) % h
    return px[y, x]
