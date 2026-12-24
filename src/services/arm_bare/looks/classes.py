"""Второй вид кожи у каждого класса, по его истории

Обычная кожа - номер 0 в отметке, эта - 1. Чего в игре не показано, то лишь вариант:
под костюмом пиромана никто не бывал
"""

from __future__ import annotations

from typing import Callable, Dict, NamedTuple

import numpy as np

from src.services.arm_bare.looks import tattoos, wounds
from src.services.arm_bare.looks.spot import Spot


class Look(NamedTuple):
    name: str                       # на кнопке, перевод в strings.js
    paint: Callable[[np.ndarray, Spot], np.ndarray]


LOOKS: Dict[str, Look] = {
    "scout": Look("После драки", wounds.brawl),
    "soldier": Look("С наколками", tattoos.homemade),
    "pyro": Look("С ожогами", wounds.burns),
    "demoman": Look("Кельтский узор", tattoos.knots),
    "heavy": Look("Следы медведя", wounds.claws),
    "engineer": Look("С чертежами", tattoos.blueprint),
    "medic": Look("Со швами", wounds.stitches),
    "sniper": Look("С укусами", wounds.bites),
    "spy": Look("С шифром", tattoos.cipher),
}
