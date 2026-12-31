"""«Сделать командным» у своей модели «со своими материалами»"""

import pytest

from src.domain.preview.session import PreviewSession
from src.services.material_plan import _own_team_rows
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL, EXTRA_TEX_USE_MAIN, Team


def _own_model(cards, **skin_info):
    p = PreviewSession()
    p.weapon_key, p.weapon_mode = 'c_medigun', 'medic_c_medigun'
    p.custom_smd_path, p.custom_keep_materials = 'mine.smd', True
    p.textures.material_names, p.textures.main_material = list(cards), cards[0]
    p.textures.skin_info = skin_info
    return p


def _png(folder, name):
    path = folder / f'{name}.png'
    path.write_bytes(b'')
    return str(path)


def test_offered_on_a_weapon_that_has_teams_in_the_game():
    p = _own_model(['glbmat'], is_team=True, team_pairs_free=False)
    assert p.can_force_team()
    p.set_force_team()
    assert not p.can_force_team()


def test_not_offered_when_the_second_skin_is_a_style():
    assert not _own_model(['glbmat'], is_team=False, team_pairs_free=False).can_force_team()


def test_blue_picture_of_the_game_does_not_make_the_model_team():
    p = _own_model(['c_medigun'], is_team=True, team_pairs_free=False)
    p.textures.vpk_blu_tex_map = {'c_medigun': 'blue.png'}
    assert not p.has_team_variant() and p.can_force_team()


def test_material_the_game_does_not_know_is_blue_like_red(tmp_path):
    red = _png(tmp_path, 'red')
    p = _own_model(['glbmat'])
    t = p.textures
    p.set_force_team()
    t.set_texture('glbmat', red)
    t.active_team = Team.BLU
    assert t.shown_at('glbmat', 0, Team.BLU) == red
    assert t.blu_choices() == {}
    assert t.build_answer('glbmat_blue') == red
    t.textures[Team.RED].clear()
    assert t.build_answer('glbmat_blue') == EXTRA_TEX_USE_MAIN


def test_game_material_keeps_the_choice_of_the_game_blue(tmp_path):
    game = _png(tmp_path, 'game_blue')
    p = _own_model(['c_medigun'])
    t = p.textures
    t.vpk_blu_tex_map = {'c_medigun': game}
    p.set_force_team()
    t.set_texture('c_medigun', _png(tmp_path, 'red'))
    t.active_team = Team.BLU
    assert t.shown_at('c_medigun', 0, Team.BLU) == game
    assert t.blu_choices() == {'c_medigun': 'game'}
    assert t.build_answer('c_medigun_blue') == EXTRA_TEX_USE_GAME_ORIGINAL


@pytest.mark.parametrize('own', [True, False])
def test_blue_of_the_main_material_does_not_leak_to_the_second(tmp_path, own):
    p = _own_model(['body', 'scope'])
    p.custom_keep_materials = own
    p.set_force_team()
    p.textures.textures[Team.BLU]['body'] = blue = _png(tmp_path, 'blue')
    assert p.textures.build_answer('body_blue') == blue
    assert p.textures.build_answer('scope_blue') != blue


def test_build_names_lead_back_to_the_card(tmp_path):
    p = _own_model(['Material.001', 'c_degreaser_red'])
    p.set_force_team()
    t = p.textures
    assert t.build_slot('material_001') == ('Material.001', 0, Team.RED)
    assert t.build_slot('material_001_blue') == ('Material.001', 0, Team.BLU)
    assert t.build_slot('c_degreaser_blue') == ('c_degreaser_red', 0, Team.BLU)


def _rows(tmp_path, game, mats, styles=None):
    qc = tmp_path / 'model.qc'
    lines = ''.join('{ ' + ' '.join(f'"{n}"' for n in row) + ' }\n' for row in game)
    qc.write_text('$modelname "a.mdl"\n$texturegroup "skinfamilies"\n{\n' + lines + '}\n', encoding='utf-8')
    return _own_team_rows(str(qc), mats, {'tg_overrides': styles or {}})


def test_every_blue_skin_of_the_game_model_gets_its_row(tmp_path):
    """Игра берёт синему ботокиллеру скин 3: без строки он был бы красным"""
    rows = _rows(tmp_path, [['c_gun', 'c_gun_gold']] * 4 + [['c_gun_gold'] * 2] * 2,
                 ['body', 'lamp'], {4: {'body': 'body_gold'}, 5: {'body': 'body_gold'}})
    assert rows == [['body', 'lamp'], ['body_blue', 'lamp_blue']] * 2 + [
        ['body_gold', 'lamp'], ['body_gold', 'lamp_blue']]


def test_blue_name_of_the_game_is_used(tmp_path):
    assert _rows(tmp_path, [['c_cow'], ['c_cow_blu']], ['c_cow', 'mine']) == [
        ['c_cow', 'mine'], ['c_cow_blu', 'mine_blue']]


def test_part_left_from_the_game_keeps_its_blue(tmp_path):
    qc = tmp_path / 'model.qc'
    qc.write_text('$texturegroup "skinfamilies"\n{\n{ "c_sign" "wire" }\n{ "c_sign_blue" "wire" }\n}\n',
                  encoding='utf-8')
    assert _own_team_rows(str(qc), ['body'], None, ['c_sign', 'wire']) == [
        ['body', 'c_sign'], ['body_blue', 'c_sign_blue']]


def test_style_in_the_second_row_leaves_no_place_for_the_team(tmp_path):
    assert _rows(tmp_path, [['c_cleaver'], ['c_cleaver_bloody']], ['body']) == []
