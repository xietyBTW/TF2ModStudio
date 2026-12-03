"""Пустышка первым параметром: иначе прокси не пишут переменную эффекта"""

from src.services import vmt_applied, vmt_first
from src.services import vmt_effects as fx

GAME = ('"VertexLitGeneric"\n{\n\t"$basetexture" "models/a"\n\t"$glowcolor" "1"\n'
        '\t"Proxies"\n\t{\n\t\t"ModelGlowColor"\n\t\t{\n\t\t\t"resultVar" "$glowcolor"\n'
        '\t\t}\n\t}\n}\n')


def _first(text):
    return text.split('{', 1)[1].split('"')[1]


def _crit():
    return fx.apply(fx.CRIT, fx.values(fx.CRIT, GAME), GAME, GAME)['text']


def test_later_effect_stays_below_the_dummy():
    """Стресс-тест: после крита поставили свечение, и оно встало над пустышкой"""
    text = vmt_applied.put('Свечение', _crit())
    assert _first(text) == '$tf2sg_first'
    assert text.count('$tf2sg_first') == 1 and '"$selfillum" "1"' in text


def test_key_put_above_by_hand_goes_below():
    text = _crit().replace('{\n', '{\n\t// моё\n\t"$selfillum" "1"\n', 1)
    assert _first(text) == '$selfillum'
    fixed = vmt_first.on_top(text)
    assert _first(fixed) == '$tf2sg_first' and fixed.count('$tf2sg_first') == 1
    assert vmt_first.on_top(fixed) == fixed


def test_lost_dummy_comes_back_and_crlf_stays():
    text = _crit().replace('\t"$tf2sg_first" "0"\n', '').replace('\n', '\r\n')
    fixed = vmt_first.on_top(text)
    assert _first(fixed) == '$tf2sg_first'
    assert '\n' not in fixed.replace('\r\n', '')


def test_materials_without_our_effects_are_untouched():
    assert vmt_first.on_top(GAME) == GAME


def test_whole_mod_is_fixed_before_packing(tmp_path):
    vmt = tmp_path / 'materials' / 'x' / 'a.vmt'
    vmt.parent.mkdir(parents=True)
    vmt.write_bytes(_crit().replace('{\n', '{\n\t"$selfillum" "1" // свечение\n', 1).encode('utf-8'))
    vmt_first.in_mod(tmp_path)
    text = vmt.read_text(encoding='utf-8')
    assert _first(text) == '$tf2sg_first' and 'свечение' in text
