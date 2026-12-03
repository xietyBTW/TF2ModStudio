"""
Что стоит в материале сверх игрового и как это снять

Редактор VMT показывает поставленное списком, и каждую строку можно убрать
там же: эффект целиком или один ключ. Снять - значит вернуть ключам эффекта
игровые значения (ключа у игры нет - убрать строку) и убрать его прокси.
Отдельной памяти «что нажимали» нет: всё читается из самого текста, поэтому
список верен и после ручных правок, и у сохранённого раньше материала
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from src.data.vmt_snippets import VMT_MERGE_REMOVES, VMT_SNIPPETS
from src.services import vmt_effects as fx
from src.services import vmt_first
from src.services.vmt_spread import drop_key, set_key, top_keys

#: Прокси и ключи, которые эффект с формой ставит без своей метки в имени
_FX_KEYS = {
    fx.GLASS: ("$cloakcolortint", "$refractamount", "$cloakpassenabled"),
    fx.CRIT: ("$glowcolor",),
    fx.SHEEN: ("$sheenmap", "$sheenmapmask", "$sheenmaptint", "$sheenmapmaskframe",
               "$sheenindex", "$sheenpassenabled", "$sheenmapmaskdirection",
               "$sheenmapmaskscalex", "$sheenmapmaskscaley",
               "$sheenmapmaskoffsetx", "$sheenmapmaskoffsety"),
}
#: (метка прокси, начала своих ключей)
_FX_MARKS = {
    fx.GLASS: ("// tf2sg", (fx.MARK + "glass", fx.MARK + "zero", fx.MARK + "rgb")),
    fx.CRIT: (fx._CRIT_MARK, (fx.MARK + "crit",)),
    fx.SHEEN: (fx._SHEEN_MARK, (fx.MARK + "sheen",)),
}
_ROOT = re.compile(r'^\s*(?://[^\n]*\n\s*)*"?([\w]+)"?', re.IGNORECASE)
_ENTRY = re.compile(r'^[ \t]*"?([\w]+)"?(?:\s|//[^\n]*)*\{', re.MULTILINE)


def _snippets() -> Dict[str, str]:
    return {key: text for items in VMT_SNIPPETS.values() for key, text, _hint in items
            if text}


def _split(snippet: str) -> Tuple[Dict[str, Tuple[str, str]], List[Tuple[str, str]]]:
    """Сниппет -> (ключи корня, прокси [(имя, текст)])"""
    proxies = _proxies(snippet)
    m = fx._PROXIES_RE.search(snippet)
    plain = snippet[:m.start()] if m else snippet
    return top_keys('"x"\n{\n' + plain + '\n}\n'), proxies


def _proxies(text: str) -> List[Tuple[str, str]]:
    """Прокси материала по порядку: [(имя, кусок текста)]"""
    m = fx._PROXIES_RE.search(text)
    close = fx._match_brace(text, m.end() - 1) if m else -1
    if close < 0:
        return []
    out, at = [], m.end()
    while True:
        e = _ENTRY.search(text, at, close)
        end = fx._match_brace(text, e.end() - 1) if e else -1
        if end < 0:
            return out
        out.append((e.group(1).lower(), text[e.start():end + 1]))
        at = end + 1


def _same(proxy: str) -> str:
    """Прокси для сравнения: без комментариев, пробелов, кавычек и регистра"""
    return re.sub(r'[\s"]+', '', re.sub(r'//[^\n]*', '', proxy)).lower()


def _clean(value: str) -> str:
    return value.strip().strip('"').strip().lower()


def _differs(text: str, game: str) -> Set[str]:
    """Ключи корня, которых у игры нет или они другие"""
    ours, native = top_keys(text), top_keys(game)
    return {k for k, (_s, v) in ours.items()
            if k not in native or _clean(native[k][1]) != _clean(v)}


def _present(snippet: str, text: str, game: str) -> bool:
    """Стоит ли сниппет: все его ключи и прокси на месте и хоть что-то не от
    игры. Игровое значение на месте значения сниппета - ключ не его: иначе у
    материала с почти всем набором австралия блики читались бы австралием"""
    keys, proxies = _split(snippet)
    have, ours = top_keys(text), _differs(text, game)
    if not all(k in have and (k in ours or _clean(have[k][1]) == _clean(v))
               for k, (_shown, v) in keys.items()):
        return False
    here = {_same(body) for _n, body in _proxies(text)}
    if not all(_same(body) in here for _n, body in proxies):
        return False
    native = {_same(body) for _n, body in _proxies(game)}
    return bool(set(keys) & ours
                or any(_same(body) not in native for _n, body in proxies))


def effects(text: str, game: str) -> List[str]:
    """Какие готовые эффекты стоят, по порядку меню

    Сниппет, чьи ключи целиком входят в другой стоящий эффект (блики внутри
    австралия), отдельно не показывается: снять его значило бы сломать тот
    """
    found, owned = [], {}
    for key in fx.EFFECTS:
        if stands(key, text, game):
            found.append(key)
            owned[key] = set(top_keys(text)) if key == fx.GHOST else set(_FX_KEYS[key])
    for key, snippet in _snippets().items():
        if stands(key, text, game):
            found.append(key)
            owned[key] = set(_split(snippet)[0])
    names = [key for items in VMT_SNIPPETS.values() for key, _t, _h in items]
    shown = [k for k in found
             if not any(o != k and owned[k] and owned[k] < owned[o] for o in found)]
    return sorted(shown, key=names.index)


def _root(text: str) -> str:
    m = _ROOT.search(text or '')
    return m.group(1).lower() if m else ''


def stands(key: str, text: str, game: str) -> bool:
    """Стоит ли эффект, пусть и внутри большего"""
    snippet = _snippets().get(key)
    return (_present(snippet, text, game) if snippet
            else fx.present(key, text) and not fx.present(key, game))


def has_proxies(key: str) -> bool:
    return bool(_split(_snippets().get(key, ''))[1])


def changes(text: str, game: str) -> List[dict]:
    """
    Всё, что отличает материал от игрового: [{id, kind, ...}]

    kind: 'all' - шейдер другой, снимается только целиком, 'effect' - готовый
    эффект, 'key' - остальные ключи корня ({was, now}; пусто - ключа нет)
    """
    if not game.strip() or not text.strip():
        return []
    if _root(text) != _root(game):
        return [{'id': 'all', 'kind': 'all', 'name': _root(text)}]
    on = effects(text, game)
    out = [{'id': f'effect:{key}', 'kind': 'effect', 'name': key} for key in on]
    covered: Set[str] = set()
    snippets = _snippets()
    for key in on:
        covered |= (set(top_keys(text)) | set(top_keys(game)) if key == fx.GHOST
                    else set(_FX_KEYS.get(key, ())) if key in _FX_KEYS
                    else set(_split(snippets[key])[0]) | set(VMT_MERGE_REMOVES.get(key, ())))
    ours, native = top_keys(text), top_keys(game)
    for key in [*ours, *(k for k in native if k not in ours)]:
        if key in covered or key.startswith(fx.MARK):
            continue
        now = _clean(ours[key][1]) if key in ours else ''
        was = _clean(native[key][1]) if key in native else ''
        if (key in ours) == (key in native) and now == was:
            continue
        shown = (ours.get(key) or native[key])[0]
        out.append({'id': f'key:{key}', 'kind': 'key', 'name': shown, 'was': was, 'now': now})
    return out


def put(key: str, text: str) -> str:
    """Материал со сниппетом. Повторное нажатие ничего не добавляет: ключи
    встают на место своих одноимённых, прокси - если такого ещё нет

    В VMT действует последний одноимённый ключ, и вставка вторым ничего не
    меняла бы. Прокси идут в конец блока: в оружии там Equals в $color2, и
    краска, встав раньше, была бы им затёрта
    """
    snippet = _snippets().get(key)
    if not snippet:
        return text
    keys, proxies = _split(snippet)
    out = text
    for gone in VMT_MERGE_REMOVES.get(key, ()):
        out = drop_key(out, gone)
    # Новые ключи встают за «{» по одному, поэтому с конца: порядок сниппета
    for name, (shown, value) in reversed(list(keys.items())):
        have = top_keys(out).get(name)
        if not have or _clean(have[1]) != _clean(value):
            out = set_key(out, shown, value)
    out = vmt_first.on_top(out)
    here = {_same(body) for _n, body in _proxies(out)}
    tail = ''.join(body.rstrip() + '\n' for _n, body in proxies if _same(body) not in here)
    return fx._add_proxies(out, '', tail) if tail else out


def drop(change: str, text: str, game: str) -> str:
    """Материал без изменения `change` (id из `changes`)"""
    kind, _, name = change.partition(':')
    if kind == 'effect' and not stands(name, text, game):
        return text
    if kind == 'all' or name == fx.GHOST:
        return game
    if kind == 'key':
        return _tidy(_restore(text, game, [name]), game)
    if name in _FX_MARKS:
        mark, prefixes = _FX_MARKS[name]
        out = fx.strip_marked_proxies(text, mark)
        for prefix in prefixes:
            out = fx._drop_keys(out, prefix)
        out = _restore(out, game, _FX_KEYS[name])
    else:
        snippet = _snippets().get(name)
        if not snippet:
            return text
        keys, proxies = _split(snippet)
        out = _restore(text, game, [*keys, *VMT_MERGE_REMOVES.get(name, ())])
        native = {_same(body) for _n, body in _proxies(game)}
        for _n, body in proxies:
            if _same(body) not in native:
                out = _cut_proxy(out, body)
    return _tidy(out, game)


def _restore(text: str, game: str, keys) -> str:
    """Ключи корня - как у игры: значение или отсутствие"""
    native = top_keys(game)
    for key in keys:
        hit: Optional[Tuple[str, str]] = native.get(key.lower())
        text = set_key(text, *hit) if hit else drop_key(text, key)
    return text


def _cut_proxy(text: str, body: str) -> str:
    """Убирает прокси, равный `body`, вместе с его строкой"""
    for _n, chunk in _proxies(text):
        if _same(chunk) == _same(body):
            return re.sub(re.escape(chunk) + r'[ \t]*\n?', '', text, count=1)
    return text


def _tidy(text: str, game: str) -> str:
    """Пустой блок прокси и служебная пустышка уходят вместе с последним
    эффектом, а материал, совпавший с игровым, становится им дословно"""
    if not any(k.startswith(fx.MARK) and k != fx._FIRST_KEY for k in top_keys(text)):
        text = drop_key(text, fx._FIRST_KEY)
    m = fx._PROXIES_RE.search(text)
    close = fx._match_brace(text, m.end() - 1) if m else -1
    if close >= 0 and not text[m.end():close].strip() and not fx._PROXIES_RE.search(game):
        text = text[:m.start()] + text[close + 1:].lstrip(' \t').removeprefix('\n')
    same = (not changes(text, game)
            and [_same(b) for _n, b in _proxies(text)] == [_same(b) for _n, b in _proxies(game)]
            and _nested(text) == _nested(game))
    return game if same else text


def _nested(text: str) -> str:
    """Вложенные блоки (кроме прокси) для сравнения: «>=DX90» с правкой
    человека не должен потеряться"""
    m = fx._PROXIES_RE.search(text)
    close = fx._match_brace(text, m.end() - 1) if m else -1
    body = text[:m.start()] + text[close + 1:] if close >= 0 else text
    keep, depth = [], 0
    for line in body.split('\n'):
        code = re.sub(r'//[^\n]*', '', line)
        if depth > 1 or (depth == 1 and '{' in code):
            keep.append(_same(code))
        depth += code.count('{') - code.count('}')
    return ''.join(keep)
