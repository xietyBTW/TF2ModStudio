"""
Готовые узоры блеска: с них начинают в конструкторе, их же форма эффекта
ставит на оружие без конструктора (`p_<ключ>` в имени маски)

Ключ - латиница без цифр и знаков: он стоит в имени файла маски
"""

from __future__ import annotations

from typing import Dict

from src.services.sheen_layers import KINDS, defaults


def _l(kind: str, **kw) -> dict:
    return {**defaults(kind), **kw}


def _p(ru: str, en: str, *layers: dict, **finish) -> dict:
    return {"label": (ru, en), "spec": {"layers": list(layers), **({"finish": finish} if finish else {})}}


def _run(*colours: str, turns: int = 1) -> dict:
    """Бегущий градиент"""
    last = max(1, len(colours) - 1)
    return {"fill": "flow", "turns": turns, "stops": [[i / last, c] for i, c in enumerate(colours)]}


#: Цвета под рукой у каждого слоя
COLOURS = ("#ffffff", "#ffc93c", "#ff8a33", "#ff4d4d", "#ff66b3", "#b366ff",
           "#3fd8ff", "#2a6bff", "#4dff80", "#000000")
#: Наборы цветов на весь узор. Цвета одного набора уживаются в одной гамме
#: (sheen_palette), иначе половина слоёв пропала бы в игре
PALETTES: Dict[str, dict] = {
    "fire": {"label": ("Огонь", "Fire"), "colours": ["#ff4d1f", "#ff8a33", "#ffc93c", "#fff3c4"]},
    "gold": {"label": ("Золото", "Gold"), "colours": ["#b8741a", "#ffc93c", "#ffe9a8", "#ffffff"]},
    "sunset": {"label": ("Закат", "Sunset"), "colours": ["#b366ff", "#ff66b3", "#ff8a33", "#ffc93c"]},
    "candy": {"label": ("Конфеты", "Candy"), "colours": ["#ff66b3", "#ffb3d9", "#c98bff", "#ffffff"]},
    "blood": {"label": ("Кровь", "Blood"), "colours": ["#7a0c0c", "#c81414", "#ff4d4d", "#ff9a7a"]},
    "magic": {"label": ("Магия", "Magic"), "colours": ["#7a2aff", "#b366ff", "#ff6bff", "#ffd6ff"]},
    "ice": {"label": ("Лёд", "Ice"), "colours": ["#1746ff", "#2a9bff", "#3fd8ff", "#6ff0ff"]},
    "toxic": {"label": ("Токсин", "Toxic"), "colours": ["#0f7a2a", "#2aff5e", "#4dff80", "#5effd0"]},
    "ocean": {"label": ("Океан", "Ocean"), "colours": ["#0b2a6b", "#1570c9", "#1fc7c7", "#4dffc3"]},
    "night": {"label": ("Ночь", "Night"), "colours": ["#000000", "#101f5c", "#2a6bff", "#3fd8ff"]},
}
#: Цвета купленного блеска (c_tf_player.cpp), у командного их два
GAME_SHEENS = [
    ("team", ("Командный блеск", "Team Shine"), "#c8140f", "#2862c8"),
    ("daffodil", ("Надгробный нарцисс", "Deadly Daffodil"), "#f2ac0a", ""),
    ("manndarin", ("Манндарин", "Manndarin"), "#ff4b05", ""),
    ("green", ("Злобный зеленый", "Mean Green"), "#64ff0a", ""),
    ("emerald", ("Изумрудная зависть", "Agonizing Emerald"), "#28ff46", ""),
    ("violet", ("Лиловое злорадство", "Villainous Violet"), "#6914ff", ""),
    ("hotrod", ("Горячая штучка", "Hot Rod"), "#ff1eff", ""),
]
#: Узор игры - только в конструкторе: у эффекта он свой («game»), без нашей маски
GAME_PRESET = {"label": KINDS["game"].label, "spec": {"layers": [_l("game")]}}
PRESETS: Dict[str, dict] = {
    "classic": _p("Одна полоса", "One stripe", _l("stripe", width=0.5)),
    "double": _p("Две полосы", "Two stripes", _l("stripe", count=2, spacing=0.8, trail=0.25, width=0.4)),
    "running": _p("Бегущие полосы", "Running stripes",
                  _l("stripe", count=8, spacing=0.45, trail=0, width=0.12, soft=0.6, angle=20)),
    "pulse": _p("Вспышка", "Flash", _l("flash")),
    "sparkle": _p("Искры", "Sparkles", _l("sparkle", count=80)),
    "comet": _p("Комета с искрами", "Comet with sparkles",
                _l("stripe", width=0.2, end=0.7),
                _l("sparkle", count=50, size=0.04, start=0.15, end=0.9)),
    "mist": _p("Дымка", "Mist", _l("clouds", scale=4, density=0.5)),
    "rings": _p("Кольца", "Rings", _l("rings", count=4, width=0.16, glow=0.4)),
    "meet": _p("Навстречу", "Head-on", _l("stripe", width=0.35, mirror="x", ease="in", end=0.6),
               _l("rings", count=2, width=0.12, start=0.5, end=1.0, ease="out", glow=0.6)),
    "honeycomb": _p("Соты", "Honeycomb", _l("grid", size=0.28, inside=0.45, width=1.0, glow=0.3)),
    "scales": _p("Чешуя", "Scales", _l("grid", form="scales", size=0.3, inside=0.6, line=0.12, width=1.2)),
    "vortex": _p("Вихрь", "Vortex", _l("rays", arms=3, twist=1.2, speed=1.5, end=1.0)),
    "sunburst": _p("Лучи", "Sunburst", _l("rays", arms=12, width=0.45, speed=0.4, end=1.0)),
    "flame": _p("Пламя", "Fire", _l("fire", end=1.0)),
    "inferno": _p("Огонь по стволу", "Barrel fire",
                  _l("fire", angle=180, height=0.5, size=0.35, speed=3, end=1.0, glow=0.3),
                  _l("sparkle", count=60, size=0.03, color="#ffc93c")),
    "storm": _p("Гроза", "Storm", _l("lightning", count=2, rate=5, end=1.0),
                _l("clouds", scale=4, density=0.35, power=0.35)),
    "underwater": _p("Блики воды", "Water glints", _l("water", end=1.0)),
    "plasma": _p("Плазма", "Plasma", _l("plasma", end=1.0, crisp=0.1)),
    "rainbow": _p("Радуга", "Rainbow", _l("fill", end=1.0, **_run(
        "#ff4d4d", "#ffc93c", "#ffff66", "#ff66b3", "#b366ff", turns=2))),
    "sunset": _p("Закат", "Sunset", _l("plasma", scale=1.6, speed=0.5, end=1.0, fill="space", stops=[
        [0.0, "#b366ff"], [0.35, "#ff66b3"], [0.7, "#ff8a33"], [1.0, "#ffc93c"]])),
    "dissolve": _p("Растворение", "Dissolve", _l("dissolve", end=1.0, glow=0.5)),
    "stars": _p("Звездопад", "Starfall", _l("shapes", count=18, size=0.22, angle=20, speed=1.5, echo=0.35)),
    "hearts": _p("Сердца", "Hearts", _l("shapes", form="heart", count=16, size=0.28, angle=270, speed=0.8,
                                        spin=0, color="#ff66b3")),
    "snowfall": _p("Снегопад", "Snowfall", _l("shapes", form="snow", count=26, size=0.18, angle=90, speed=0.8,
                                             spin=0.4, sway=0.12, end=1.0)),
    "speed": _p("Скорость", "Speed lines", _l("streaks", count=40, speed=4)),
    "heartbeat": _p("Пульс", "Heartbeat", _l("wave", cycles=3, end=1.0, glow=0.6)),
    "equalizer": _p("Эквалайзер", "Equalizer", _l("equalizer", end=1.0)),
    "matrix": _p("Цифровой дождь", "Digital rain", _l("matrix", end=1.0, glow=0.3)),
    "hologram": _p("Голограмма", "Hologram", _l("glitch", count=6, power=0.7, end=1.0, color="#3fd8ff"),
                   _l("flash", pulses=2, grain=0.6, scan=0.8, color="#3fd8ff", end=1.0)),
    "life": _p("Игра «Жизнь»", "Game of Life", _l("life", end=1.0)),
    "ticker": _p("Бегущая строка", "Ticker", _l("text", text="KILLSTREAK", end=1.0)),
}
