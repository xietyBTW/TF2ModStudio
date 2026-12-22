"""Проверка брелков до сборки: не уходит ли подвеска в оружие и влезает ли
модель в пределы studiomdl

Столкновений у jigglebone нет, брелок проходит сквозь оружие. Где он висит в
каждом кадре анимаций от первого лица, известно без симуляции: подвеска
тянется к низу кадра, насколько пускают пределы звеньев. Перевороты здесь не
ищутся: предел звена 45° (physics.MAX_LINK_ANGLE) до оси up его не пускает
"""

from __future__ import annotations

import math
from typing import Any, Dict, List

import numpy as np

from src.services.charms.build import Prepared

#: Пределы studiomdl (studio.h SDK 2013: MAXSTUDIOBONES, MAXSTUDIOSKINS)
MAX_BONES = 128
MAX_MATERIALS = 32

#: Ядро подвески - шар в половину её размера: края задевают почти всегда,
#: а ушедшая в ствол середина уже заметна
_CORE = 0.5
#: Доля кадров, после которой о задевании стоит сказать
_OFTEN = 0.3
_FRAMES = 200
_POINTS = 6000


def stats(ready: Prepared) -> Dict[str, int]:
    """Сколько в модели костей и материалов вместе с брелками"""
    rig = ready.rig
    body = {ready.lines[i].strip() for i in _triangle_rows(ready.lines)}
    return {"bones": len(ready.nodes) + len(rig.bones), "maxBones": MAX_BONES,
            "materials": len(body) + len({m for m, _v in rig.mesh.triangles}) + len(rig.blue),
            "maxMaterials": MAX_MATERIALS, "triangles": len(rig.mesh.triangles)}


def clips(ready: Prepared) -> Dict[int, str]:
    """{номер брелка: 'rest' - в оружии уже в покое, 'moves' - часто в
    анимациях}. Нет в ответе - не задевает

    # ponytail: оружие стоит в позе bind, рука и раскачка сверх низа кадра не
    # считаются; нужна точность - прогонять шаг viewer_jiggle по анимациям
    """
    surface = _surface(ready.lines)
    if not len(surface):
        return {}
    out = {}
    worlds = {b.name: b.world for b in ready.rig.bones}
    limits = dict(ready.rig.jiggles)
    for part in ready.rig.parts:
        names = [b.name for b in ready.rig.bones
                 if b.name.startswith(f"tf2sg_charm{part.charm}_")]
        root = worlds[names[0]]
        anchor, rest = root[:3, 3], root[:3, 2]
        arm = (worlds[part.bone] @ np.append(part.local[:3, 3], 1.0))[:3] - anchor
        core = _CORE * float(np.linalg.norm(part.local[:3, 0]))
        if _nearest(surface, (anchor + arm)[None])[0] < core:
            out[part.charm] = "rest"
            continue
        downs = ready.mounts[part.charm].downs
        if downs is None or not len(downs):
            continue
        bend = math.radians(sum(limits[n].angle_limit or 0.0 for n in names))
        picked = downs[np.linspace(0, len(downs) - 1, min(_FRAMES, len(downs))).astype(int)]
        swung = np.array([_turn(rest, d, bend) @ arm for d in picked]) + anchor
        if float(np.mean(_nearest(surface, swung) < core)) > _OFTEN:
            out[part.charm] = "moves"
    return out


def _turn(a: np.ndarray, b: np.ndarray, limit: float) -> np.ndarray:
    """Поворот от направления `a` к `b`, но не дальше `limit`"""
    b = b / (np.linalg.norm(b) or 1.0)
    axis = np.cross(a, b)
    s = float(np.linalg.norm(axis))
    angle = min(math.atan2(s, float(a @ b)), limit)
    if s < 1e-6:
        if a @ b > 0:
            return np.eye(3)
        axis, s = np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.9 else [0, 1.0, 0]), 1.0
        axis = axis / np.linalg.norm(axis)
    x, y, z = axis / s
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)


def _nearest(surface: np.ndarray, points: np.ndarray) -> np.ndarray:
    d2 = ((points ** 2).sum(axis=1)[:, None] + (surface ** 2).sum(axis=1)[None]
          - 2 * points @ surface.T)
    return np.sqrt(np.maximum(d2.min(axis=1), 0.0))


def _triangle_rows(lines: List[str]) -> range:
    start = next((i for i, line in enumerate(lines) if line.strip() == "triangles"), -1)
    if start < 0:
        return range(0)
    end = next((i for i in range(start + 1, len(lines), 4) if lines[i].strip() in ("", "end")),
               len(lines))
    return range(start + 1, end - 3, 4)


def _surface(lines: List[str]) -> np.ndarray:
    """Точки по поверхности оружия, на большой треугольник больше: у клинка
    вершины только по краям"""
    tris: List[Any] = []
    for i in _triangle_rows(lines):
        try:
            tris.append([[float(v) for v in lines[i + k].split()[1:4]] for k in (1, 2, 3)])
        except (ValueError, IndexError):
            continue
    t = np.array([x for x in tris if all(len(p) == 3 for p in x)], float)
    if not len(t):
        return np.zeros((0, 3))
    area = np.linalg.norm(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]), axis=1)
    count = np.maximum(1, np.round(area / (area.sum() or 1.0) * _POINTS)).astype(int)
    idx = np.repeat(np.arange(len(t)), count)
    r = np.random.default_rng(0).random((len(idx), 2))
    flip = r.sum(axis=1) > 1
    r[flip] = 1 - r[flip]
    a, b, c = t[idx, 0], t[idx, 1], t[idx, 2]
    return a + r[:, :1] * (b - a) + r[:, 1:] * (c - a)
