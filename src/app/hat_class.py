"""
Чья модель мультиклассовой шапки в кадре

Вещь одна, а модель у каждого класса своя: галстук разведчика и галстук
пулемётчика лежат по-разному. Правки текстур общие, меняется только геометрия
"""

from __future__ import annotations

from typing import Any, Dict


def to_edits_model(host) -> bool:
    """Правки вернулись, а сделаны они на модели другого класса: показываем её.
    True - модель сменилась"""
    p = host.preview
    if p.edits_model in ('', p.weapon_key) or p.edits_model not in host._hat_models.values():
        return False
    p.weapon_key = p.edits_model
    host._obj_path = ''
    host._bodygroups = {}
    return True


def show(host, tf2_class: str, lang: str = 'ru') -> Dict[str, Any]:
    """Показывает модель класса. {'error': …} - показать её нельзя"""
    p = host.preview
    models = {str(c).lower(): m for c, m in host._hat_models.items()}
    model = models.get((tf2_class or '').lower())
    if not model:
        return {'error': 'У этого класса нет своей модели предмета'}
    if model == p.weapon_key:
        return host.view_state()
    if p.custom_smd_path:
        return {'error': 'Со своей моделью в кадре она сама, класс выбирается «На персонаже»'}
    # Номера кусков - про треугольники модели, на которой их красили
    if p.tied_to_model():
        return {'error': 'Части размечены на модели другого класса. Другие классы видны '
                         '«На персонаже»'}
    with host._lock:
        p.weapon_key = model
        p.forget_parts_layout()
        host._obj_path = ''
        host._bodygroups = {}
    return host._reload_item(lang)
