"""Формат PCF: DMX-атрибуты <-> JSON, элементы модулей, ключ материала

Общий слой, на котором стоят все соавторы документа: сами они друг о
друге не знают, а этот модуль знают все"""

import re
from typing import Any, Callable, Dict, Optional, Tuple

from src.shared.logging_config import get_logger

logger = get_logger(__name__)

try:
    from srctools.dmx import Attribute, Element, ValueType
    SRCTOOLS_AVAILABLE = True
except ImportError:
    SRCTOOLS_AVAILABLE = False
    Attribute = Element = ValueType = None  # type: ignore


#: Группы модулей внутри определения системы частиц
MODULE_GROUPS = (
    "renderers", "operators", "initializers", "emitters", "forces", "constraints",
)


#: Служебные поля - их не показываем и не даём удалять
SERVICE_ATTRS = ("functionname", "name", "id")


def norm_mat(name: str, ext: str = ".vmt") -> str:
    """Материал -> нормализованный rel-путь под materials/ (effects/crit.vmt)

    Ключ для сопоставления материалов с разным регистром и разделителями.
    Задвоенные разделители схлопываются: в PCF стока встречается
    `effects\\\\crit` (а у эффекта из мастерской - задвоенные во ВСЕХ
    сегментах), и без этого `effects//crit.vmt` считался бы другим материалом,
    которого в архиве нет - крит-эффект оставался без текстуры
    """
    n = re.sub(r"[\\/]+", "/", (name or "").strip()).strip("/").lower()
    if not n:
        return ""
    if not n.endswith(ext):
        n += ext
    if n.startswith("materials/"):
        n = n[len("materials/"):]
    return n


# Конвертация атрибутов DMX -> JSON

def _color(attr) -> list:
    c = attr.val_color
    return [c.r, c.g, c.b, c.a]


#: {тип DMX: (имя типа в JSON, как прочитать значение)}. Элементы, матрицы и
#: двоичные данные движку превью не нужны
_SCALARS: Dict[Any, Tuple[str, Callable]] = {} if not SRCTOOLS_AVAILABLE else {
    ValueType.COLOR: ("color", _color),
    ValueType.BOOL: ("bool", lambda a: a.val_bool),
    ValueType.INTEGER: ("integer", lambda a: a.val_int),
    ValueType.FLOAT: ("float", lambda a: a.val_float),
    ValueType.TIME: ("time", lambda a: a.val_float),
    ValueType.STRING: ("string", lambda a: a.val_str),
    ValueType.VEC2: ("vec2", lambda a: list(a.val_vec2)),
    ValueType.VEC3: ("vec3", lambda a: list(a.val_vec3)),
    ValueType.VEC4: ("vec4", lambda a: list(a.val_vec4)),
}
_ARRAYS: Dict[Any, Tuple[str, Callable]] = {} if not SRCTOOLS_AVAILABLE else {
    ValueType.FLOAT: ("float_array", lambda a: list(a.iter_float())),
    ValueType.INTEGER: ("int_array", lambda a: list(a.iter_int())),
}
_GROUP_KEYS = frozenset((*MODULE_GROUPS, "children"))


def element_attrs_to_json(el) -> Dict[str, dict]:
    """Все скалярные атрибуты элемента -> {имя: {"t","v"}} (модульные группы пропускаются)"""
    out: Dict[str, dict] = {}
    for key, attr in zip(el.keys(), el.values()):
        if key in _GROUP_KEYS:
            continue
        found = (_ARRAYS if attr.is_array else _SCALARS).get(attr.type)
        if found is not None:
            out[key] = {"t": found[0], "v": found[1](attr)}
    return out


def module_to_json(el) -> dict:
    """Модуль (оператор/инициализатор/...) -> JSON с functionName и атрибутами"""
    attrs = element_attrs_to_json(el)
    # srctools хранит имена атрибутов в нижнем регистре
    fn = attrs.get("functionname", {}).get("v") or el.name
    return {"functionName": fn, "name": el.name, "attrs": attrs}


def attr_from_json(name: str, tv: dict) -> Optional["Attribute"]:
    """{"t","v"} из systems_json -> Attribute (None - неизвестный тип/битое значение)"""
    t, v = tv.get("t"), tv.get("v")
    try:
        if t == "color":
            r, g, b, a = (list(v) + [255])[:4]
            return Attribute.color(name, int(r), int(g), int(b), int(a))
        if t == "vec3":
            return Attribute.vec3(name, [float(x) for x in v])
        if t == "vec2":
            return Attribute.vec2(name, [float(x) for x in v])
        if t == "vec4":
            return Attribute.vec4(name, [float(x) for x in v])
        if t == "bool":
            return Attribute.bool(name, bool(v))
        if t == "integer":
            return Attribute.int(name, int(v))
        if t == "time":
            return Attribute.time(name, float(v))
        if t == "float":
            return Attribute.float(name, float(v))
        if t == "string":
            return Attribute.string(name, str(v))
        if t == "float_array":
            return Attribute.array(name, ValueType.FLOAT,
                                   [float(x) for x in v])
        if t == "int_array":
            return Attribute.array(name, ValueType.INTEGER,
                                   [int(x) for x in v])
    except (TypeError, ValueError) as exc:
        logger.warning(f"Вставка атрибута {name}={v!r}: {exc}")
    return None


def copy_module(el) -> "Element":
    """Отвязанная копия модуля: все атрибуты копируются по значению

    Ключ - ОРИГИНАЛЬНОЕ имя атрибута (el.keys() отдаёт casefold-ключи,
    присваивание по ним затирало бы регистр имён в файле)"""
    new = Element(el.name, el.type)
    for attr in el.values():
        new[attr.name] = attr.copy()
    return new


def module_fn(mod) -> str:
    """functionName модуля (нижний регистр) с фолбэком на имя элемента"""
    fn = ""
    if "functionname" in mod:
        try:
            fn = mod["functionname"].val_str
        except Exception:
            fn = ""
    return (fn or mod.name or "").strip().lower()


def make_module(function_name: str, element_type: str, attrs: list) -> "Element":
    """Модуль из functionName и готовых Attribute"""
    el = Element(function_name, element_type)
    el["functionName"] = Attribute.string("functionName", function_name)
    for attr in attrs:
        el[attr.name] = attr
    return el
