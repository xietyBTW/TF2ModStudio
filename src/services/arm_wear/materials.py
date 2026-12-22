"""Материалы косметики в модели рук: свои копии игровых VMT, красные и синие

Копия нужна, чтобы вписать краску: банку игра надевает на предмет, а у модели
рук предмета нет. Текстуры остаются игровыми
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Sequence, Tuple

from src.services.arm_wear.garment import Garment, read
from src.services.arm_wear.model import Wear
from src.services.item_paint import Reader, painted
from src.shared.logging_config import get_logger
from src.shared.skin_rows import blue_row

logger = get_logger(__name__)

#: Внутри папка класса: вещь для всех классов в двух модах красят по-разному
ROOT = "models\\tf2sg_arms"
PREFIX = "tf2sg_arm"
_NAME_LENGTH = 40
#: Материал без VMT в игре: серая ткань вместо чёрно-фиолетовых клеток
_PLAIN = ('"VertexLitGeneric"\n{\n\t"$basetexture" "models/player/items/all_class/white"\n'
          '\t"$cloakPassEnabled" "1"\n\t"Proxies"\n\t{\n\t\t"invis"\n\t\t{\n\t\t}\n\t}\n}\n')


@dataclass
class Fabrics:
    """VMT по именам и строки скина: красная и синяя, столбцы общие"""
    vmts: Dict[str, str] = field(default_factory=dict)
    red: List[str] = field(default_factory=list)
    blue: List[str] = field(default_factory=list)

    @property
    def rows(self) -> List[List[str]]:
        return [self.red, self.blue] if self.red else []


def names(number: int, used: Sequence[str]) -> Dict[str, str]:
    """{материал косметики: его имя в модели рук}, `number` - номер вещи"""
    return {mesh: f"{PREFIX}{number}_{column}_" + re.sub(r"\W+", "_", mesh.lower()).strip("_")[:_NAME_LENGTH]
            for column, mesh in enumerate(used)}


def weave(used: Mapping[int, Sequence[str]], wears: Sequence[Wear], reader) -> Fabrics:
    """Материалы одетых вещей: `used` - что вернул build.dress"""
    from src.services.material_resolver import MaterialResolver

    fabrics = Fabrics()
    resolver = MaterialResolver(reader, "")
    for number, meshes in used.items():
        wear = wears[number]
        cloth = read(reader, wear.model)
        red, blue = cloth.row(wear.row), cloth.row(blue_row(cloth.skins, wear.row))
        paints = wear.paint or ("", "")
        for mesh, name in names(number, meshes).items():
            sides = [painted(source_vmt(resolver, reader, cloth, look.get(mesh) or mesh), paint)
                     for look, paint in ((red, paints[0]), (blue, paints[1]))]
            fabrics.vmts[name] = sides[0]
            fabrics.red.append(name)
            fabrics.blue.append(name if sides[0] == sides[1] else f"{name}_blue")
            fabrics.vmts[fabrics.blue[-1]] = sides[1]
    return fabrics


def source_vmt(resolver, reader, garment: Garment, material: str) -> str:
    found = resolver.describe(garment.paths.get(material, material), list(garment.cdmaterials))
    raw = reader.read(found.vmt_path) if found.vmt_path else None
    if not raw:
        logger.warning(f"[руки] у материала {material} нет VMT в игре")
        return _PLAIN
    return raw.decode("utf-8", "replace")


def looks(fabrics: Fabrics, reader, out_dir: str) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, dict]]:
    """Для превью: ({материал: красная картинка}, {он же: синяя}, свойства)"""
    from src.services.material_resolver import MaterialResolver

    resolver = MaterialResolver(Reader(reader, fabrics.vmts), out_dir)
    shown = resolver.texture_map(list(fabrics.vmts), [])
    red = {r: shown[r] for r in fabrics.red if r in shown}
    blue = {r: shown[b] for r, b in zip(fabrics.red, fabrics.blue) if b in shown}
    return red, blue, resolver.render_map(fabrics.red, [])
