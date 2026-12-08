"""Строки скина у косметики: стили-текстуры и предметы на общей модели"""

from types import SimpleNamespace

from src.data import hat_skins

NAMES = {'S0': 'Горошек', 'S1': 'Полоска'}


def _game(visuals='', attributes='', red=''):
    blocks = {'visuals': visuals, 'attributes': attributes, 'visuals_red': red}
    return SimpleNamespace(inherited_block=lambda _b, key: blocks.get(key, ''),
                           merged_block=lambda _b, key: blocks.get(key, ''))


def _item(skin=0, styles=()):
    return SimpleNamespace(name='Наёмник', skin=skin, skin_styles=list(styles))


TEXTURE_STYLES = '''{
"styles" {
 "0" { "name" "#S0" "skin_red" "0" "skin_blu" "1" }
 "1" { "name" "#S1" "skin_red" "2" "skin_blu" "3" }
} }'''


def test_styles_by_skin_are_read():
    got = hat_skins.fields(_game(TEXTURE_STYLES), '', NAMES)
    assert got['skin_styles'] == [['Горошек', 0], ['Полоска', 2]]
    assert got['skin'] == 0


def test_model_styles_keep_their_rows():
    """«ДетКепи»: две модели, у каждой обычная строка и клоунская"""
    visuals = '''{ "styles" {
 "0" { "name" "#S0" "skin_red" "0" "skin_blu" "1" "model_player" "a.mdl" }
 "1" { "name" "#S1" "skin" "2" "model_player" "a.mdl" }
 "2" { "name" "#S2" "skin_red" "0" "skin_blu" "1" "model_player" "b.mdl" }
 "3" { "name" "#S3" "skin" "2" "model_player" "b.mdl" } } }'''
    names = {**NAMES, 'S2': 'Назад', 'S3': 'Того'}
    assert hat_skins.fields(_game(visuals), '', names)['skin_styles'] == [
        ['Горошек, Назад', 0], ['Полоска, Того', 2]]


def test_styles_with_one_row_are_not_textures():
    same = TEXTURE_STYLES.replace('"skin_red" "2"', '"skin_red" "0"')
    assert hat_skins.fields(_game(same), '', NAMES)['skin_styles'] == []


def test_badge_takes_its_own_row():
    visuals = '{ "skin" "2" "use_per_class_bodygroups" "1" }'
    got = hat_skins.fields(_game(visuals, '{ "player_skin_override" }'), '', {})
    assert (got['skin'], got['class_bodygroups'], got['zombie']) == (2, True, True)
    assert hat_skins.fields(_game(red='{ "skin" "4" }'), '', {})['skin'] == 4


def test_skin_info_names_the_rows():
    info = {'rows': [['a'], ['b'], ['c'], ['d']], 'styles': []}
    shown = hat_skins.skin_info(info, _item(styles=[['Горошек', 0], ['Полоска', 2], ['Нет', 9]]))
    assert shown['styles'] == [('Полоска', 2)] and shown['base'] == 'Горошек'
    # Строка 0 - чужой предмет: кнопки у неё нет
    own = hat_skins.skin_info(info, _item(skin=2))
    assert own['styles'] == [('Наёмник', 2)] and own['base'] is None
    assert hat_skins.skin_info(info, _item()) is info
    assert hat_skins.style_rows(_item(skin=2)) == [2]
    assert hat_skins.style_rows(None) == []


def test_zombie_row_is_not_the_invulnerable_one():
    rows = [['scout_red'], ['scout_red_invun_zombie'], ['scout_red_zombie_alphatest'],
            ['scout_blue_zombie_alphatest']]
    assert hat_skins.zombie_row(rows) == ['scout_red_zombie_alphatest']
    assert hat_skins.zombie_row([['scout_red']]) is None


def test_item_opens_on_the_row_it_wears():
    assert hat_skins.start_row(_item(skin=2)) == 2
    # Duck Journal: стили начинаются не с нулевой строки
    assert hat_skins.start_row(_item(styles=[['Утка', 3], ['Ещё', 4]])) == 3
    assert hat_skins.start_row(None) == 0


BADGE = [['id_badge_gold', 'id_badge_silver', 'id_badge_bronze'],
         ['id_badge_silver', 'id_badge_silver', 'id_badge_bronze'],
         ['id_badge_bronze', 'id_badge_silver', 'id_badge_bronze']]


def test_gold_badge_is_not_australium(tmp_path):
    from src.services import qc_skin_parser

    rows = '\n'.join('{ ' + ' '.join(f'"{m}"' for m in row) + ' }' for row in BADGE)
    qc = tmp_path / 'm.qc'
    for path, main in (('player/items/all_class/id_badge.mdl', 'id_badge_gold'),
                       ('player/items/all_class/id_badge.mdl'.replace('/', chr(92)), 'id_badge_gold'),
                       ('weapons/c_models/c_gun.mdl', 'id_badge_silver')):
        qc.write_text(f'$modelname "{path}"\n$texturegroup "s"\n{{\n{rows}\n}}\n', encoding='utf-8')
        layout = qc_skin_parser.parse_skin_layout(str(qc))
        assert layout.main_texture == main, path
        assert bool(layout.variants) == (main == 'id_badge_silver')


def _session(row):
    from src.domain.preview.session import PreviewSession

    p = PreviewSession()
    p.worn_item = _item(skin=row)
    t = p.textures
    t.material_names = ['__single__']
    t.skin_info = {'rows': BADGE, 'styles': [('Наёмник', row)], 'base': None}
    t.active_skin = row
    return p


def test_own_row_settings_go_to_its_material():
    from src.domain.preview import style_build

    p = _session(2)
    assert style_build.shown_material(p, 'hat', '') == 'id_badge_bronze'
    assert style_build.own_row_keys(p, 'hat', {'': {'a': 1}}) == {'id_badge_bronze': {'a': 1}}
    p.textures.active_skin = 0
    assert style_build.shown_material(p, 'hat', '') == ''
    assert style_build.own_row_keys(p, 'hat', {'': {'a': 1}}) == {'': {'a': 1}}


def test_own_row_picture_survives_a_new_geometry():
    from src.domain.preview import style_build

    p = _session(2)
    p.textures.skin_overrides = {2: {'__single__': 'a.png'}, 1: {'__single__': 'b.png'}}
    assert style_build.own_row_kept(p) == {2: {'__single__': 'a.png'}}


def test_style_cells_follow_the_material_name(tmp_path):
    from src.services import qc_skin_parser
    from src.services.material_plan import apply_style_cells

    def write(name, rows):
        body = '\n'.join('{ ' + ' '.join(f'"{m}"' for m in r) + ' }' for r in rows)
        path = tmp_path / name
        path.write_text(f'$texturegroup "s"\n{{\n{body}\n}}\n', encoding='utf-8')
        return str(path)

    main = write('a.qc', [['duck', 'extra', 'lens'], ['duck2', 'extra', 'lens2']])
    other = write('b.qc', [['duck', 'lens'], ['duck2', 'lens2']])
    apply_style_cells(other, {1: {2: 'own_lens', 1: 'own_extra'}}, main)
    assert qc_skin_parser.parse_texturegroup_rows(other) == [['duck', 'lens'], ['duck2', 'own_lens']]
