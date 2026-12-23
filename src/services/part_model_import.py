"""
Своя модель части модели: импорт, посадка, подгонка

Одна дорожка для всего, что меняет геометрию предмета своей моделью: само
оружие, состояние модели (целая и надкушенная плитка Далокоша), снаряд в
оружии. Отличаются только целью (какой игровой SMD заменяется) и посадкой:

- SMD из Blender уже выставлен по игровой модели - встаёт как есть;
- OBJ/GLB «из интернета» лежит как угодно - у части (`land`) его сажают в
  габариты игровой (`fit_into`), у самого оружия оставляют как есть и
  подгоняют руками или автоподгонкой (с призраком оригинала в кадре)

Подгонка - масштаб, поворот и сдвиг в осях SMD оружия вокруг нуля, теми же
числами, что крутит гизмо вьювера. Рядом с готовым SMD лежит `<smd>.fit.json`:
из какого SMD он сделан (`base` - после посадки, до подгонки), откуда взят
(`source`) и с какой подгонкой (`fit`). Кадру отдают `base` и подгонку
отдельно (вьювер накладывает её сам, пока её крутят), сборке и виду от
первого лица - готовый SMD
"""

from __future__ import annotations

import json
import os
import shutil
import threading
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from src.services import mesh_import_service as mi
from src.shared.logging_config import get_logger

logger = get_logger(__name__)

#: Подгонки нет
IDENTITY = mi.Fit().to_dict()

#: Последний разобранный меш: подгонку крутят ползунком и гизмо, а разбирать
#: 65k треугольников заново на каждый шаг - секунда впустую
_parsed: Dict[str, Tuple[float, Any, Optional[Tuple[int, int]]]] = {}
_lock = threading.Lock()


@dataclass
class Imported:
    """Итог импорта: готовый SMD, картинка из файла, (было, стало) у
    упрощённой модели"""
    smd: str
    texture: Optional[str] = None
    simplified: Optional[Tuple[int, int]] = None


def parse(path: str):
    """(меш, упрощение) OBJ/GLB: с лимитами studiomdl и упрощением скульптов
    из интернета до них. Ошибки - MeshImportError"""
    stamp = os.path.getmtime(path)
    with _lock:
        hit = _parsed.get(path)
        if hit and hit[0] == stamp:
            return hit[1], hit[2]
    mesh = mi.load_mesh(path)
    simplified = None
    if mi.over_limits(mesh):
        before = mesh.triangle_count
        mesh = mi.simplify(mesh)
        simplified = (before, mesh.triangle_count)
    problem = mi.check_limits(mesh)
    if problem:
        raise mi.MeshImportError(problem)
    if not mesh.has_uv:
        logger.warning(f"у модели нет UV-развёртки: {path}")
    with _lock:
        _parsed.clear()
        _parsed[path] = (stamp, mesh, simplified)
    return mesh, simplified


