"""Краска косметики, вписанная в её VMT

Банку игра надевает на предмет, а у брелка и у рукава от первого лица предмета
нет: там краску держит сам материал
"""

from __future__ import annotations

import re
from typing import Any, Dict, Tuple

from src.services import vmt_parse

_BASE = re.compile(r'("?\$colortint_base"?\s+)("[^"\n]*"|\{[^}\n]*\}|\[[^\]\n]*\])', re.I)
_HEX = re.compile(r"^#[0-9a-f]{6}$")
_WHITE = {"$color": '"[1 1 1]"', "$color2": '"[1 1 1]"', "$colortint_base": '"{ 255 255 255 }"'}


def colors(raw: Any) -> Tuple[str, ...]:
    """Краска из работы: (RED, BLU) или пусто - без краски"""
    if not isinstance(raw, (list, tuple)):
        return ()
    found = [c.lower() for c in raw if isinstance(c, str) and _HEX.match(c.lower())]
    return (found[0], found[-1]) if found else ()


def paintable(vmt: str) -> bool:
    return "itemtintcolor" in vmt.lower() and bool(_BASE.search(vmt))


def painted(vmt: str, color: str) -> str:
    """VMT с краской вместо банки: прокси её ищет у предмета, а рисует игра
    `$colortint_base`, пока банки нет"""
    if not color or not paintable(vmt):
        return vmt
    from src.services.vmt_service import VMTService

    rgb = " ".join(str(int(color[i:i + 2], 16)) for i in (1, 3, 5))
    out = _BASE.sub(lambda m: f'{m.group(1)}"{{ {rgb} }}"', vmt, count=1)
    return VMTService._remove_vmt_blocks(out, "ItemTintColor", lambda body: True)


def unpainted(vmt: str) -> str:
    """VMT под свою картинку: её человек видит как есть, а краска игры легла бы на
    неё целиком"""
    from src.services import vmt_tint
    from src.services.vmt_service import VMTService

    return white(VMTService.without_paint(vmt) if vmt_tint.parse_tint(vmt) else vmt)


def white(vmt: str) -> str:
    """Цвет, вписанный в материал, - белым"""
    from src.services.vmt_spread import set_key

    had = vmt_parse.parse(vmt).root.params
    # У призрака (самосвет с френелем) чёрный $color2 и есть его вид
    for key in _WHITE if "selfillumfresnel" not in had else ():
        if key[1:] in had:
            vmt = set_key(vmt, key, _WHITE[key])
    return vmt


class Reader:
    """Читатель игры, где покрашенные материалы лежат рядом с игровыми: превью
    рисует их тем же MaterialResolver, что и остальные"""

    def __init__(self, reader, vmts: Dict[str, str]) -> None:
        self._reader = reader
        self._vmts = {name.lower(): text for name, text in vmts.items()}

    def find_vmt(self, cdmaterials, name: str):
        own = self._vmts.get(name.lower())
        return (f"materials/{name}.vmt", own) if own else self._reader.find_vmt(cdmaterials, name)

    def __getattr__(self, name: str):
        return getattr(self._reader, name)
