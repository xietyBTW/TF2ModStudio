"""Поведение подвеса выводится из длины, вида и подвески"""

import math

import pytest

from src.services.charms import hangers, physics


def _period(link):
    return 2 * math.pi / link.jiggle.omega


def test_longer_hanger_swings_slower():
    periods = [_period(hangers.plan("cord", length, 0.5)[0]) for length in (3, 6, 10)]
    assert periods == sorted(periods) and periods[-1] > periods[0] * 1.4


def test_longer_hanger_gets_more_links_up_to_the_cap():
    counts = [len(hangers.plan("cord", length, 0.5)) for length in (1, 3, 6, 20)]
    # Последняя кость - у подвески
    assert counts == [2, 5, 9, hangers.MAX_LINKS + 1]


def test_chain_bones_hold_whole_links():
    pitch = hangers.KINDS["chain"].pitch
    links = hangers.plan("chain", 5.0, 0.4)
    assert sum(link.length for link in links) == pytest.approx(5.0, abs=pitch / 2)
    for link in links:
        assert link.length / pitch == pytest.approx(round(link.length / pitch))


def test_top_link_reaches_the_mass_center_below():
    # Шарнир двигает всё ниже: верхний качается медленно, у нижнего звена
    # маятник короче всех
    links = hangers.plan("chain", 6.0, 0.5, liveliness=0.0, settle=0.3)
    pace = [link.jiggle.omega for link in links]
    assert pace == sorted(pace) and pace[0] < pace[-1]


@pytest.mark.parametrize("size", [0.2, 0.45, 1.6, 3.0])
@pytest.mark.parametrize("kind", ["cord", "chain"])
def test_hanger_bends_down_however_the_weapon_is_turned(kind, size):
    """Изгиба хватает на пол-оборота при любой подвеске: тяжёлая модель
    оставляла нижним звеньям по 5°, и цепь торчала палкой"""
    for length in (3, 5, 9, 20):
        limits = [link.jiggle.angle_limit for link in hangers.plan(kind, length, size)]
        assert sum(limits) == pytest.approx(hangers.REACH)
        assert min(limits) > 8


def test_no_link_risks_a_flip_at_the_widest_swing():
    for kind in hangers.KINDS:
        for length in (0.3, 2, 5, 20):
            assert all(link.jiggle.angle_limit <= physics.MAX_LINK_ANGLE
                       for link in hangers.plan(kind, length, 0.4, swing=1.0))


def test_each_kind_moves_its_own_way():
    def top(kind):
        return hangers.plan(kind, 6.0, 1.6, weight=0.5, settle=0.3)[0].jiggle
    chain, cord = top("chain"), top("cord")
    # Цепь дольше бренчит и свободнее, шнурок пружинит
    assert chain.damping / chain.omega < cord.damping / cord.omega
    assert chain.tip_mass / chain.stiffness > cord.tip_mass / cord.stiffness


def test_pendant_dangles_on_its_own_bone():
    ring = hangers.plan("ring", 4.0, 1.6, liveliness=0.0, settle=0.3)
    assert [link.length for link in ring] == [4.0, 0.0]
    assert ring[0].jiggle.omega < ring[1].jiggle.omega
    # Без подвеса болтаться нечему: держится верхом
    assert [link.length for link in hangers.plan("none", 5.0, 0.6)] == [0.0]
