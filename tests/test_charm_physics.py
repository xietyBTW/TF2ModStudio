"""Формулы брелка против шага движка (jigglebones.cpp, is_flexible с длиной)"""

import math

import pytest

from src.services.charms import physics


def _sub(a, b): return [a[i] - b[i] for i in range(3)]
def _add(a, b): return [a[i] + b[i] for i in range(3)]
def _mul(a, s): return [x * s for x in a]
def _dot(a, b): return sum(a[i] * b[i] for i in range(3))
def _norm(a):
    n = math.sqrt(_dot(a, a))
    return [x / n for x in a]


def simulate(j, forward, up, seconds, dt, tip=None, vel=None):
    """Дословно BuildJiggleTransformations: основание в нуле, цель неподвижна"""
    left = [up[1] * forward[2] - up[2] * forward[1],
            up[2] * forward[0] - up[0] * forward[2],
            up[0] * forward[1] - up[1] * forward[0]]
    goal = _mul(forward, j.length)
    tip = list(tip or goal)
    vel = list(vel or [0.0, 0.0, 0.0])
    trace = []
    for _ in range(int(seconds / dt)):
        acc = [0.0, 0.0, -j.tip_mass]
        err = _sub(goal, tip)
        yaw = j.stiffness * _dot(left, err) - j.damping * _dot(left, vel)
        pitch = j.stiffness * _dot(up, err) - j.damping * _dot(up, vel)
        acc = _add(acc, _add(_mul(left, yaw), _mul(up, pitch)))
        vel = _add(vel, _mul(acc, dt))
        tip = _add(tip, _mul(vel, dt))
        f = _norm(tip)
        tip = _mul(f, j.length)
        vel = _sub(vel, _mul(f, _dot(vel, f)))
        trace.append(tip)
    return trace


def _angle_from(direction, point):
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(_norm(point), direction)))))


def _equilibrium(alpha, g_ratio):
    """Корень G*sin(a - f) = sin(f)*cos(f) на [0, a] (касательные силы)"""
    lo, hi = 0.0, alpha
    for _ in range(60):
        mid = (lo + hi) / 2
        if g_ratio * math.sin(alpha - mid) > math.sin(mid) * math.cos(mid):
            lo = mid
        else:
            hi = mid
    return lo


@pytest.mark.parametrize("alpha", [30.0, 60.0, 80.0])
@pytest.mark.parametrize("weight", [0.0, 0.5, 1.0])
def test_sag_matches_equilibrium(alpha, weight):
    # Цель отклонена от низа на alpha: провис из равновесия касательных сил
    j = physics.solve(4.0, weight=weight, liveliness=0.4, settle=0.6)
    g_ratio = j.tip_mass / (j.stiffness * j.length)
    a = math.radians(alpha)
    forward = [math.sin(a), 0.0, -math.cos(a)]
    up = [math.cos(a), 0.0, math.sin(a)]
    tip = simulate(j, forward, up, 10.0, 1 / 120)[-1]
    assert _angle_from(forward, tip) == pytest.approx(
        math.degrees(_equilibrium(a, g_ratio)), abs=0.5)


def test_heavy_charm_hangs_nearly_straight_down():
    j = physics.solve(4.0, weight=1.0, settle=0.6)
    a = math.radians(60)
    tip = simulate(j, [math.sin(a), 0, -math.cos(a)], [math.cos(a), 0, math.sin(a)],
                   10.0, 1 / 120)[-1]
    assert _angle_from([0, 0, -1], tip) < 5.0


def test_period_and_decay_match_formulas():
    # Цель вниз, толчок вбок: частота sqrt(k + m/L), затухание exp(-zeta*w*t)
    j = physics.solve(3.0, weight=0.6, liveliness=0.4, settle=0.1)
    dt = 1 / 500
    trace = simulate(j, [0, 0, -1], [0, 1, 0], 3.0, dt, vel=[30.0, 0.0, 0.0])
    xs = [p[0] for p in trace]
    crossings = [i * dt for i in range(1, len(xs)) if xs[i - 1] > 0 >= xs[i]]
    period = (crossings[-1] - crossings[0]) / (len(crossings) - 1)
    zeta = j.damping / (2 * j.omega)
    damped = j.omega * math.sqrt(1 - zeta * zeta)
    assert period == pytest.approx(2 * math.pi / damped, rel=0.03)


def test_real_pendulum_feel():
    # Шнурок 6 см качается около 0,4 с, как настоящий
    j = physics.solve(3.0, weight=1.0, liveliness=0.4)
    assert 2 * math.pi / j.omega == pytest.approx(0.43, abs=0.08)


def test_short_link_is_slowed_but_stays_stable_at_20_fps():
    j = physics.solve(0.5, weight=0.6, liveliness=1.0, settle=0.3)
    assert j.slowed and j.omega == pytest.approx(physics.MAX_OMEGA)
    trace = simulate(j, [0, 0, -1], [0, 1, 0], 5.0, 1 / 20, vel=[20.0, 0.0, 0.0])
    assert _angle_from([0, 0, -1], trace[-1]) < 5.0


def test_angle_limit_never_above_90():
    assert physics.solve(3.0, angle_limit=120).angle_limit == 90.0


def test_qc_block_writes_every_value():
    text = physics.qc_block("charm0_1", physics.solve(3.0, angle_limit=60))
    for key in ("length", "tip_mass", "yaw_stiffness", "yaw_damping",
                "pitch_stiffness", "pitch_damping", "angle_constraint"):
        assert key in text
    assert "allow_length_flex" not in text


def test_strong_damping_stays_stable_at_20_fps():
    # Затухание тоже съедает запас устойчивости: (w*dt)² + 2*c*dt < 4
    j = physics.solve(0.5, weight=0.6, liveliness=1.0, settle=1.0)
    dt = physics.WORST_DT
    assert (j.omega * dt) ** 2 + 2 * j.damping * dt <= physics.STABILITY_BUDGET + 1e-9
    trace = simulate(j, [0, 0, -1], [0, 1, 0], 5.0, dt, vel=[20.0, 0.0, 0.0])
    assert _angle_from([0, 0, -1], trace[-1]) < 1.0


def test_kind_character_never_breaks_stability():
    for spring, drag, pace in ((2.5, 1.5, 0.85), (0.5, 0.6, 1.1), (1.0, 3.0, 2.0)):
        j = physics.solve(0.3, weight=0.6, liveliness=1.0, settle=1.0,
                          spring=spring, drag=drag, pace=pace)
        dt = physics.WORST_DT
        assert (j.omega * dt) ** 2 + 2 * j.damping * dt <= physics.STABILITY_BUDGET + 1e-9
