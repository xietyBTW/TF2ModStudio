"""Следы на коже: ожоги, ссадины, когти, швы, укусы

Каждый стиль получает (N, 4) цвет и блеск кожи и возвращает их же с рисунком
"""

from __future__ import annotations

import numpy as np

from src.services.arm_bare.looks.flash import AROUND, Flash
from src.services.arm_bare.looks.spot import Bent, Spot, step
from src.services.arm_bare.looks.strokes import turned

_RAGGED = Bent(0.70, 1, 0.44)


def mixed(skin: np.ndarray, color, share: np.ndarray, shine: float = 1.0) -> np.ndarray:
    """Кожа, поверх которой с силой `share` лежит цвет, `shine` - во сколько раз он блестит сильнее"""
    out, at = skin.copy(), np.flatnonzero(share)
    part, share = skin[at], share[at, None]
    part[:, :3] += (np.asarray(color, np.float32) - part[:, :3]) * share
    part[:, 3:] *= 1 + (shine - 1) * share
    out[at] = part
    return out


def toned(skin: np.ndarray, times, share: np.ndarray, shine: float = 1.0) -> np.ndarray:
    """То же, но цвет считается от самой кожи: `times` - во сколько раз она другая по каналам"""
    out, at = skin.copy(), np.flatnonzero(share)
    out[at] *= 1 + (np.array([*times, shine], np.float32) - 1) * share[at, None]
    return out


