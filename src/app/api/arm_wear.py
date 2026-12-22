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
def add_arm_wear(fields: Optional[Dict[str, object]] = None, lang: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.add(fields or {}, _lang(lang))


@endpoint
def update_arm_wear(index: int = 0, fields: Optional[Dict[str, object]] = None,
                    lang: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.update(int(index), fields or {}, _lang(lang))


@endpoint
def remove_arm_wear(index: int = 0, lang: str = '') -> Dict[str, object]:
    from src.app.session import session
    return session().arms.remove(int(index), _lang(lang))


@endpoint
def arm_wear_classes(key: str = '') -> Dict[str, object]:
    """На руки каких классов ложится шапка каталога: {classes: [...]}"""
    from src.app.session import session
    from src.services.arm_wear import catalog

    paths = session().tf2_paths()
    if 'error' in paths or not key:
        return {'classes': []}
    return {'classes': catalog.classes(key, paths['root'], paths['misc_vpk'])}
