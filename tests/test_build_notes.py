"""Сборка не молчит о том, чего не сделала"""

from types import SimpleNamespace

import pytest
from PIL import Image

from src.app.api.catalog import controls_for
from src.services import build_notes
from src.services.texture_build import panel_extras
from src.services.texture_build.material_maps import build_material_maps


@pytest.fixture
def notes():
    got = []
    build_notes.send_to(got.append)
    yield got
    build_notes.send_to(None)


def test_notes_follow_the_message_as_lines():
    assert build_notes.with_notes('Готово', [], 'ru') == 'Готово'
    assert build_notes.with_notes('Готово', ['а', '', 'б', 'а'], 'ru') == 'Готово\n\nВнимание:\n- а\n- б'


def test_map_without_a_picture_is_reported(tmp_path, notes):
    vmt = tmp_path / 'w.vmt'
    vmt.write_text('"VertexLitGeneric"\n{\n\t"$basetexture" "w/w"\n}\n', encoding='utf-8')
    build_material_maps({'w': {'detail': {'enabled': True, 'image': str(tmp_path / 'gone.png')}}},
                        tmp_path, 'w', vmt, 'w\\', (64, 64), base_image_path=None,
                        is_normal_map=False)
    assert notes == ['Карта $detail материала w не добавлена: нет картинки']


def test_broken_picture_of_an_extra_material_stops_the_build(tmp_path):
    bad = tmp_path / 'bad.png'
    bad.write_bytes(b'not a picture')
    good = tmp_path / 'good.png'
    Image.new('RGB', (8, 8)).save(good)
    with pytest.raises(RuntimeError, match='grip'):
        panel_extras.run_extra_render_jobs(
            [('grip', str(bad), (8, 8), 'DXT1', [], {}), ('w', str(good), (8, 8), 'DXT1', [], {})],
            tmp_path, tmp_path / 'w.vmt', 'w\\', 'test')


def test_finished_mod_is_not_called_cancelled(monkeypatch):
    from src.services import custom_vpk_service, vpk_service
    from src.services.build_request import BuildRequest

    asked = SimpleNamespace(cancel=None)

    def build(**kwargs):
        asked.cancel = kwargs['cancel_callback']
        return True, 'ok'

    monkeypatch.setattr(custom_vpk_service.CustomVPKService, 'build_custom_mod', staticmethod(build))
    request = BuildRequest(mode='custom', image_path=None, filename='m.vpk', size=(64, 64),
                           format_type='DXT1', custom_vpk_source_path='m.vpk')
    result = vpk_service.VPKService.build_with_progress(request, cancel_callback=lambda: True)
    assert result == (True, 'ok', False)
    assert asked.cancel()


def test_spy_masks_offer_only_what_goes_into_the_mod():
    rules = controls_for('spy_masks')
    assert not (rules['normal_map'] or rules['material_maps'] or rules['replace_model'])