def burns(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Поджигатель: зажившие пятна рубцов, бледные тяжи и тёмный край"""
    ragged = spot.noise(0.70, 1)
    scar = step(spot.noise(3.13, 0) + 0.16 * (ragged - 0.5), 0.46, 0.60)
    # Тяжи: тонкие линии там, где шум переходит через середину
    web = 1 - step(np.abs(spot.noise(0.96, 2, _RAGGED) - 0.5), 0.0, 0.34)
    inside = (0.15 + 0.7 * web + 0.4 * (spot.noise(0.26, 3) - 0.5)).clip(0, 1.1)[:, None]
    deep, high = np.array([0.98, 0.72, 0.78]), np.array([1.10, 0.95, 1.04])
    look = 1 + (deep + (high - deep) * inside - 1) * scar[:, None]
    look = look * (1 + (np.array([0.88, 0.72, 0.74]) - 1) * (4 * scar * (1 - scar))[:, None] * 0.7)
    return skin * np.column_stack([look, 1 + 0.5 * scar]).astype(np.float32)


def brawl(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Разведчик, младший из восьми братьев: сбитые костяшки, синяки и пластыри"""
    ragged = spot.noise(0.35, 4)
    bruises = (3.4, 1.4, 1.3, True), (8.3, -1.2, 1.6, True), (4.9, -1.6, 1.4, False), (8.8, 1.2, 1.2, False)
    for x, y, size, left in spot.near(bruises, (1.2, 0.9, 0.3, 0), 1):
        away = np.hypot(spot.along - x, spot.turn * spot.far - y) / size + 0.7 * (spot.noise(0.9, 5) - 0.5)
        here = spot.left == left
        skin = toned(skin, (0.98, 1.00, 0.78), step(-away, -1.15, -0.6) * here * 0.5)
        skin = toned(skin, (0.66, 0.55, 0.80), step(-away, -0.8, -0.1) * here * 0.75)
    fist = spot.pick((None, True, False), 2)
    scraped = step(-spot.knuckle, -1.0, -0.35) * (fist is None or spot.left == fist)
    skin = toned(skin, (1.0, 0.66, 0.62), scraped * 0.8)
    skin = mixed(skin, (112, 26, 22), step(scraped * (0.35 + ragged), 0.62, 0.80) * 0.85, 1.4)
    crossed, apart, alone = [(5.9, 0.1, 38), (5.9, 0.1, -42)], [(5.1, 0.5, 68), (7.6, -0.3, 12)], [(6.6, 0.0, 80)]
    for kind, (ways, left) in enumerate((((crossed, apart, alone), True), ((apart, alone, crossed), False)), 3):
        places = spot.near(spot.pick(ways, kind), (0.7, 0.7, 25), kind + 2, True)
        skin = _taped(skin, spot, _plasters(places), left)
    return skin


def _plasters(places) -> tuple:
    cloth, pad, holes = Flash(), Flash(), Flash()
    for x, y, angle in places:
        cloth.line(turned([(-1.05, 0), (1.05, 0)], (x, y), angle), 0.95)
        pad.shape(turned([(-0.42, -0.36), (0.42, -0.36), (0.42, 0.36), (-0.42, 0.36)], (x, y), angle))
        for way in (-1, 1):
            for row in (-0.24, 0.0, 0.24):
                for far in (0.66, 0.90, 1.14):
                    holes.dot(turned([(way * far, row)], (x, y), angle)[0], 0.045)
    return cloth, pad, holes


def _taped(skin: np.ndarray, spot: Spot, tape: tuple, left: bool) -> np.ndarray:
    cloth, pad, holes = tape
    skin = toned(skin, (0.62, 0.56, 0.56), cloth.soft(0.10).on(spot, left) * 0.8)
    skin = mixed(skin, (214, 160, 116), cloth.on(spot, left) * 0.96, 0.4)
    skin = mixed(skin, (232, 188, 148), pad.soft(0.05).on(spot, left) * 0.8)
    return mixed(skin, (150, 100, 70), holes.on(spot, left) * 0.8)


def claws(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Пулемётчик из сибирской глуши: старые следы медвежьей лапы"""
    fingers = spot.pick(((0.78, 1.0, 0.94, 0.66), (0.62, 0.90, 1.0, 0.92, 0.60), (0.84, 1.0, 0.74)), 1)
    for kind, (paws, left) in enumerate((([(5.2, 0.0, 24, 1.0)], True), ([(3.6, 0.6, -28, 0.72), (8.0, -0.4, 18, 0.8)], False)), 2):
        cut = Flash()
        slant = spot.pick((1, -1), kind + 2)
        for x, y, angle, size in spot.near(paws, (0.5, 0.5, 10, 0.08), kind):
            for n, long in enumerate(fingers):
                way = np.linspace(-1, 1, 160)
                dots = np.column_stack([way * 3.3 * long + 0.25 * n, (n - (len(fingers) - 1) / 2) * 0.92 + 0.42 * way ** 2])
                wide = 0.46 * size * (1 - np.abs(way) ** 2.4) ** 0.8 * (1 + 0.15 * np.sin(way * 23 + n * 2) * np.sin(way * 9))
                cut.taper(np.array(turned(dots, (x, y), angle * slant, size)), wide + 0.02)
        skin = _scarred(skin, spot, cut, left)
    return skin


def _scarred(skin: np.ndarray, spot: Spot, cut: Flash, left: bool, pale: float = 1.0) -> np.ndarray:
    """Старый рубец: красноватый вокруг, тёмный по краю и бледный гладкий посередине"""
    usual = np.median(skin[:, :3], 0)
    halo, edge, core = (cut.soft(size).on(spot, left, 0.12) for size in (0.22, 0.07, 0.05))
    skin = toned(skin, (0.98, 0.80, 0.80), step(halo, 0.05, 0.6) * 0.7)
    skin = toned(skin, (0.74, 0.58, 0.60), step(edge, 0.10, 0.5) * 0.7)
    rough = 0.80 + 0.6 * (spot.noise(0.22, 6) - 0.5)
    return mixed(skin, usual + (255 - usual) * [0.18, 0.26, 0.26], step(core, 0.45, 0.95) * rough * pale, 1.6)


def stitches(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Медик, что оперирует кого угодно: швы, а между ними кожа будто с другой руки"""
    x = np.linspace(-AROUND / 2, AROUND / 2, 200)
    (first, last, bend), = spot.near([(2.3, 8.6, 0.0)], (0.3, 0.6, np.pi), 1)
    wave = 0.22 * np.sin(x / AROUND * 2 * np.pi * 3 + bend) + 0.10 * np.sin(x / AROUND * 2 * np.pi * 7 + 1)
    low, high = np.column_stack([first + wave, x]), np.column_stack([last - wave, x])
    way = np.linspace(-1, 1, 80)
    long = np.column_stack([2.0 * way, 0.35 * np.sin(way * 2.4)])
    slant = np.column_stack([2.4 * way, spot.pick((1, -1), 2) * (1.25 * way - 0.2 * way ** 2)])
    (a, b), = spot.near([(5.45, 0.2)], (0.3, 0.8), 3)
    (c, d, turn), = spot.near([(6.2, -0.2, 0.0)], (0.2, 0.6, 12), 4)
    other = spot.left & (spot.along > first + _at(spot, wave)) & (spot.along < last - _at(spot, wave))
    skin = toned(skin, spot.pick(((0.84, 0.96, 0.98), (0.74, 0.70, 0.68), (1.06, 1.12, 1.10)), 5), other.astype(np.float32))
    long, slant = (np.array(turned(path, *at)) for path, at in ((long, ((a, b),)), (slant, ((c, d), turn))))
    for path, band, left in ((low, True, True), (high, True, True), (long, False, True), (slant, False, False), (low, True, False)):
        skin = _sewn(skin, spot, path, band, left)
    return skin


def _at(spot: Spot, wave: np.ndarray) -> np.ndarray:
    return np.interp(spot.turn, np.linspace(-np.pi, np.pi, len(wave)), wave)


def _sewn(skin: np.ndarray, spot: Spot, path: np.ndarray, band: bool, left: bool) -> np.ndarray:
    cut, thread, holes = Flash(), Flash(), Flash()
    cut.line(path, 0.11)
    run = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    count = round(run[-1] / 0.62)
    for n in range(count):
        at = np.array([np.interp((n + 0.5) / count * run[-1], run, path[:, k]) for k in (0, 1)])
        ahead = np.array([np.interp((n + 0.6) / count * run[-1], run, path[:, k]) for k in (0, 1)]) - at
        across = np.array([-ahead[1], ahead[0]]) / np.linalg.norm(ahead) * 0.36
        lean = ahead / np.linalg.norm(ahead) * (0.10 if n % 2 else -0.06)
        thread.line([at - across - lean, at + across + lean], 0.085)
        for end in (at - across - lean, at + across + lean):
            holes.dot(end, 0.085)
    sore = np.maximum(cut.soft(0.28).on(spot, left, band=band) * 2.2, holes.soft(0.10).on(spot, left, band=band)).clip(0, 1)
    skin = toned(skin, (1.0, 0.66, 0.66), sore * 0.75)
    skin = mixed(skin, (84, 22, 22), cut.soft(0.02).on(spot, left, band=band) * 0.9, 1.4)
    return mixed(skin, (24, 22, 30), np.maximum(thread.on(spot, left, band=band), holes.on(spot, left, band=band)) * 0.94)


def bites(skin: np.ndarray, spot: Spot) -> np.ndarray:
    """Снайпер, проживший жизнь в буше: пасть крокодила на левой руке, змея на правой"""
    teeth = Flash()
    rng = spot.dice(1) if spot.seed else np.random.default_rng(3)
    (x, y, angle, size), = spot.near([(5.2, 0.0, 0.0, 1.0)], (0.6, 0.5, 28, 0.12), 2)
    for jaw in (-1, 1):
        for n, turn in enumerate(np.radians(np.linspace(14, 150, 8) + rng.uniform(-4, 4, 8))):
            at = -2.9 * np.cos(turn), jaw * (0.25 + 1.40 * np.sin(turn))
            deep = n % 3 == 1
            long = (0.58 if deep else 0.36) * rng.uniform(0.85, 1.25)
            way = np.linspace(-1, 1, 40)
            dots = turned(np.column_stack([way * long, 0 * way]), at, np.degrees(np.arctan2(jaw * np.sin(turn), -np.cos(turn))))
            teeth.taper(np.array(turned(dots, (x, y), angle, size)), (0.44 if deep else 0.32) * (1 - way ** 2) ** 0.5 * (0.62 - 0.38 * way) + 0.02)
    skin = _scarred(skin, spot, teeth, True, 0.7)
    fangs, swollen = Flash(), Flash()
    for x, y, angle in spot.near(spot.pick(([(3.7, 0.05, 0)], [(3.4, 0.7, 0), (5.2, -0.8, 60)]), 3), (0.5, 0.5, 40), 4):
        swollen.dot((x, y), 0.8)
        for fang in turned([(-0.10, -0.37), (0.05, 0.37)], (x, y), angle):
            fangs.dot(fang, 0.13)
    near = swollen.soft(0.4).on(spot, False)
    skin = toned(skin, (0.78, 0.60, 0.74), near * (0.55 + 0.5 * spot.noise(0.5, 7)))
    skin = mixed(skin, (66, 16, 20), fangs.soft(0.02).on(spot, False) * 0.95, 1.3)
    graze = Flash()
    scratches = (7.6, -0.5, 14, 1.5), (7.9, 0.0, 9, 1.2), (7.3, 0.55, 17, 0.9)
    for x, y, angle, size in spot.near(scratches, (0.6, 0.6, 30, 0.2), 5, True):
        way = np.linspace(-1, 1, 60)
        graze.taper(np.array(turned(np.column_stack([way * size, 0.08 * way ** 2]), (x, y), angle)), 0.13 * (1 - way ** 2) + 0.01)
    return _scarred(skin, spot, graze, False)
