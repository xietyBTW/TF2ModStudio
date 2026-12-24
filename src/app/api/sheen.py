"""Конструктор блеска"""

from __future__ import annotations

from typing import Dict, Optional

from src.app.api._common import _lang, endpoint


# Конструктор узора блеска (src/services/sheen_builder.py)

@endpoint
def sheen_builder_schema(lang: str = '') -> Dict[str, object]:
    """Слои конструктора и их поля, готовые узоры для начала - на языке
    интерфейса. Поля формы страница строит отсюда"""
    from src.services import sheen_builder as sb
    from src.services import sheen_ideas, sheen_layers, sheen_presets
    from src.services import sheen_patterns as sp
    from src.services.sheen_layers import fields as fl

    i = 1 if _lang(lang) != 'ru' else 0

    def field(spec: tuple, names: Dict[str, tuple]) -> Dict[str, object]:
        key, view, default, lo, hi, step, label = spec
        out = {'key': key, 'view': view, 'default': default, 'label': label[i]}
        if view == 'choice':
            out['choices'] = [{'value': c, 'label': (names.get(c) or fl.CHOICE_LABELS.get(c, (c, c)))[i]}
                              for c in lo]
        elif view in ('range', 'seed', 'angle'):
            out.update(min=lo, max=hi, step=step)
        elif view == 'stops':
            out['max_stops'] = fl.MAX_STOPS
        elif view == 'text':
            out['max'] = fl.MAX_TEXT
        return out

    return {
        'types': [{'id': kind, 'label': cls.label[i], 'section': cls.section,
                   'fields': [field(f, cls.labels) for f in cls.fields],
                   'main': list(cls.main),
                   'ideas': [{'label': label[i], 'set': made} for label, made in cls.ideas],
                   'ignores': list(cls.ignores),
                   'defaults': {**sb.new_layer(kind), **cls.fresh}}
                  for kind, cls in sheen_layers.KINDS.items()],
        'sections': [{'id': key, 'label': label[i]} for key, label in sheen_layers.SECTIONS.items()],
        'common': [field(f, {}) for f in fl.COMMON],
        'groups': [{'id': key, 'label': label[i], 'keys': list(keys)}
                   for key, (label, keys) in fl.GROUPS.items()],
        'finish': [field(f, {}) for f in fl.FINISH],
        'presets': [{'id': k, 'label': p['label'][i], 'spec': sb.clean_spec(p['spec'])}
                    for k, p in {'game': sb.GAME_PRESET, **sb.PRESETS}.items()],
        'colours': sheen_presets.COLOURS,
        'palettes': [{'id': k, 'label': p['label'][i], 'colours': p['colours']}
                     for k, p in sheen_presets.PALETTES.items()],
        'sheens': [{'id': k, 'label': label[i], 'red': red, 'blue': blue or red}
                   for k, label, red, blue in sheen_presets.GAME_SHEENS],
        # Подборка «Вариантов», складывает её sheen-ideas.js
        'ideas': {k: [{**x, 'label': x['label'][i]} for x in made] for k, made in
                  (('accents', sheen_ideas.ACCENTS), ('looks', sheen_ideas.LOOKS), ('moves', sheen_ideas.MOVES))},
        'max_layers': sb.MAX_LAYERS,
        'raw_limit': sb.RAW_LIMIT,
        # Размер маски страница считает сама, сразу при выборе качества,
        # а не после расчёта кадров (sheen_builder.mask_shape)
        'quality': dict(sb.QUALITY),
        'default_aspect': sb.DEFAULT_ASPECT,
        'frames': {'min': sp.MIN_FRAMES, 'max': sp.MAX_FRAMES, 'fps': sp.FPS},
        'fps': sb.FPS,
    }


@endpoint
def sheen_preset_thumbs() -> Dict[str, object]:
    """Карточки шаблонов «Начать с»: по картинке на шаблон"""
    from src.app.session import session
    return session().sheen.sheen_preset_thumbs()


@endpoint
def sheen_pattern_thumbs() -> Dict[str, object]:
    """Картинки узоров для формы эффекта: игровой, готовые и свои"""
    from src.app.session import session
    return session().sheen.sheen_pattern_thumbs()


@endpoint
def sheen_effect_preview(pattern: str = 'game', length: float = 2.5) -> Dict[str, object]:
    """Кадры узора, выбранного в форме эффекта"""
    from src.app.session import session
    return session().sheen.sheen_effect_preview(pattern, length)


