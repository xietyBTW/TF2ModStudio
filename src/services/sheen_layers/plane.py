"""
Плоскость узора: x вдоль оружия 0…A (A = длина / высота), y сверху вниз 0…1

Маска ложится на бок оружия и растягивается на его габариты, поэтому слои
считаются в этих координатах: круг остаётся кругом при любой форме маски
"""

from __future__ import annotations

import math

import numpy as np


class Plane:
    """Сетка точек маски h×w в пространстве оружия"""

    def __init__(self, h: int, w: int, aspect: float) -> None:
        self.h, self.w, self.aspect = h, w, aspect
        # float32: на маске 256×1024 вдвое меньше памяти и заметно быстрее
        v, u = np.mgrid[0:h, 0:w].astype(np.float32)
        self.x = (u + 0.5) / w * np.float32(aspect)
        self.y = (v + 0.5) / h
        #: Точек маски на высоту оружия, по обеим осям
        self.px_x, self.px_y = w / aspect, h

    def along(self, angle: float) -> tuple:
        """Координата вдоль направления под углом (0…1 от края до края
        оружия), поперёк него (0…1) и длина оружия в этом направлении"""
        a = math.radians(angle)
        c, s = math.cos(a), math.sin(a)
        dx, dy = self.x - self.aspect / 2, self.y - 0.5
        span = self.aspect * abs(c) + abs(s)
        cross = self.aspect * abs(s) + abs(c)
        q = (dx * c + dy * s) / span + 0.5
        r = (-dx * s + dy * c) / cross + 0.5
        return q, r, span

    def polar(self, cx: float, cy: float) -> tuple:
        """Расстояние от точки (доли длины и высоты) в высотах и угол"""
        dx, dy = self.x - np.float32(cx * self.aspect), self.y - np.float32(cy)
        return np.hypot(dx, dy), np.arctan2(dy, dx)


def noise(w: int, h: int, cells_y: float, cells_x: float, seed: int) -> np.ndarray:
    """Плавный шум 0…1 размером h×w: cells_y клеток по высоте, cells_x по
    ширине (в пространстве оружия клетки квадратные), бесшовный по обеим
    осям - дымку можно сдвигать под любым углом"""
    rng = np.random.default_rng(seed)
    cy = max(2, int(round(cells_y)))
    cx = max(2, int(round(cells_x)))
    grid = rng.random((cy, cx))
    grid = np.concatenate([grid, grid[:, :1]], axis=1)
    grid = np.concatenate([grid, grid[:1, :]], axis=0)
    ys = np.linspace(0, cy, h, endpoint=False)
    xs = np.linspace(0, cx, w, endpoint=False)
    y0, x0 = ys.astype(int), xs.astype(int)
    fy = ((1 - np.cos((ys - y0) * np.pi)) / 2)[:, None]
    fx = ((1 - np.cos((xs - x0) * np.pi)) / 2)[None, :]
    a = grid[y0][:, x0] * (1 - fx) + grid[y0][:, x0 + 1] * fx
    b = grid[y0 + 1][:, x0] * (1 - fx) + grid[y0 + 1][:, x0 + 1] * fx
    return a * (1 - fy) + b * fy


def fbm(w: int, h: int, cells: float, cells_x: float, seed: int) -> np.ndarray:
    """Шум из трёх октав, 0…1"""
    out = sum(noise(w, h, cells * 2 ** k, cells_x * 2 ** k, seed + k) / 2 ** k
              for k in range(3))
    out -= out.min()
    return out / max(out.max(), 1e-6)


class Drift:
    """Бесшовный шум, который плывёт сквозь любое поле координат

    `u`, `v` - координаты точек в высотах оружия, `at` отдаёт шум со сдвигом.
    Клетка шума - `cell` высот, рисунок повторяется через `period` клеток"""

    def __init__(self, u: np.ndarray, v: np.ndarray, cell: float, seed: int, period: int = 12) -> None:
        self.size = size = period * 16
        self.map = fbm(size, size, period, period, seed).astype(np.float32)
        self.k = 16 / max(cell, 1e-3)
        self.u = (u * self.k).astype(np.float32)
        self.v = (v * self.k).astype(np.float32)

    def at(self, du: float, dv: float) -> np.ndarray:
        n, flat = self.size, self.map.ravel()
        u, v = self.u + np.float32(du * self.k % n), self.v + np.float32(dv * self.k % n)
        u0, v0 = np.floor(u), np.floor(v)
        fu, fv = u - u0, v - v0
        # Между точками шума - плавно: у резких слоёв без этого видна его сетка
        iu, iv = u0.astype(np.int32) % n, v0.astype(np.int32) % n
        ju, jv = (iu + 1) % n, (iv + 1) % n
        top = flat[iv * n + iu] * (1 - fu) + flat[iv * n + ju] * fu
        low = flat[jv * n + iu] * (1 - fu) + flat[jv * n + ju] * fu
        return top * (1 - fv) + low * fv


