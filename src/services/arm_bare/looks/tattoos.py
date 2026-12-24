"""Наколки и краска на коже: самодельные, кельтский узор, чертёж, шифр"""

from __future__ import annotations

import numpy as np

from src.services.arm_bare.looks.flash import AROUND, Flash, turned
from src.services.arm_bare.looks.spot import Spot, step
from src.services.arm_bare.looks.wounds import mixed, toned

_BLUE, _BLACK, _WOAD = (38, 48, 72), (30, 28, 36), (62, 122, 168)
#: Буквы чертами, как их бьют иглой сами себе: клетка 1 x 1
_LETTERS = {"M": [[(0, 1), (0, 0), (0.5, 0.6), (1, 0), (1, 1)]], "A": [[(0, 1), (0.5, 0), (1, 1)], [(0.22, 0.62), (0.78, 0.62)]],
            "G": [[(1, 0.15), (0.6, 0), (0.1, 0.2), (0, 0.6), (0.3, 1), (0.9, 0.95), (1, 0.55), (0.6, 0.55)]],
            "O": [[(0.5, 0), (0.05, 0.3), (0.05, 0.7), (0.5, 1), (0.95, 0.7), (0.95, 0.3), (0.5, 0)]],
            "T": [[(0, 0), (1, 0.03)], [(0.5, 0), (0.48, 1)]],
            "S": [[(0.95, 0.12), (0.5, 0), (0.08, 0.22), (0.5, 0.5), (0.95, 0.75), (0.5, 1), (0.02, 0.88)]],
            "B": [[(0.05, 1), (0.05, 0), (0.75, 0.05), (0.8, 0.4), (0.1, 0.5), (0.9, 0.55), (0.9, 0.95), (0.05, 1)]],
            "C": [[(0.95, 0.15), (0.5, 0), (0.08, 0.3), (0.08, 0.7), (0.5, 1), (0.95, 0.85)]],
            "E": [[(0.9, 0), (0.08, 0.03), (0.05, 1), (0.92, 0.97)], [(0.06, 0.5), (0.7, 0.48)]],
            "I": [[(0.5, 0), (0.48, 1)]], "K": [[(0.08, 0), (0.05, 1)], [(0.9, 0), (0.1, 0.55), (0.95, 1)]],
            "N": [[(0.05, 1), (0.08, 0), (0.9, 1), (0.92, 0)]], "U": [[(0.05, 0), (0.08, 0.75), (0.5, 1), (0.9, 0.75), (0.95, 0)]],
            "R": [[(0.05, 1), (0.05, 0), (0.8, 0.08), (0.8, 0.45), (0.1, 0.52), (0.95, 1)]],
            "Y": [[(0.05, 0), (0.5, 0.5), (0.95, 0)], [(0.5, 0.5), (0.48, 1)]], "Z": [[(0.05, 0), (0.95, 0.02), (0.05, 0.98), (0.95, 1)]], " ": []}
_WORDS = "MAGGOTS", "SUN TZU", "AMERICA", "ROCKET", "BOOM", "NO MERCY"
_MORSE = {"A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.", "G": "--.", "H": "....", "I": "..", "L": ".-..",
          "M": "--", "N": "-.", "O": "---", "P": ".--.", "R": ".-.", "S": "...", "T": "-", "U": "..-", "Y": "-.--", " ": " "}
#: Первое - его слова из ролика о нём
_CIPHERS = "MA PETITE CHOU FLEUR ", "GENTLEMEN ", "RIGHT BEHIND YOU ", "SURPRISE "


def inked(skin: np.ndarray, spot: Spot, color, share: np.ndarray, fresh: float = 0.8) -> np.ndarray:
    """Краска под кожей: местами выцвела, и сквозь неё видно саму кожу"""
    worn = 0.78 + 0.5 * (spot.noise(0.5, 8) - 0.5) + 0.5 * (spot.noise(0.16, 9) - 0.5)
    return mixed(skin, color, share * worn.clip(0, 1) * fresh)


