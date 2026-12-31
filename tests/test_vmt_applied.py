"""Что стоит в материале сверх игрового и снятие по одному"""

import random

import pytest

from src.services import vmt_applied as va
from src.services import vmt_effects as fx

GAME = '''"VertexLitGeneric"
{
\t"$basetexture" "models/weapons/a"
\t"$phong" "1"
\t"$phongboost" "6"
\t"$colortint_base" "{183 56 61}"
\t"Proxies"
\t{
\t\t"AnimatedWeaponSheen"
\t\t{
\t\t\t"animatedtexturevar" "$sheenmapmask"
\t\t}
\t\t"ModelGlowColor"
\t\t{
\t\t\t"resultVar" "$glowcolor"
\t\t}
\t}
}
'''
SNIPPETS = list(va._snippets())


def _effect_ids(text):
    return [c['id'] for c in va.changes(text, GAME) if c['kind'] == 'effect']


@pytest.mark.parametrize('key', SNIPPETS)
def test_snippet_comes_off_without_a_trace(key):
    text = va.put(key, GAME)
    assert va.put(key, text) == text             # второй раз - ничего
    assert _effect_ids(text) == [f'effect:{key}']
    assert va.drop(f'effect:{key}', text, GAME) == GAME


@pytest.mark.parametrize('key', [fx.GHOST, fx.GLASS, fx.SHEEN, fx.CRIT])
def test_effect_with_settings_comes_off_without_a_trace(key):
    text = fx.apply(key, fx.values(key, GAME), GAME, GAME)['text']
    assert _effect_ids(text) == [f'effect:{key}']
    assert va.drop(f'effect:{key}', text, GAME) == GAME


def test_the_first_of_repeated_keys_counts():
    """Движок берёт первый одноимённый ключ. Окно судило по последнему и
    молчало о правке, дописанной сверху"""
    top = GAME.replace('{', '{\n\t"$phongboost" "9"', 1)
    below = GAME.replace('"$phongboost" "6"', '"$phongboost" "6"\n\t"$phongboost" "9"')
    assert [(c['id'], c['now']) for c in va.changes(top, GAME)] == [('key:$phongboost', '9')]
    assert va.changes(below, GAME) == []
    assert fx._value(top, '$phongboost') == '9'


def test_effect_over_the_shell_is_listed_and_comes_off_alone():
    """Поверх оболочки список показывал её одну: «Видно с обеих сторон» и
    стекло ложились в материал, а убрать их было нечем"""
    shell = fx.apply(fx.GHOST, {'color_mode': 'rainbow'}, GAME, GAME)['text']
    for key, text in (('Видно с обеих сторон', va.put('Видно с обеих сторон', shell)),
                      (fx.GLASS, fx.apply(fx.GLASS, fx.values(fx.GLASS, shell), shell, GAME)['text'])):
        assert set(_effect_ids(text)) == {f'effect:{fx.GHOST}', f'effect:{key}'}
        back = va.drop(f'effect:{key}', text, GAME)
        assert _effect_ids(back) == [f'effect:{fx.GHOST}']
        assert va._proxies(back) == va._proxies(shell)
    by_hand = shell.replace('{', '{\n\t"$alpha" "0.5"', 1)
    assert {'key:$alpha', f'effect:{fx.GHOST}'} == {c['id'] for c in va.changes(by_hand, GAME)}


def test_everything_pressed_comes_off_one_by_one():
    text = GAME
    for key in SNIPPETS * 2:
        text = va.put(key, text)
    for key in (fx.SHEEN, fx.CRIT, fx.GLASS):
        text = fx.apply(key, fx.values(key, text), text, GAME)['text']
    rng = random.Random(1)
    while (left := va.changes(text, GAME)):
        step = va.drop(rng.choice(left)['id'], text, GAME)
        assert step != text
        text = step
    assert text == GAME


def test_removing_one_keeps_the_rest():
    text = va.put('Каркас', va.put('Подсветка контура', GAME)).replace(
        '"$phongboost" "6"', '"$phongboost" "2"')
    text = va.drop('effect:Каркас', text, GAME)
    assert '$wireframe' not in text
    assert [c['id'] for c in va.changes(text, GAME)] == [
        'effect:Подсветка контура', 'key:$phongboost']
    assert '"$phongboost" "6"' in va.drop('key:$phongboost', text, GAME)


def test_part_of_a_bigger_effect_is_not_listed_twice():
    assert _effect_ids(va.put('Австралий - золотой металл', GAME)) == [
        'effect:Австралий - золотой металл']


def test_deleted_game_key_can_be_returned():
    text = GAME.replace('\t"$phong" "1"\n', '')
    assert [(c['id'], c['was'], c['now']) for c in va.changes(text, GAME)] == [
        ('key:$phong', '1', '')]
    assert '"$phong" "1"' in va.drop('key:$phong', text, GAME)


def test_replaced_shader_returns_as_a_whole():
    text = '"UnlitGeneric"\n{\n\t"$basetexture" "x"\n}\n'
    assert [c['kind'] for c in va.changes(text, GAME)] == ['all']
    assert va.drop('all', text, GAME) == GAME


def test_edit_inside_a_nested_block_survives():
    game = GAME.replace('\t"Proxies"', '\t">=DX90"\n\t{\n\t\t"$phong" "0"\n\t}\n\t"Proxies"')
    text = va.put('Каркас', game.replace('\t\t"$phong" "0"', '\t\t"$phong" "2"'))
    assert '\t\t"$phong" "2"' in va.drop('effect:Каркас', text, game)


def test_stale_remove_does_nothing():
    assert va.drop('effect:Каркас', GAME, GAME) == GAME
    assert va.drop('effect:нет такого', GAME, GAME) == GAME
