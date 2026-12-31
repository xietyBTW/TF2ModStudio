"""Брелки для 3D-превью: тот же Rig, что уходит в сборку

Вьювер получает кости в осях модели (Source), меш со своими весами и
параметры jigglebone, а качает их сам (js/viewer_jiggle.js) тем же шагом,
что и игра. Матрицы - 16 чисел по столбцам, как их читает Matrix4.fromArray
"""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np

from src.services.charms import check
from src.services.charms.build import Prepared


def scene(ready: Prepared, checks: bool = False) -> Dict[str, Any]:
    """`checks` - с подсказками (задевает ли оружие). На каждый шаг ползунка
    они не нужны"""
    rig = ready.rig
    if not rig.bones:
        return {}
    index = {bone.name: i for i, bone in enumerate(rig.bones)}
    joints = dict(rig.jiggles)
    bones = []
    for bone in rig.bones:
        j = joints[bone.name]
        bones.append({
            "name": bone.name,
            "parent": index.get(bone.parent, -1),
            "anchor": "" if bone.parent in index else bone.parent,
            # Низ покоя своего брелка: у брелков на разных костях он разный
            "down": None if bone.parent in index else _down(ready, bone.name),
            "world": _cols(bone.world),
            "joint": {"length": j.length, "tipMass": j.tip_mass, "stiffness": j.stiffness,
                      "damping": j.damping, "angleLimit": j.angle_limit},
        })
    by_name = {name: ready.worlds[b] for b, (name, _p) in ready.nodes.items()
               if b in ready.worlds}
    wanted = {b["anchor"] for b in bones if b["anchor"]} | {"weapon_bone"}
    anchors = {name: _cols(m) for name, m in by_name.items()
               if name in wanted or name.lower() == "weapon_bone"}
    # Обычное превью показывает модель в позе idle: туда же и опоры
    posed = {name: _cols(m) for name, m in ready.posed.items() if name in anchors}
    return {
        "bones": bones,
        "anchors": anchors,
        "posed": posed,
        "down": ready.mounts[0].rotation[:, 2].tolist(),
        "materials": {**{name: {"finish": finish, "color": color}
                         for name, (finish, color) in rig.materials.items() if name in rig.cards},
                      # Картинку страница превращает в адрес (api.fileUrl)
                      **{name: {"finish": "model", "color": "#ffffff", "texture": m.preview,
                                 "blue": rig.models[rig.blue[name]].preview if name in rig.blue else "",
                                 "paintable": m.paintable}
                         for name, m in rig.models.items() if name in rig.cards}},
        "meshes": _meshes(rig.mesh.triangles, index, _part_ranges(rig)),
        # Подвески отдельно: гизмо двигает их, не пересобирая брелок
        "parts": [{"charm": p.charm, "bone": index[p.bone], "top": p.top, "half": p.half,
                   "local": _cols(p.local), "slowed": p.slowed,
                   "meshes": _meshes(p.mesh.triangles, index)}
                  for p in rig.parts],
        **({"stats": check.stats(ready), "clips": {str(i): how for i, how
                                                  in check.clips(ready).items()}}
           if checks else {}),
    }


def write_obj(rig, path: str) -> None:
    """Геометрия брелков для кисти: треугольники материала по порядку мешей `scene`"""
    lines: List[str] = []
    for t, (material, verts) in enumerate(rig.mesh.triangles):
        lines.append(f"usemtl {material}")
        for p, _n, uv, _links in verts:
            lines += ["v %.6f %.6f %.6f" % tuple(p), "vt %.6f %.6f" % tuple(uv)]
        lines.append("f " + " ".join(f"{t * 3 + k}/{t * 3 + k}" for k in (1, 2, 3)))
    with open(path, "w", encoding="utf-8") as out:
        out.write("\n".join(lines))


def _part_ranges(rig) -> set:
    return {t for p in rig.parts for t in range(p.first, p.first + p.count)}


def _down(ready: Prepared, name: str) -> List[float]:
    i = int(name[len("tf2sg_charm"):].split("_", 1)[0])
    return ready.mounts[i].rotation[:, 2].tolist()


def _meshes(triangles, index, skip=frozenset()) -> List[Dict[str, Any]]:
    out: Dict[str, Dict[str, list]] = {}
    for t, (material, verts) in enumerate(triangles):
        if t in skip:
            continue
        m = out.setdefault(material, {"position": [], "normal": [], "uv": [],
                                      "skinIndex": [], "skinWeight": []})
        for p, n, uv, links in verts:
            m["position"] += [round(float(v), 5) for v in p]
            m["normal"] += [round(float(v), 4) for v in n]
            m["uv"] += [round(float(uv[0]), 5), round(float(uv[1]), 5)]
            pairs = (list(links) + [(links[0][0], 0.0)] * 4)[:4]
            m["skinIndex"] += [index[b] for b, _w in pairs]
            m["skinWeight"] += [float(w) for _b, w in pairs]
    return [{"material": name, **data} for name, data in out.items()]


def _cols(m: np.ndarray) -> List[float]:
    return [round(float(v), 6) for v in np.asarray(m, float).T.reshape(-1)]
