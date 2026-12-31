"""Рельеф: одно правило, каким карточкам он нужен, на превью и сборку"""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from src.app.relief import ReliefEditor
from src.domain.preview.texture_state import PreviewTextureState
from src.services.texture_build.material_maps import blue_vmt
from src.services.texture_build.relief import Relief
from src.shared.constants import Team

ON = {'normal': True}


@pytest.fixture
def editor(tmp_path):
    """Предмет из двух карточек: первая - лампочки, вторая - само оружие"""
    t = PreviewTextureState()
    t.material_names = ['lights', 'gun']
    for name in t.material_names:
        Image.new('RGB', (8, 8)).save(tmp_path / f'{name}.png')
    t.vpk_red_tex_map = {n: str(tmp_path / f'{n}.png') for n in t.material_names}
    p = SimpleNamespace(textures=t, misc_materials=[], decor_cards=[], texture_overrides={}, custom_vpk_mode=False,
                        custom_smd_path=None, weapon_key='c_gun', scene_names=lambda c: [c])
    vmts = {}
    host = SimpleNamespace(
        preview=p, _card_key=lambda c: c or t.material_names[0], _work_dir=lambda: str(tmp_path),
        tf2_paths=lambda: {'error': 'нет игры'}, _main_model=lambda: None,
        materials=SimpleNamespace(open_vmt=lambda c: {'content': vmts.get(c, '"VertexLitGeneric"\n{\n}\n')}))
    relief = ReliefEditor(host)
    return SimpleNamespace(plan=relief.plan, preview=relief.preview, p=p, t=t, vmts=vmts, dir=tmp_path)


def paint(e, name):
    path = str(e.dir / f'own_{name}.png')
    Image.new('RGB', (8, 8), 'red').save(path)
    e.t.textures[Team.RED][name] = path
    return path


def test_relief_goes_where_the_picture_is(editor):
    assert editor.plan({}) == {}
    assert set(editor.plan(ON)) == {'lights', 'gun'}        # своих нет - игровым
    path = paint(editor, 'gun')
    assert editor.plan(ON) == {'gun': (path, path)}


def test_gear_of_a_card_beats_the_common_switch(editor):
    paint(editor, 'gun')
    editor.p.texture_overrides = {'lights': {'options': ON}, 'gun': {'options': {}}}
    assert set(editor.plan(ON)) == {'lights'}
    assert {m['material'] for m in editor.preview(ON, ON, 'gun')['maps']} == {'lights', 'gun'}


def test_untouched_team_side_stays_flat(editor):
    red = paint(editor, 'gun')
    editor.t.blu_name_map = {'gun': 'gun_blue'}
    assert editor.plan(ON) == {'gun': (red, None)}
    editor.t.blu_like_red.add('gun')
    assert editor.plan(ON) == {'gun': (red, red)}


def test_unlit_materials_and_stock_textures_of_a_mod_are_left_alone(editor):
    editor.vmts['lights'] = '"UnlitGeneric"\n{\n}\n'
    assert set(editor.plan(ON)) == {'gun'}
    editor.p.custom_vpk_mode = True
    assert editor.plan(ON) == {}


def noise(path, seed):
    Image.fromarray((np.random.default_rng(seed).random((16, 16, 3)) * 255).astype('uint8')).save(path)
    return str(path)


def test_each_side_gets_the_normal_of_its_picture(tmp_path):
    image, blue = noise(tmp_path / 'p.png', 1), noise(tmp_path / 'q.png', 2)
    for name in ('gun', 'gun_blue', 'lights', 'lights_blue', 'twin'):
        (tmp_path / f'{name}.vmt').write_text(
            '"VertexLitGeneric"\n{\n\t"$basetexture" "w/%s"\n'
            '\t"$phong" "1"\n\t"$basemapalphaphongmask" "1"\n}\n' % name, encoding='utf-8')
    for name, data in (('gun', b'1'), ('twin', b'1'), ('lights', b'2')):
        (tmp_path / f'{name}.vtf').write_bytes(data)
    slots = SimpleNamespace(vtf_output_path=tmp_path, vmt=lambda n: tmp_path / f'{n}.vmt',
                            vtf=lambda n: tmp_path / f'{n}.vtf',
                            patched_cdmaterials_path='console\\w\\',
                            tf2_textures_vpk='', tf2_misc_vpk='')
    Relief({'': (image, blue), 'lights': (image, None)}, 'gun', slots,
           lambda card: ((16, 16), 'DXT1', [], {}), False, str.lower,
           lambda name: blue_vmt(name, {}, tmp_path)).apply()

    def bump(name):
        text = (tmp_path / f'{name}.vmt').read_text().replace('\\', '/')
        return next((line.split('"')[3].rsplit('/', 1)[-1] for line in text.splitlines()
                     if '$bumpmap' in line), None)
    assert bump('gun') == bump('twin') == 'gun_normal'      # та же текстура - тот же рельеф
    assert bump('gun_blue') == 'gun_blue_normal'
    assert bump('lights') == 'lights_normal' and bump('lights_blue') is None
    assert (tmp_path / 'gun_normal.vtf').read_bytes() != (tmp_path / 'gun_blue_normal.vtf').read_bytes()
    # С рельефом маска блеска переезжает в альфу нормали
    masked = [n for n in ('gun', 'gun_blue', 'lights_blue')
              if 'basemapalphaphongmask' in (tmp_path / f'{n}.vmt').read_text()]
    assert masked == ['lights_blue']


def test_game_gold_of_the_made_blue_team_stays_flat(editor):
    """Игровой картинкой едет только синее золото, рельеф был лишь у него"""
    red, gold = paint(editor, 'gun'), str(editor.dir / 'gold.png')
    Image.new('RGB', (8, 8), 'yellow').save(gold)
    editor.t.australium_mat_name, editor.t.australium_frame = 'gun_gold', gold
    assert set(editor.plan(ON, {'gun_gold_blue': gold})) == {'gun'}
    assert set(editor.plan(ON, {'gun_gold_blue': red})) == {'gun', 'gun_gold_blue'}
