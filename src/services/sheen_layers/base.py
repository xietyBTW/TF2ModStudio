"""
Слой узора блеска: общее для всех видов и их список

Новый вид слоя - один класс с `@register`: он описывает свои поля и рисует
яркость 0…1 в доле s движения (`draw`). Форма на странице, проверка узора и
плитка в списке слоёв берутся из этого же описания
"""

from __future__ import annotations

from typing import Dict, Tuple, Type

import numpy as np

from src.services.sheen_layers import fields as fl
from src.services.sheen_layers.modify import Finisher, eased, placement
from src.services.sheen_layers.plane import Plane

#: Все виды слоёв по порядку показа
KINDS: Dict[str, Type["Layer"]] = {}
#: Разделы списка «Новый слой»
SECTIONS = {
    "base": ("Основа", "Basics"), "shapes": ("Фигуры", "Shapes"),
    "nature": ("Стихии", "Elements"), "tech": ("Техника", "Tech"),
}


def register(cls: Type["Layer"]) -> Type["Layer"]:
    clash = {f[0] for f in cls.fields} & {f[0] for f in fl.COMMON}
    if clash:
        raise ValueError(f"поля слоя {cls.kind} заняты общими: {clash}")
    KINDS[cls.kind] = cls
    return cls


class Layer:
    """Слой, готовый к отрисовке: всё, что не зависит от кадра, считается
    один раз в `prepare`. Кадры спрашивают по порядку"""

    kind = ""
    label: Tuple[str, str] = ("", "")
    section = "base"
    fields: list = []
    #: Поля, которые видны сразу, остальные - в «Ещё настройки»
    main: tuple = ()
    #: Подписи вариантов, которые только у этого вида
    labels: dict = {}
    #: Умолчания, отличные от общих
    defaults: dict = {}
    #: Чем новый слой отличается от сохранённого без этих полей
    fresh: dict = {}
    #: Каким ещё он бывает, для «Вариантов»: [(подписи, {поле: значение или times})].
    #: Другие фигуры и рисунки (поля FORMS) страница добавит сама
    ideas: list = []
    #: Общие поля, от которых этот вид не меняется или пропадает: «Варианты»
    #: их ему не предлагают
    ignores: tuple = ()

    def __init__(self, spec: dict, h: int, w: int, aspect: float, seconds: float = 2.4) -> None:
        self.s = spec
        self.h, self.w, self.aspect = h, w, aspect
        self.plane = Plane(h, w, aspect)
        self.x, self.y = self.plane.x, self.plane.y
        self.repeat = int(spec.get("repeat", 1))
        #: Сколько секунд длится одно движение слоя (`seconds` - весь проход)
        self.seconds = seconds * (spec["end"] - spec["start"]) / self.repeat
        self.bounce = spec.get("bounce") == "back"
        if "angle" in spec:
            # Направление слоя за проход не меняется - проекции один раз,
            # а не на каждый кадр (на 256×1024 это половина всего расчёта)
            q, r, span = self.plane.along(float(spec["angle"]))
            self.motion = (q * span, r, span)
        #: Цвета самого слоя (3, h, w) для заливки «image»
        self.own_rgb = None
        self.prepare()
        self.place = placement(spec, self.plane)
        self.finish = Finisher(spec, self.plane)
        self._ready_colour()

    def prepare(self) -> None:
        """Всё, что не меняется от кадра к кадру"""

    def draw(self, s: float) -> np.ndarray:
        """Яркость 0…1 (h×w) в доле s движения"""
        return self.blank()

    def envelope(self, s: float, phase: float) -> float:
        """Общая яркость слоя в доле s его отрезка"""
        return self.fading(s) * float(self.s["power"])

    def fading(self, s: float) -> float:
        fade = float(self.s["fade"])
        return max(0.0, 1.0 if fade <= 0 else min(1.0, s / fade, (1 - s) / fade))

    def blank(self) -> np.ndarray:
        return np.zeros((self.h, self.w), np.float32)

    def frame(self, s: float) -> np.ndarray:
        """Яркость слоя в доле s его отрезка времени: плавность входа и
        выхода - по всему отрезку, движение - по `phase`"""
        phase = self.phase(s)
        lum = self.draw(phase)
        if self.place is not None:
            lum = self.place(lum)
        lum = self.finish(lum, s)
        k = self.envelope(s, phase)
        if self.s["flicker"]:
            k *= 1 - self.s["flicker"] * np.random.default_rng(int(s * 9973)).random()
        return lum * np.float32(k)

    def phase(self, s: float) -> float:
        """Доля движения слоя: за отрезок оно идёт `repeat` раз, «туда и
        обратно» - каждый второй раз назад"""
        if self.repeat > 1:
            x = s * self.repeat
            k = min(int(x), self.repeat - 1)
            s = 1 - (x - k) if self.bounce and k % 2 else x - k
        if self.s.get("reverse") == "yes":
            s = 1 - s
        return eased(self.s.get("ease", "even"), s)

    def moving(self, p: float) -> tuple:
        """(координата вдоль движения в высотах оружия, положение фронта)"""
        q, _r, span = self.motion
        margin = 0.6
        return q, -margin + (span + 2 * margin) * p

    # Цвет

    def _ready_colour(self) -> None:
        """Цвет, не зависящий от кадра, - один раз"""
        fill, stops = self.s.get("fill", "solid"), self.s["stops"]
        self.fixed = None
        if fill == "heat":
            self.table = fl.ramp(stops)
        elif fill == "flow":
            field = self.plane.along(float(self.s["gangle"]))[0]
            self.table = fl.ramp(stops, closed=True)
            self.field = (field * 255).astype(np.intp)
        elif fill == "space":
            field = self.plane.along(float(self.s["gangle"]))[0]
            self.fixed = np.ascontiguousarray(np.moveaxis(fl.gradient(stops, field), -1, 0))
        elif fill == "image" and self.own_rgb is not None:
            self.fixed = self.own_rgb
        elif fill != "time":
            self.fixed = fl.rgb(self.s["color"]).reshape(3, 1, 1)

    def colour(self, s: float, lum: np.ndarray) -> np.ndarray:
        """Цвет слоя каналом вперёд: (3, 1, 1) или (3, h, w). «По оружию» -
        градиент под углом `gangle`, «во времени» - по доле s отрезка слоя"""
        fill = self.s.get("fill")
        if fill == "image" and self.own_rgb is not None:
            return self.place(self.own_rgb) if self.place is not None else self.own_rgb
        if self.fixed is not None:
            return self.fixed
        if fill == "heat":
            return self.table[:, np.clip(lum * 255, 0, 255).astype(np.uint8)]
        shift = s * self.s["turns"]
        if fill == "flow":
            return self.table[:, (self.field - int(shift * 256)) % 256]
        return fl.gradient(self.s["stops"], np.array(s if shift <= s else shift % 1)).reshape(3, 1, 1)


def defaults(kind: str) -> dict:
    """Новый слой этого вида"""
    out = {"type": kind, "on": True, "start": 0.0, "end": 0.9}
    for key, _view, default, *_rest in fl.COMMON + KINDS[kind].fields:
        out[key] = [list(st) for st in default] if key == "stops" else default
    return {**out, **KINDS[kind].defaults}


def clean_layer(raw) -> dict | None:
    """Слой из присланного, None - не слой или неизвестного вида"""
    if not isinstance(raw, dict) or raw.get("type") not in KINDS:
        return None
    kind = raw["type"]
    raw = fl.upgrade(raw)
    layer = defaults(kind)
    layer["on"] = bool(raw.get("on", True))
    layer["start"], layer["end"] = fl.clean_span(raw, layer["start"], layer["end"])
    for field in fl.COMMON + KINDS[kind].fields:
        layer[field[0]] = fl.clean_value(field, raw)
    if layer["fill"] == "image" and kind != "image":
        layer["fill"] = "solid"
    if raw.get("label"):
        layer["label"] = str(raw["label"])[:40]
    return layer
