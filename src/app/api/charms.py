"""Брелки на оружии: список в работе, добавить, изменить, снять"""

from __future__ import annotations

from typing import Dict, List, Optional

from src.app.api._common import endpoint


@endpoint
def charms_list() -> Dict[str, object]:
    from src.app.session import session
    return session().charms.charms()


@endpoint
def add_charm(anchor: Optional[List[float]] = None,
              fields: Optional[Dict[str, object]] = None) -> Dict[str, object]:
    """Брелок в точке модели (оси Source), остальное - по умолчанию или из `fields`"""
    from src.app.session import session
    return session().charms.add(anchor or [], fields)


@endpoint
def update_charm(index: int = 0, fields: Optional[Dict[str, object]] = None) -> Dict[str, object]:
    from src.app.session import session
    return session().charms.update(int(index), fields or {})


@endpoint
def remove_charm(index: int = 0) -> Dict[str, object]:
    from src.app.session import session
    return session().charms.remove(int(index))


@endpoint
def charm_ghost(fields: Optional[Dict[str, object]] = None) -> Dict[str, object]:
    """Брелок с этими ручками для призрака под курсором (сцена вьювера)"""
    from src.app.session import session
    return session().charms.ghost(fields or {})


@endpoint
def charm_preview(index: int = 0, fields: Optional[Dict[str, object]] = None) -> Dict[str, object]:
    """Сцена вьювера с ручкой, которую ещё тянут: без записи в работу"""
    from src.app.session import session
    return session().charms.preview(int(index), fields or {})


@endpoint
def charm_texture(index: int = 0, material: str = '', path: str = '') -> Dict[str, object]:
    """Своя картинка на материал подвески-модели, пустой `path` - родная"""
    from src.app.session import session
    return session().charms.set_texture(int(index), material, path)


@endpoint
def charm_library() -> Dict[str, object]:
    """«Мои брелки»: свои модели, что уже выбирали"""
    from src.services.charms import library
    return {'items': library.entries()}


@endpoint
def charm_recent() -> Dict[str, object]:
    """Модели, которые недавно вешали: {items: [{model, name, icon}]}"""
    from src.services.charms import recent
    return {'items': recent.items()}


@endpoint
def add_charm_model(path: str = '') -> Dict[str, object]:
    """Файл модели - в «Мои брелки»; ответ - его запись"""
    from src.services.charms import library
    from src.services.charms.pendants import PendantError
    try:
        return {'item': library.add(path)}
    except PendantError as e:
        return {'error': str(e)}


@endpoint
def hide_charm_model(id: str = '') -> Dict[str, object]:
    """Убрать модель из списка. Работы, где она висит, её не теряют"""
    from src.services.charms import library
    library.hide(id)
    return charm_library()


#: Сетке хватает первых: дальше человек уточняет поиском
_CATALOG_ROWS = 120


@endpoint
def charm_catalog(query: str = '', kind: str = 'medals', lang: str = '') -> Dict[str, object]:
    """Игровые предметы для подвески. `kind` - medals, hats, weapons или props
    (реквизит насмешек). `model` у строки - источник для поля брелка model"""
    from src.app.api.catalog import items

    if kind == 'weapons':
        rows = [{'name': r['name'], 'icon': r.get('icon', ''), 'key': r['key'],
                 'model': 'weapon:' + r['mode']}
                for r in items('weapon', query=query, lang=lang) if not r.get('skin')]
    elif kind == 'props':
        from src.data.simple_models import SIMPLE_MODEL_CATEGORIES
        found = items('taunt', query=query, lang=lang)
        table = SIMPLE_MODEL_CATEGORIES['taunt'].table
        rows = [{'name': r['name'], 'icon': r.get('icon', ''), 'key': r['key'],
                 'model': 'game:' + table[r['key']]['mdl_path']}
                for r in found if table[r['key']].get('mdl_path')]
    else:
        rows = _cosmetics(query, kind == 'medals', lang)
    return {'items': rows[:_CATALOG_ROWS], 'total': len(rows)}


def _cosmetics(query: str, medals: bool, lang: str) -> List[Dict[str, object]]:
    """Медали или шапки каталога. Категории, скрытые на странице шапок, здесь
    видны: медаль брелком ищут как раз те, кому она не нужна шапкой"""
    from src.app.api import hat_catalog as hc
    from src.app.api._common import _lang
    from src.app.session import session
    from src.data.hats_parser import REGION_ORDER, parse_hats

    lang = _lang(lang)
    paths = session().tf2_paths()
    if 'error' in paths:
        return []
    words = hc._hat_plain(str(query)).split()
    english = hc._english_names(paths['root']) if words and lang != 'en' else {}
    index = hc._hat_index(paths['root'], lang) if words else None
    found = []
    for h in parse_hats(paths['root'], lang):
        if h.is_medal != medals:
            continue
        rank = hc._hat_rank(h, words, english.get(h.defindex, ''), index)
        path = h.mdl_path if '%s' not in h.mdl_path else next(iter((h.per_class_models or {}).values()), '')
        if rank is None or not path:
            continue
        # Головные уборы раньше курток и ботинок: брелком берут их
        found.append((rank, REGION_ORDER.index(h.region), h.name.lower(),
                      {'name': h.name, 'icon': h.icon, 'key': h.mdl_path, 'model': 'game:' + path}))
    found.sort(key=lambda f: f[:3])
    # Десятки медалей турниров носят одну модель и брелком неотличимы
    rows: Dict[object, Dict[str, object]] = {}
    for *_rank, row in found:
        rows.setdefault(row['model'], row)
    return list(rows.values())
