"""
Какие материалы меняет стиль: {скин: {материал}} в PreviewSession.skin_chosen

Туда попадают двумя путями: игровые приходят с моделью (adopt_style_textures,
воркер присылает их уже после открытия предмета), свои человек добавляет «+».
Снятые им игровые помнятся отдельно (skin_dropped): иначе отмена до начала
стирала игровые вместе со своими, а повторное открытие возвращало снятые
"""

from typing import Any, Dict

from src.domain.preview import part_specs


def _game(p) -> Dict[int, set]:
    """Игровые материалы стилей: что меняет в стиле сама модель"""
    return {style: set(slot) for style, slot in p.textures.style_game_tex.items() if slot}


def forget(p) -> None:
    """Правок нет - стили такие, какими их сделала игра"""
    p.skin_chosen, p.skin_dropped = _game(p), {}


def apply(p, edits: Dict[str, Any]) -> None:
    """Выбор из работы или снимка истории поверх игровых"""
    for skin, mats in (edits.get('skin_chosen') or {}).items():
        p.skin_chosen.setdefault(int(skin), set()).update(mats or [])
    p.skin_dropped = {int(skin): set(mats) for skin, mats
                      in (edits.get('skin_dropped') or {}).items() if mats}
    for skin, mats in p.skin_dropped.items():
        p.skin_chosen.get(skin, set()).difference_update(mats)


def adopt(p, style: int, material: str) -> None:
    """Игровой материал стиля пришёл с моделью: снятый человеком не возвращаем"""
    if material not in p.skin_dropped.get(style, ()):
        p.skin_chosen.setdefault(style, set()).add(material)


def add(p, material: str) -> bool:
    """
    Добавляет материал в активный стиль - пустой карточкой под свою текстуру

    Только базовый материал модели: стиль переопределяет ЕГО, и имя должно
    совпадать, иначе в $texturegroup уедет строка, которой нет у модели
    """
    style = p.active_style
    if not style or material not in p.textures.material_names:
        return False
    p.skin_chosen.setdefault(style, set()).add(material)
    p.skin_dropped.get(style, set()).discard(material)
    return True


def drop(p, material: str) -> bool:
    """Убирает материал из стиля вместе с его текстурой - стиль вернёт базу"""
    style = p.active_style
    if not style:
        return False
    parts = p.textures.part_cards
    if material in parts:
        # Карточка материала части: снимается её правка стиля, и часть
        # показывает оригинал стиля исходного
        names = [material]
    else:
        chosen = p.skin_chosen.get(style) or set()
        if material not in chosen:
            return False
        chosen.discard(material)
        if material in p.textures.style_game_tex.get(style, {}):
            p.skin_dropped.setdefault(style, set()).add(material)
        # Материалы его частей уходят из стиля с ним: их карточек в стиле
        # больше не видно, а правка стиля уехала бы в сборку
        # Игровой оригинал стиля остаётся: это не правка, а карточку
        # прячет skin_chosen. Добавят обратно - карточка снова с ним
        names = [material, *(part for part, base in parts.items() if base == material)]
    for name in names:
        (p.textures.skin_overrides.get(style) or {}).pop(name, None)
        # Мазки и основа склейки этого стиля - тоже: следующая пересборка
        # вернула бы стилю снятую правку
        slot = part_specs.slot_key(name, style)
        p.part_textures.pop(slot, None)
        p.part_colors.pop(slot, None)
        p.part_bases.pop(slot, None)
    return True
