"""Рельеф: одно правило, каким карточкам он нужен, на превью и сборку"""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from src.app.relief import ReliefEditor
from src.domain.preview.texture_state import PreviewTextureState
from src.services.build_request import BuildRequest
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
    p = SimpleNamespace(textures=t, misc_materials=[], texture_overrides={}, custom_vpk_mode=False,
                        custom_smd_path=None, weapon_key='c_gun')
    vmts = {}
    host = SimpleNamespace(
        preview=p, _card_key=lambda c: c or t.material_names[0],
        materials=SimpleNamespace(open_vmt=lambda c: {'content': vmts.get(c, '"VertexLitGeneric"\n{\n}\n')}))
    return SimpleNamespace(plan=ReliefEditor(host).plan, p=p, t=t, vmts=vmts, dir=tmp_path)


def paint(e, name):
    path = str(e.dir / f'own_{name}.png')
    Image.new('RGB', (8, 8), 'red').save(path)
    e.t.textures[Team.RED][name] = path
    return path


def test_relief_goes_where_the_picture_is(editor):
    assert editor.plan({}) == {}
    assert set(editor.plan(ON)) == {'lights', 'gun'}        # своих нет - игровым
    path = paint(editor, 'gun')
    assert editor.plan(ON) == {'gun': path}


def test_gear_of_a_card_beats_the_common_switch(editor):
    paint(editor, 'gun')
    editor.p.texture_overrides = {'lights': {'options': ON}, 'gun': {'options': {}}}
    assert set(editor.plan(ON)) == {'lights'}
    assert set(editor.plan(ON, screen=ON, editing='gun')) == {'lights', 'gun'}


def test_unlit_materials_and_stock_textures_of_a_mod_are_left_alone(editor):
    editor.vmts['lights'] = '"UnlitGeneric"\n{\n}\n'
    assert set(editor.plan(ON)) == {'gun'}
    editor.p.custom_vpk_mode = True
    assert editor.plan(ON) == {}


def test_request_turns_relief_on_only_for_the_planned():
    request = BuildRequest(mode='m', image_path=None, filename='a.vpk', size=(8, 8), format_type='DXT1',
                           vtf_options=dict(ON), relief={'gun': 'x.png'})
    assert request.vtf_for('gun', 'lights')[3]['normal']
    assert not request.vtf_for('lights', 'lights')[3]['normal']
    request.relief = {'': 'x.png'}
    assert request.vtf_for('gun', 'gun')[3]['normal']


def test_extra_material_and_its_blue_side_get_the_normal(tmp_path):
    image = tmp_path / 'p.png'
    Image.fromarray((np.random.default_rng(1).random((16, 16, 3)) * 255).astype('uint8')).save(image)
    for name in ('gun', 'gun_blue', 'lights'):
        (tmp_path / f'{name}.vmt').write_text(
            '"VertexLitGeneric"\n{\n\t"$basetexture" "w/%s"\n}\n' % name, encoding='utf-8')
    slots = SimpleNamespace(vtf_output_path=tmp_path, vmt=lambda n: tmp_path / f'{n}.vmt',
                            patched_cdmaterials_path='console\\w\\',
                            tf2_textures_vpk='', tf2_misc_vpk='')
    Relief({'gun': str(image), 'lights': str(image)}, 'lights', slots,
           lambda card: ((16, 16), 'DXT1', [], dict(ON)), False, str.lower,
           lambda name: blue_vmt(name, {}, tmp_path)).apply()
    assert (tmp_path / 'gun_normal.vtf').is_file()
    assert not (tmp_path / 'lights_normal.vtf').exists()    # главный строится сам
    for name in ('gun', 'gun_blue'):
        assert 'console/w/gun_normal' in (tmp_path / f'{name}.vmt').read_text().replace('\\', '/')
