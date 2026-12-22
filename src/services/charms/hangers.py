"""
Поведение подвеса из его длины, вида и подвески

Человек задаёт только длину и вид, остальное выводится так же, как у
настоящего брелка:

- частота - от длины, как у маятника (тяжесть настоящая, physics.GRAVITY);
- длина маятника каждой кости - до центра масс всего, что висит ниже.
  Верхний шарнир двигает весь брелок, поэтому длинная цепь качается
  медленно. Движку это можно сказать: `length` в `$jigglebone` задаёт только
  виртуальный кончик, по которому кость ориентируется, а дочерние кости
  стоят на своих местах из позы покоя;
- запас изгиба всего подвеса - половина оборота (`REACH`): как бы ни
  повернули оружие, подвес дотягивается до низа. С меньшим запасом он
  торчит палкой вбок;
- подвеска висит на своей кости: она болтается на конце подвеса, а не
  продолжает его;
- характер - от вида: звенья цепи ходят свободно, шнурок пружинит и
  тормозит о воздух, кольцо коротко звякает.

Тяжёлая подвеска нижним звеньям изгиб не урезает, хотя настоящую цепь она и
натягивает: в игре цепь, натянутая в струну, выглядит палкой
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from src.services.charms import physics

#: Больше костей - сильнее хлыст, а на глаз уже не гибче
MAX_LINKS = 10
#: Общий изгиб подвеса вместе с подвеской, градусы
REACH = 180.0


@dataclass(frozen=True)
class HangerKind:
    """Вид подвеса: погонная масса (условная, против подвески), на что
    приходится кость и чем он отличается в движении (множители к ручкам)"""

    name: str
    density: float
    #: Длина одной кости. 0 - подвес не гнётся
    segment: float = 0.0
    #: Кость кратна шагу геометрии (звено цепи не режется костью); 0 - любая
    pitch: float = 0.0
    spring: float = 1.0         # упругость изгиба
    drag: float = 1.0           # затухание подвеса
    pace: float = 1.0           # быстрота
    dangle: float = 1.0         # затухание подвески на её шарнире
    #: Предел шарнира подвески, 0 - она одно целое с подвесом
    hinge: float = 45.0


#: Реестр видов. Новый вид - одна строка здесь и его сетка в rig
KINDS: Dict[str, HangerKind] = {
    "cord": HangerKind("cord", density=0.02, segment=0.8, spring=2.5, drag=1.5, pace=0.85,
                       hinge=30.0),
    "chain": HangerKind("chain", density=0.06, segment=0.78, pitch=0.39, spring=0.5, drag=0.8,
                        pace=1.1, dangle=0.6),
    "ring": HangerKind("ring", density=0.0, pace=1.2, drag=0.8, dangle=0.6),
    # Без подвеса: подвеска держится верхом прямо за точку
    "none": HangerKind("none", density=0.0, hinge=0.0),
}


@dataclass(frozen=True)
class Link:
    length: float               # от начала кости до следующей, у подвески 0
    jiggle: physics.Jiggle      # его length - до центра масс всего ниже


def pendant_mass(size: float) -> float:
    """Условная масса подвески по её полуразмеру (юниты): по объёму"""
    return max(0.0, float(size)) ** 3


def link_lengths(kind: HangerKind, length: float) -> List[float]:
    """Длины костей самого подвеса, без подвески"""
    if not kind.segment:
        return [0.0 if kind.name == "none" else length]
    count = max(1, min(MAX_LINKS, round(length / kind.segment)))
    if not kind.pitch:
        return [length / count] * count
    # Лишние звенья цепи - верхним костям: их длина кратна шагу, а вместе
    # они дают выбранную длину
    whole, extra = divmod(max(count, round(length / kind.pitch)), count)
    return [(whole + (i < extra)) * kind.pitch for i in range(count)]


def plan(kind_name: str, length: float, pendant_size: float,
         weight: float = 0.8, liveliness: float = 0.4, settle: float = 0.9,
         swing: Optional[float] = None) -> List[Link]:
    """Кости подвеса сверху вниз с параметрами `$jigglebone`, последней -
    кость подвески, если она болтается отдельно"""
    kind = KINDS[kind_name]
    hanger = link_lengths(kind, max(0.1, float(length)))
    lengths = hanger + ([0.0] if kind.hinge else [])
    loose = physics.looseness(swing)
    top = physics.MAX_LINK_ANGLE
    rest = (REACH - top - kind.hinge) / max(1, len(hanger) - 1)
    links = []
    for i, ln in enumerate(lengths):
        pendant = i == len(hanger)
        limit = kind.hinge if pendant else (top if i == 0 else rest)
        reach = _mass_center_below(kind, lengths[i:], pendant_size)
        links.append(Link(ln, physics.solve(
            reach, weight=weight, liveliness=liveliness, settle=settle,
            angle_limit=min(physics.MAX_LINK_ANGLE, limit * (1.0 if i == 0 else loose)),
            spring=kind.spring, drag=kind.dangle if pendant else kind.drag, pace=kind.pace)))
    return links


def _mass_center_below(kind: HangerKind, lengths: List[float], pendant_size: float) -> float:
    """Расстояние от шарнира до центра масс звеньев ниже него и подвески"""
    masses, top = [], 0.0
    for ln in lengths:
        masses.append((kind.density * ln, top + ln / 2))
        top += ln
    masses.append((pendant_mass(pendant_size), top + pendant_size))
    total = sum(m for m, _z in masses)
    if total <= 0:
        return top + pendant_size
    return sum(m * z for m, z in masses) / total