def band(q: np.ndarray, center, width: float, soft: float) -> np.ndarray:
    """Полоса шириной `width` вокруг center: мягкость 1 - треугольник,
    ближе к 0 - резкий край. clip((1 - |q-c| / (w/2)) / soft) на месте,
    без промежуточных массивов: это самый частый расчёт кадра"""
    soft = max(soft, 0.05)
    out = q - center
    np.abs(out, out=out)
    out *= -1 / (max(width / 2, 1e-4) * soft)
    out += 1 / soft
    return np.clip(out, 0, 1, out=out)


def bands(q: np.ndarray, front: float, count: int, spacing: float, width: float,
          soft: float, trail: float) -> np.ndarray:
    """Вереница полос: полоса j стоит в front - j·spacing и слабее первой в
    trail ** j раз"""
    soft = max(soft, 0.05)
    # Точку задевают только полосы ближе width/2: от near-(k-1) до near+k, где
    # near - ближайшая впереди. Считаем их, а не все (до 12) на всю маску
    d = max(spacing, 1e-3)
    k = max(1, int(math.ceil(width / 2 / d)))
    if count <= 2 * k:
        out = band(q, front, width, soft)
        for j in range(1, count):
            np.maximum(out, band(q, front - j * d, width, soft) * np.float32(trail ** j), out=out)
        return out
    u = (front - q) * np.float32(1 / d)        # положение в шагах полос
    near = np.floor(u)
    frac = u - near                             # 0…1: до полосы near
    first = near.astype(np.intp) + 1            # её номер в таблице яркости
    lo, hi = int(first.min()) - 1, int(first.max()) - 1
    # Яркость полосы j - таблицей: по краям нули (j < 0 и j ≥ n), так
    # и без where и pow на всю маску
    weight = np.zeros(count + 2, np.float32)
    weight[1:-1] = trail ** np.arange(count)
    slope = np.float32(-d / (width / 2 * soft))
    out = np.zeros_like(q)
    for off in range(1 - k, k + 1):
        if hi + off < 0 or lo + off >= count:
            continue
        # Расстояние до полосы near+off - |off - frac| шагов
        piece = frac - np.float32(off)
        np.abs(piece, out=piece)
        piece *= slope
        piece += np.float32(1 / soft)
        np.clip(piece, 0, 1, out=piece)
        piece *= weight[np.clip(first + off, 0, count + 1)]
        np.maximum(out, piece, out=out)
    return out


def paste(out: np.ndarray, stamp: np.ndarray, cx: int, cy: int, bright: float) -> None:
    """Штамп в кадр по центру (точки маски), поверх остаётся ярчайшее"""
    h, w = out.shape
    hy, hx = stamp.shape[0] // 2, stamp.shape[1] // 2
    x0, x1 = max(0, cx - hx), min(w, cx - hx + stamp.shape[1])
    y0, y1 = max(0, cy - hy), min(h, cy - hy + stamp.shape[0])
    if x0 >= x1 or y0 >= y1:
        return
    part = stamp[y0 - cy + hy:y1 - cy + hy, x0 - cx + hx:x1 - cx + hx]
    np.maximum(out[y0:y1, x0:x1], np.float32(bright) * part, out=out[y0:y1, x0:x1])


def resized(field: np.ndarray, w: int, h: int, smooth: bool = True) -> np.ndarray:
    """Поле яркости другого размера"""
    from PIL import Image
    how = Image.BILINEAR if smooth else Image.NEAREST
    return np.asarray(Image.fromarray(field.astype(np.float32)).resize((w, h), how))


def halo(field: np.ndarray) -> np.ndarray:
    """Размытие для свечения: сжать и растянуть обратно дешевле Гаусса, а
    на бегущем кадре разницы не видно"""
    from PIL import Image
    h, w = field.shape
    img = Image.fromarray(field)
    out = np.zeros_like(field)
    for k in (6, 16):
        small = img.resize((max(2, w * k // h), k), Image.BOX)
        out += np.asarray(small.resize((w, h), Image.BICUBIC), np.float32)
    return np.clip(out, 0, 1, out=out)