def homemade(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Солдат, не взятый ни в одну армию: награды он придумал и набил себе сам"""
    medal, red = Flash(), Flash()
    for n in range(spot.pick((3, 2, 1), 1)):
        medal.line([(8.2 + n * 0.75, -1.5), (9.2 + n * 0.75, 0.0), (8.15 + n * 0.75, 1.45)], 0.30)
    medal.line([(2.0, -0.72), (4.0, -0.75), (4.5, 0.0), (4.0, 0.75), (2.05, 0.7), (2.0, -0.72)], 0.13)
    red.shape([(2.05, -0.30), (4.3, -0.28), (4.45, 0.0), (4.3, 0.28), (2.05, 0.28)])
    medal.ring((5.9, 0.0), 1.35, 0.15)
    medal.ring((5.9, 0.0), 1.08, 0.07)
    spot.pick((_medal_star, _rocket, _helmet), 2)(medal, (5.9, 0.0))
    word, text = Flash(), spot.pick(_WORDS, 3)
    first = 5.55 - len(text) / 2 + 0.15
    for n, letter in enumerate(text):
        for stroke in _LETTERS[letter]:
            word.line([(first + n * 1.0 + x * 0.74, -0.62 + 0.06 * (n % 3) + y * 1.25) for x, y in stroke], 0.17)
    word.line([(first - 0.1, 1.05), (5.2, 0.98), (first + len(text) - 0.3, 1.10)], 0.10)
    for x in spot.pick(((2.9, 5.5, 8.1), (5.5,), (4.2, 6.8)), 4):
        word.shape(_star((x, -1.45), 0.48))
    skin = inked(skin, spot, (128, 34, 36), red.on(spot, True, 0.3), 0.6)
    skin = inked(skin, spot, _BLUE, medal.on(spot, True, 0.3))
    return inked(skin, spot, _BLUE, word.on(spot, False, 0.3))


def _medal_star(flash: Flash, at) -> None:
    flash.shape(_star(at, 0.92))


def _rocket(flash: Flash, at) -> None:
    flash.shape(turned([(-0.45, -0.21), (0.40, -0.21), (0.70, -0.13), (0.95, 0.0), (0.70, 0.13), (0.40, 0.21), (-0.45, 0.21)], at, -35))
    for side in (-1, 0, 1):
        flash.shape(turned([(0.0, side * 0.2), (-0.45, side * 0.56), (-0.62, side * 0.56), (-0.45, side * 0.2)], at, -35))
        flash.line(turned([(-0.60, side * 0.16), (-0.95 + 0.12 * abs(side), side * 0.2)], at, -35), 0.08)


def _helmet(flash: Flash, at) -> None:
    dome = np.radians(np.linspace(180, 360, 24))
    flash.shape(turned(np.column_stack([0.74 * np.cos(dome), 0.80 * np.sin(dome)]), (at[0], at[1] + 0.32)))
    flash.line(turned([(-0.86, 0.42), (0.86, 0.42)], at), 0.16)


def _star(at, size: float) -> list:
    turn = np.radians(np.arange(10) * 36)
    far = np.where(np.arange(10) % 2, 0.42, 1.0)
    return turned(np.column_stack([np.cos(turn) * far, np.sin(turn) * far]), at, 180, size)


def knots(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Подрывник из Аллапула: кельтская плетёнка синей вайдой, как у пиктов"""
    band = Flash()
    low, high = spot.pick((((0.68, 5), (0.85, 4)), ((0.80, 4), (0.70, 6)), ((0.60, 7), (0.95, 3))), 1)
    toothed = spot.pick((True, False), 2)
    for middle, (wide, rounds) in ((2.2, low), (9.0, high)):
        _braid(band, middle, wide, rounds)
        for side in (-1, 1):
            edge = middle + side * (wide + 0.42)
            band.line([(edge, -AROUND), (edge, AROUND)], 0.16)
            # Зубцы только наружу, между полосами место знаку
            for n in range(rounds * 4 if toothed and (side > 0) == (middle > 5) else 0):
                y = (n + 0.5) / (rounds * 4) * AROUND - AROUND / 2
                half = AROUND / rounds / 8 * 0.8
                band.shape([(edge + side * 0.16, y - half), (edge + side * 0.70, y), (edge + side * 0.16, y + half)])
    spiral = Flash()
    way = np.linspace(0.5, 2.6 * np.pi, 120)
    (y, lean), = spot.near([(0.0, 30)], (0.6, 60), 3)
    count, growth, curl = spot.pick(((3, 0.088, 1), (4, 0.074, 1), (3, 0.088, -1), (4, 0.074, -1)), 4)
    for arm_ in range(count):
        at, = turned([(0.86, 0)], (5.6, y), arm_ * 360 / count + lean)
        out = np.column_stack([np.cos(way), curl * np.sin(way)]) * (way * growth)[:, None]
        spiral.taper(np.array(turned(out, at, arm_ * 360 / count)), np.full(len(way), 0.21))
    spiral.ring((5.6, y), 1.72, 0.16)
    skin = inked(skin, spot, _WOAD, band.on(spot, None, 0.06, True), 0.9)
    return inked(skin, spot, _WOAD, spiral.on(spot, None, 0.06), 0.9)


def _braid(band: Flash, middle: float, wide: float, rounds: int) -> None:
    """Плетёнка из трёх прядей. Прядь идёт по очереди сверху и снизу, четверть витка каждый
    раз: сначала рисуются нижние куски, потом верхние, и те вырезают вокруг себя просвет"""
    for over in (False, True):
        for strand in range(3):
            for quarter in range(-1, rounds * 4 + 4):
                if (quarter % 2 == 0) != over:
                    continue
                phase = np.linspace(quarter, quarter + 1, 25) * np.pi / 2
                turn = (phase - strand * 2 * np.pi / 3) / rounds
                dots = np.column_stack([middle + wide * np.sin(phase), turn / (2 * np.pi) * AROUND - AROUND / 2])
                if over:
                    band.line(dots[3:-3], 0.56, 0, True)
                band.line(dots, 0.36)


def blueprint(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Инженер, десять лет на нефтяных вышках и одиннадцать учёных степеней: чертёж шестерни
    об одиннадцати зубьях и мазут на руках"""
    left, right = Flash(), Flash()
    (big, spin), = spot.near([(6.3, 0.0)], (0.4, 16), 1)
    _gear(left, (big, 0.0), 1.75, 11, spin)
    teeth, small, low = spot.pick(((7, 1.0, -0.9), (9, 1.05, 0.7), (6, 0.8, -0.3)), 2)
    _gear(left, (big - 3.15, low), small, teeth, 14)
    _ruler(left, 2.4)
    left.line([(big - 2.2, -2.25), (big + 2.2, -2.25)], 0.08)
    for x, way in ((big - 2.2, 1), (big + 2.2, -1)):
        left.shape([(x, -2.25), (x + way * 0.32, -2.36), (x + way * 0.32, -2.14)])
        left.line([(x, -2.5), (x, 0.0)], 0.06)
    spot.pick((_triangle, _wrench, _spring), 3)(right)
    _ruler(right, 1.7)
    for flash, side in ((left, True), (right, False)):
        skin = inked(skin, spot, (26, 52, 116), flash.on(spot, side, 0.05), 0.98)
    smear = Flash()
    for x, y in spot.near([(9.0, 1.9), (2.6, 2.9), (7.0, -4.6), (11.5, -1.0)], (1.4, 1.4), 4):
        for n in range(3):
            way = np.linspace(-1, 1, 60)
            smear.taper(np.array(turned(np.column_stack([way * (1.5 - 0.25 * n), 0.55 * n - 0.2 * way ** 2]), (x, y), 24)),
                        0.42 * (1 - way ** 2) ** 0.5 + 0.02)
    grain = step(spot.noise(0.55, 10) + 0.5 * (spot.noise(0.16, 11) - 0.5), 0.25, 0.75)
    dirty = step(spot.noise(1.1, 12) + 0.3 * (spot.noise(0.3, 13) - 0.5), 0.45, 0.85) * step(-spot.along, 0.0, 2.5)
    return toned(skin, (0.30, 0.27, 0.26), np.maximum(smear.soft(0.10).on(spot) * grain * 0.75, dirty * 0.6), 1.6)


def _triangle(flash: Flash) -> None:
    flash.line([(1.8, 1.1), (8.2, 1.1), (8.2, -1.5), (1.8, 1.1)], 0.15)
    flash.line([(7.7, 1.1), (7.7, 0.6), (8.2, 0.6)], 0.09)
    turn = np.radians(np.linspace(0, -22, 30))
    flash.line(np.column_stack([1.8 + 1.9 * np.cos(turn), 1.1 + 1.9 * np.sin(turn)]), 0.09)
    _gear(flash, (6.55, 0.15), 0.62, 9)


def _wrench(flash: Flash) -> None:
    turn = np.radians(np.linspace(35, 158, 30))
    top = [*np.column_stack([1.15 * np.cos(turn), 1.15 * np.sin(turn)]).tolist(), (-4.6, 0.42)]
    jaw = [(0.94, 0.66), (0.25, 0.42), (0.02, 0.0)]
    for side in (-1, 1):
        flash.line([(7.6 + x, -0.2 + side * y) for x, y in (jaw[::-1] + top)], 0.15)
    end = np.radians(np.linspace(90, 270, 24))
    flash.line(np.column_stack([3.0 + 0.45 * np.cos(end), -0.2 + 0.42 * np.sin(end)]), 0.15)
    flash.ring((3.25, -0.2), 0.16, 0.09)
    flash.line([(4.0, -0.2), (6.0, -0.2)], 0.07)


def _spring(flash: Flash) -> None:
    flash.line([(1.8, -0.2), (2.6, -0.2), *((2.6 + n * 0.42, -0.2 + (0.95 if n % 2 else -0.95)) for n in range(1, 11)), (7.2, -0.2),
                (7.6, -0.2)], 0.15)
    flash.line([(7.6, -1.3), (8.7, -1.3), (8.7, 0.9), (7.6, 0.9), (7.6, -1.3)], 0.15)
    for n in range(4):
        flash.line([(7.6, -0.75 + n * 0.55), (8.15, -1.3 + n * 0.55)], 0.07)
    flash.line([(1.8, -1.2), (1.8, 0.8)], 0.15)


def _gear(flash: Flash, at, size: float, teeth: int, turn: float = 0.0) -> None:
    pitch = 360 / teeth
    rim = [(r * np.cos(np.radians(n * pitch + a)), r * np.sin(np.radians(n * pitch + a))) for n in range(teeth)
           for a, r in ((-0.30 * pitch, 1.0), (-0.18 * pitch, 1.24), (0.18 * pitch, 1.24), (0.30 * pitch, 1.0), (0.5 * pitch, 1.0))]
    flash.line(turned(rim + rim[:1], at, turn, size), 0.16)
    flash.ring(at, size * 0.74, 0.08)
    flash.ring(at, size * 0.28, 0.13)
    for n in range(3):
        flash.line(turned([(0.32, 0), (0.72, 0)], at, turn + n * 120, size), 0.13)
    for angle in (0, 90):
        flash.line(turned([(-1.45, 0), (1.45, 0)], at, angle, size), 0.05)


def _ruler(flash: Flash, y: float) -> None:
    flash.line([(1.0, y), (10.0, y)], 0.09)
    for n in range(37):
        flash.line([(1.0 + n / 4, y), (1.0 + n / 4, y + (0.42 if n % 4 == 0 else 0.28 if n % 2 == 0 else 0.16))], 0.07)


def cipher(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Шпион: азбука Морзе витками вокруг руки"""
    flash, unit, pitch = Flash(), 0.30, spot.pick((0.86, 1.10, 0.74), 1)
    text = [_MORSE[letter] for letter in spot.pick(_CIPHERS, 2)]
    at, n = AROUND * spot.pick((0.0, 0.25, 0.5, 0.75), 3), 0
    while at / AROUND * pitch < 8.6:
        for sign in text[n % len(text)]:
            long = {"-": 3, ".": 1, " ": 2}[sign] * unit
            if sign != " ":
                _coiled(flash, at, long - 0.15, pitch)
            at += long + unit
        at += 2 * unit
        n += 1
    fade = step(spot.along, 0.9, 1.3) * step(-spot.along, -10.2, -9.6)
    return inked(skin, spot, _BLACK, flash.on(spot, None, 0.03, True) * fade, 0.92)


def _coiled(flash: Flash, start: float, long: float, pitch: float) -> None:
    """Черта на витке. У края эскиза она продолжается с другой стороны"""
    turns = np.floor(start / AROUND)
    y = np.array([start, start + long]) - (turns + 0.5) * AROUND
    x = 1.2 + np.array([start, start + long]) / AROUND * pitch
    for over in (0, 1):
        flash.line(list(zip(x, y - over * AROUND)), 0.20)


