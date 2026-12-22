"""
Параметры `$jigglebone` брелка из четырёх ручек панели

Движок (jigglebones.cpp, source-sdk-2013) ведёт кончик кости одной формулой:

    a = -tip_mass * Z_мира + k * e_поперёк - c * v_поперёк
    v += a*dt; tip += v*dt          один шаг за кадр

Масса в ней не участвует: `tip_mass` - это само ускорение тяжести. Из
равновесия кончика на сфере радиуса L выходит главная величина
G = m / (k*L): насколько тяжесть сильнее пружины (при горизонтальной
цели sin(отклонения) = G). Частота малых качаний w² = k + m/L, затухание
c = 2*zeta*w. Шаг полунеявного Эйлера с затуханием устойчив при
(w*dt)² + 2*c*dt < 4, а ниже 20 к/с игра физику выключает сама, поэтому
считаем на dt = 1/20 с запасом

Кончик живёт в мировых осях, и затухание тормозит его скорость в мире, а не
относительно оружия. Для брелка бег игрока - это ветер в 300 юнитов/с: у
маятника короче юнита точка крепления за кадр уезжает дальше кончика, он
висит на пределе угла и скачет через него. Поэтому `length` в QC не
настоящая, а мнимая длина (`carried_length`): частоту качания m/L она не
меняет, а сдвиг точки крепления поворачивает брелок слабее во столько раз,
во сколько она длиннее настоящей

Предел угла каждого звена (`angle_constraint`) убирает переворот подвески:
`left = goalUp x forward` ломается, когда звено подходит к оси up, а это 90°
от цели. Он же держит хлыст цепочки: звено подхватывает рывок родителя и
усиливает его. Сколько изгиба достаётся звену, решает hangers.plan
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

#: 9,81 м/с² при масштабе персонажей TF2 (1 юнит около 1,9 см)
GRAVITY = 520.0
#: Худший шаг кадра: ниже 20 к/с (cl_jiggle_bone_framerate_cutoff) физики нет
WORST_DT = 1.0 / 20.0
#: w*dt не больше 1 на худшем шаге
MAX_OMEGA = 20.0
#: Запас под 4 в условии устойчивости (w*dt)² + 2*c*dt < 4
STABILITY_BUDGET = 3.0
#: Дальше звено подходит к оси up ближе 45° и на анимациях шпиона начинает
#: переворачиваться (замер на 4 звеньях при 60°)
MAX_LINK_ANGLE = 45.0

WEIGHT_RANGE = (0.5, 8.0)       # G
LIVELINESS_RANGE = (0.6, 1.6)   # множитель частоты против настоящего маятника
SETTLE_RANGE = (0.05, 0.4)      # zeta
#: Бег среднего класса, юнитов/с
RUN_SPEED = 300.0
#: На сколько градусов ровный бег отклоняет брелок, от спокойного к живому
RUN_TILT_RANGE = (4.0, 32.0)
#: Затухание вместе с характером вида: больше - устойчивый шаг уже не качается
MAX_ZETA = 0.9
LOOSE_RANGE = (0.5, 1.5)        # множитель изгиба звеньев ниже верхнего


@dataclass(frozen=True)
class Jiggle:
    """Числа для QC; `slowed` - пришлось замедлить ради устойчивости.
    `length` - мнимая длина маятника, подвес короче неё"""

    length: float
    tip_mass: float
    stiffness: float
    damping: float
    angle_limit: Optional[float] = None
    slowed: bool = False

    @property
    def omega(self) -> float:
        return math.sqrt(self.stiffness + self.tip_mass / self.length)


def _lerp(span, t: float) -> float:
    t = min(1.0, max(0.0, float(t)))
    return span[0] + (span[1] - span[0]) * t


def knobs(weight: float, liveliness: float, settle: float):
    """Ручки 0..1 -> (G, s, zeta). Тяжесть по степени: на глаз шаг ровный"""
    lo, hi = WEIGHT_RANGE
    return (lo * (hi / lo) ** min(1.0, max(0.0, weight)),
            _lerp(LIVELINESS_RANGE, liveliness),
            _lerp(SETTLE_RANGE, settle))


def looseness(swing: Optional[float]) -> float:
    """Ручка размаха (0..1) -> множитель изгиба, None - как задумано у вида"""
    return 1.0 if swing is None else _lerp(LOOSE_RANGE, swing)


def max_omega(zeta: float) -> float:
    """Наибольшая частота, при которой шаг WORST_DT ещё устойчив с затуханием"""
    by_damping = (-2.0 * zeta + math.sqrt(4.0 * zeta * zeta + STABILITY_BUDGET)) / WORST_DT
    return min(MAX_OMEGA, by_damping)


def carried_length(length: float, omega: float, zeta: float, liveliness: float) -> float:
    """Мнимая длина маятника, при которой ровный бег отклоняет его на угол из
    RUN_TILT_RANGE: снос c*V уравновешен тяжестью m*sin(угла), m = w²*L"""
    tilt = math.radians(_lerp(RUN_TILT_RANGE, liveliness))
    return max(length, 2.0 * zeta * RUN_SPEED / (omega * math.sin(tilt)))


def solve(length: float, weight: float = 0.8, liveliness: float = 0.4,
          settle: float = 0.9, angle_limit: Optional[float] = None, *,
          spring: float = 1.0, drag: float = 1.0, pace: float = 1.0) -> Jiggle:
    """Параметры одной jiggle-кости, `length` - от неё до центра масс подвески.
    `spring`, `drag`, `pace` - характер вида подвеса поверх ручек"""
    length = max(0.1, float(length))
    g_ratio, speed, zeta = knobs(weight, liveliness, settle)
    g_ratio, speed, zeta = g_ratio / spring, speed * pace, min(MAX_ZETA, zeta * drag)
    tip_mass = GRAVITY * speed * speed
    stiffness = tip_mass / (g_ratio * length)
    omega = math.sqrt(stiffness + tip_mass / length)
    limit = max_omega(zeta)
    slowed = omega > limit
    if slowed:
        # m и k вместе: G и zeta те же, брелок просто медленнее
        scale = (limit / omega) ** 2
        tip_mass, stiffness, omega = tip_mass * scale, stiffness * scale, limit
    carried = carried_length(length, omega, zeta, liveliness)
    tip_mass, length = tip_mass * carried / length, carried
    if angle_limit is not None:
        # Больше 90° движок читает как 90° (2π - acos в BuildJiggleTransformations)
        angle_limit = min(90.0, max(1.0, float(angle_limit)))
    return Jiggle(length=length, tip_mass=tip_mass, stiffness=stiffness,
                  damping=2.0 * zeta * omega, angle_limit=angle_limit, slowed=slowed)


def qc_block(bone: str, jiggle: Jiggle) -> str:
    """Блок `$jigglebone`. Все числа явно: умолчания studiomdl (жёсткость 100,
    длина 10) брелку не подходят"""
    lines = [
        f'$jigglebone "{bone}"',
        "{",
        "\tis_flexible",
        "\t{",
        f"\t\tlength {jiggle.length:.3f}",
        f"\t\ttip_mass {jiggle.tip_mass:.2f}",
        f"\t\tyaw_stiffness {jiggle.stiffness:.3f}",
        f"\t\tyaw_damping {jiggle.damping:.3f}",
        f"\t\tpitch_stiffness {jiggle.stiffness:.3f}",
        f"\t\tpitch_damping {jiggle.damping:.3f}",
    ]
    if jiggle.angle_limit is not None:
        lines.append(f"\t\tangle_constraint {jiggle.angle_limit:.2f}")
    lines += ["\t}", "}"]
    return "\n".join(lines) + "\n"
