"""Косметика на руках от первого лица: список в работе и каталог"""

from __future__ import annotations

from typing import Dict, Optional

from src.app.api._common import _lang, endpoint


@endpoint
def arm_wear_list() -> Dict[str, object]:
    from src.app.session import session
    return session().arms.wears()


@endpoint
def arm_wear_catalog(lang: str = '') -> Dict[str, object]:
    """Косметика, которая закрывает руки открытого класса"""
    from src.app.session import session
    return session().arms.catalog(_lang(lang))


@endpoint
def add_arm_wear(fields: Optional[Dict[str, object]] = None, late: bool = False,
                 lang: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.add(fields or {}, _lang(lang), late=bool(late))


@endpoint
def update_arm_wear(index: int = 0, fields: Optional[Dict[str, object]] = None,
                    late: bool = False, lang: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.update(int(index), fields or {}, _lang(lang), late=bool(late))


@endpoint
def remove_arm_wear(index: int = 0, lang: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.remove(int(index), _lang(lang))


@endpoint
def arm_skin_sketches() -> Dict[str, object]:
    from src.app.session import session
    return session().arms.sketches()


@endpoint
def arm_add_sketch(path: str = '') -> Dict[str, object]:
    """Картинка человека - в эскизы наколок"""
    from src.app.session import session
    return session().arms.add_sketch(str(path))


@endpoint
def arm_hide_sketch(key: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.hide_sketch(str(key))


@endpoint
def arm_skin_kit(seed: int = 0, have: str = '') -> Dict[str, object]:
    """Из чего кожа рук сложена: пока её правят, складывает страница"""
    from src.app.session import session
    return session().arms.skin_kit(int(seed), str(have))


@endpoint
def arm_skin_layer(name: str = '', shuffle: int = 0) -> Dict[str, str]:
    from src.app.session import session
    return {'path': session().arms.skin_layer(str(name), int(shuffle))}


@endpoint
def arm_skin_pens() -> Dict[str, object]:
    """Чем рисует кисть по коже: шум, перья и цвета"""
    from src.app.session import session
    return session().arms.skin_pens()


@endpoint
def arm_skin_ready(lang: str = '') -> Dict[str, object]:
    """Руки в кадре - со своей кожей, ещё пустой"""
    from src.app.session import session
    return session().arms.ready_skin(_lang(lang))


@endpoint
def arm_skin_sprite(sketch: str = '') -> Dict[str, str]:
    from src.app.session import session
    return {'path': session().arms.skin_sprite(str(sketch))}


@endpoint
def arm_skin_room() -> Dict[str, object]:
    """Где на руках видно голую кожу: новая наколка встаёт туда"""
    from src.app.session import session
    return session().arms.skin_room()


@endpoint
def arm_skin_paint(lang: str = '') -> Dict[str, object]:
    """Картинка кожи по последним правкам. Готова - событие materials"""
    from src.app.session import session
    return session().arms.paint_skin(_lang(lang))


@endpoint
def arm_wear_classes(key: str = '') -> Dict[str, object]:
    """На руки каких классов ложится шапка каталога: {classes: [...]}"""
    from src.app.session import session
    from src.services.arm_wear import catalog

    paths = session().tf2_paths()
    if 'error' in paths or not key:
        return {'classes': []}
    return {'classes': catalog.classes(key, paths['root'], paths['misc_vpk'])}
