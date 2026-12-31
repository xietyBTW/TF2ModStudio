"""
Текстуры сцены (от первого лица, на персонаже, насмешка) из архивов

У каждой части сцены свой `$cdmaterials`: оружие, руки, персонаж, шапка. Имя
ищется по папкам частей по очереди, найденное второй раз не ищется. Цикл был
скопирован в три воркера, и VPK мода знал только один из них: на персонаже
мод оставался с игровой текстурой
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Sequence, Tuple

from src.services import qc_skin_parser


def archives(mod_vpk: str, textures_vpk: str, misc_vpk: str) -> List[str]:
    """Где искать файлы сцены. Мод - первым: так его видит игра"""
    return [p for p in (mod_vpk, textures_vpk, misc_vpk) if p]


def resolve(resolver, groups: Iterable[Tuple[Sequence[str], Sequence[str]]]
            ) -> Tuple[Dict[str, str], Dict[str, dict]]:
    """({материал: png}, {материал: свойства}) по группам (имена, $cdmaterials)

    `resolver` - MaterialResolver сцены
    """
    textures: Dict[str, str] = {}
    hints: Dict[str, dict] = {}
    for names, cdmaterials in groups:
        left = [n for n in names if n not in textures]
        if not left:
            continue
        textures.update({n: png for n, png
                         in resolver.texture_map(left, list(cdmaterials)).items() if png})
        hints.update(resolver.render_map(left, list(cdmaterials)))
    return textures, hints


def blue(resolver, names: Iterable[str], directories: Iterable[str]) -> Dict[str, str]:
    """
    {КРАСНЫЙ материал меша: синий png} у чужих моделей сцены

    Меши названы по первой строке скинов, а картинку под этим именем вьювер
    берёт любую. Пара известна из `$texturegroup` модели, откуда меш; без
    синего файла материал остаётся красным, а не пустым
    """
    names, out = list(names), {}
    for directory in directories:
        model = qc_skin_parser.load_model(directory) if directory else None
        pairs = model.team_map if model else {}
        wanted = {n: pairs[n] for n in names if n not in out and pairs.get(n, n) != n}
        if wanted:
            found = resolver.texture_map(sorted(set(wanted.values())), list(model.cdmaterials))
            out.update({red: found[name] for red, name in wanted.items() if found.get(name)})
    return out