def import_part(path: str, out_dir: str, target: Optional[str] = None) -> Imported:
    """
    Своя модель в `out_dir`: SMD (копией, его выставили в Blender) или OBJ/
    GLB (посадка в габариты игровой `target`, если она задана). Картинка из
    файла - у материала, где больше всего треугольников (все материалы части
    сливаются в один)

    Raises:
        mi.MeshImportError: модель не читается или не влезет
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    base = os.path.join(out_dir, stem + '.smd')
    texture = simplified = None
    if path.lower().endswith('.smd'):
        try:
            with open(path, encoding='utf-8') as f:
                ok = 'triangles' in f.read()
        except (OSError, UnicodeDecodeError):
            ok = False
        if not ok:
            raise mi.MeshImportError('SMD не читается: нет треугольников')
        if os.path.abspath(path) != os.path.abspath(base):
            shutil.copy2(path, base)
    else:
        mesh, simplified = parse(path)
        landing = (mi.fit_into(mesh.corners[:, :3], mi.smd_points(target))
                   if target else mi.Fit())
        mi.write_smd(mesh, base, landing)
        textured = [(count, mesh.textures[name]) for name, _, count in mesh.groups
                    if mesh.textures.get(name)]
        texture = max(textured)[1] if textured else None
    _write(base, {'source': path, 'base': base, 'fit': IDENTITY})
    return Imported(smd=base, texture=texture, simplified=simplified)


def info(smd: Optional[str]) -> Dict[str, Any]:
    """{source, base, fit} готового SMD. Нет записи (работа с диска старой
    версии, SMD своего снаряда до подгонки) - сам он и есть основа"""
    if not smd:
        return {}
    try:
        with open(smd + '.fit.json', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    base = data.get('base')
    if base and not os.path.isfile(base):
        # Папку работы перенесли: основа лежит рядом с самим SMD
        base = os.path.join(os.path.dirname(smd), os.path.basename(base))
    if not (base and os.path.isfile(base)):
        base = smd
    return {'source': data.get('source'), 'base': base,
            'fit': data.get('fit') or IDENTITY}


def refit(smd: str, fit: Optional[dict], out_dir: str) -> Tuple[str, dict]:
    """(новый SMD, подгонка) - основа `smd` с подгонкой `fit`. Новый файл, а
    не перезапись: шаг отмены держит путь прежнего"""
    known = info(smd)
    parsed = mi.Fit.from_dict(fit)
    base = known.get('base') or smd
    out = os.path.join(out_dir, os.path.basename(base))
    if parsed == mi.Fit():
        shutil.copy2(base, out)
    else:
        mi.transform_smd(base, out, parsed)
    _write(out, {'source': known.get('source'), 'base': base, 'fit': parsed.to_dict()})
    return out, parsed.to_dict()


def auto_fit(smd: str, target: str) -> dict:
    """Подгонка основы `smd` на место игровой `target` (auto_fit.fit_to):
    размер, поворот и сдвиг по точкам обеих моделей"""
    from src.services import auto_fit as af

    base = info(smd).get('base') or smd
    return af.fit_to(mi.smd_points(base), mi.smd_points(target)).to_dict()


def keep_with(smd: str, own: str, own_file) -> None:
    """Запись подгонки - к копии `own` готового SMD (работа на диске): основа
    копируется тем же `own_file`, иначе после перезапуска подгонку было бы
    не с чего пересчитать"""
    known = info(smd)
    base = known.get('base')
    same = base and os.path.abspath(base) == os.path.abspath(smd)
    base = own if same or not base else (own_file(base) or own)
    _write(own, {'source': known.get('source'), 'base': base, 'fit': known.get('fit')})


def _write(smd: str, data: Dict[str, Any]) -> None:
    try:
        with open(smd + '.fit.json', 'w', encoding='utf-8') as f:
            json.dump(data, f)
    except OSError as exc:
        logger.warning(f"подгонка не записана рядом с {smd}: {exc}")


def with_part_models(decomp_dir: str, part_models: dict, out_dir: str) -> str:
    """
    Копия разобранной модели, где детали заменены своей геометрией человека

    Кэш разборки общий - превью трогает копию. Файл детали остаётся под своим
    именем: по именам SMD сборка находит треугольники частей (`# Sources:` в
    OBJ, part_materials), и в моде деталь лежит под тем же именем. Сшивка та
    же, что у сборки (SMDService.replace_model_sections): скелет и материал
    игровой детали, кости человека - на её кость (у гранаты Loch-n-Load это
    weapon_bone_4, её двигает рука на перезарядке)

    Returns: папка копии
    """
    from src.services.smd_service import SMDService

    shutil.copytree(decomp_dir, out_dir, dirs_exist_ok=True)
    on_disk = {os.path.splitext(f)[0].lower(): f for f in os.listdir(out_dir)
               if f.lower().endswith('.smd')}
    for base, user_smd in part_models.items():
        name = on_disk.get(str(base).lower())
        if not name or not (user_smd and os.path.isfile(user_smd)):
            continue
        target = os.path.join(out_dir, name)
        try:
            SMDService.replace_model_sections(user_smd, target, target)
        except Exception as exc:   # noqa: BLE001 - в кадре останется игровая деталь
            logger.warning(f"[деталь] своя модель детали {name} не встала: {exc}")
    return out_dir