@endpoint
def sheen_patterns_list() -> Dict[str, object]:
    """Свои узоры блеска: [{id, name, length}]"""
    from src.services import sheen_library
    return {'patterns': sheen_library.list_patterns()}


@endpoint
def sheen_pattern_load(pattern_id: str = '') -> Dict[str, object]:
    from src.services import sheen_library
    data = sheen_library.load(pattern_id)
    return data if data else {'error': 'Узор не найден'}


@endpoint
def sheen_pattern_preview(spec: Optional[Dict[str, object]] = None,
                          length: float = 2.5,
                          full: Optional[Dict[str, object]] = None,
                          aspect: float = 0) -> Dict[str, object]:
    """Кадры узора сеткой (те же, что уйдут в мод) и пропорция оружия.
    `full` - весь узор, когда в превью один слой «соло»: гамму решает он.
    `aspect` - примерить на оружие другой пропорции"""
    from src.app.session import session
    return session().sheen.sheen_pattern_preview(spec or {}, length, full, aspect)


@endpoint
def sheen_pattern_save(pattern_id: str = '', name: str = '',
                       spec: Optional[Dict[str, object]] = None,
                       length: float = 2.5) -> Dict[str, object]:
    from src.services import sheen_library
    try:
        return {'id': sheen_library.save(pattern_id, name, spec or {}, length)}
    except (OSError, ValueError) as exc:
        return {'error': f'Узор не сохранился: {exc}'}


@endpoint
def sheen_pattern_update(pattern_id: str = '', name: Optional[str] = None,
                         fav: Optional[bool] = None) -> Dict[str, object]:
    """Переименовать узор или отметить избранным"""
    from src.services import sheen_library
    return ({'ok': True} if sheen_library.update(pattern_id, name, fav)
            else {'error': 'Узор не найден'})


@endpoint
def sheen_pattern_duplicate(pattern_id: str = '', name: str = '') -> Dict[str, object]:
    from src.services import sheen_library
    copy = sheen_library.duplicate(pattern_id, name)
    return {'id': copy} if copy else {'error': 'Узор не найден'}


@endpoint
def sheen_spec_thumbs(specs: Optional[list] = None, moving: bool = False) -> Dict[str, object]:
    """Картинки присланных узоров по порядку, `moving` - живые"""
    from src.app.session import session
    return session().sheen.sheen_spec_thumbs(specs or [], moving)


@endpoint
def sheen_pattern_code(spec: Optional[Dict[str, object]] = None, name: str = '',
                       length: float = 2.5) -> Dict[str, object]:
    """Узор строкой для обмена"""
    from src.services import sheen_share
    try:
        return {'code': sheen_share.pack(spec or {}, name, length)}
    except (OSError, ValueError) as exc:
        return {'error': f'Узор не упаковался: {exc}'}


@endpoint
def sheen_pattern_export(spec: Optional[Dict[str, object]] = None, name: str = '',
                         length: float = 2.5, kind: str = 'file') -> Dict[str, object]:
    """Узор файлом (`file`) или гифкой (`gif`) в папку экспорта: {'path'}"""
    from src.app.session import session
    return session().sheen.sheen_pattern_export(spec or {}, name, length, kind)


@endpoint
def sheen_pattern_import(code: str = '', path: str = '') -> Dict[str, object]:
    """Узор из кода или файла: {'name', 'length', 'spec'}. В список он
    попадает, только когда его сохранят"""
    from src.services import sheen_share
    try:
        if path:
            with open(path, encoding='utf-8', errors='replace') as f:
                code = f.read(sheen_share.MAX_CODE + 1)
        return sheen_share.unpack(code)
    except (OSError, ValueError) as exc:
        return {'error': f'Узор не открылся: {exc}'}


@endpoint
def sheen_weapon_colours() -> Dict[str, object]:
    """Главные цвета текстуры показанного оружия"""
    from src.app.session import session
    return session().sheen.weapon_colours()


@endpoint
def sheen_pattern_delete(pattern_id: str = '') -> Dict[str, object]:
    from src.services import sheen_library
    return {'deleted': sheen_library.delete(pattern_id)}


@endpoint
def sheen_scene(bought: str = '') -> Dict[str, object]:
    """Блеск на 3D-модели: какие меши, какой маской и цветом. `bought` - id
    купленного блеска из `sheens` схемы"""
    from src.app.session import session
    return session().sheen3d.scene(bought)


@endpoint
def sheen_stage() -> Dict[str, object]:
    """Место узора конструктора на показанной модели, пусто - нет оружия"""
    from src.app.session import session
    return session().sheen3d.stage()
