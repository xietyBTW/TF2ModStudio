"""Свои файлы эффектов, новый корневой эффект и манифест частиц в моде"""

import pytest

pytest.importorskip("srctools.dmx")

from src.services import particle_files, work_store  # noqa: E402
from src.services.particle_editor.export import manifest_files, manifest_with  # noqa: E402
from src.services.particle_editor_service import ParticleEditorService  # noqa: E402

GAME = ('particles_manifest\r\n{\r\n'
        '\t\t"file"\t\t"!particles/error.pcf"\r\n'
        '\t\t"file"\t\t"particles/smoke_blackbillow.pcf"\r\n}\r\n')


@pytest.fixture
def own(tmp_path, monkeypatch):
    monkeypatch.setattr(work_store, 'WORK_DIR', tmp_path)
    return tmp_path


def test_new_file_opens_with_its_effect(own):
    made = particle_files.create('My Beam!')
    assert made['name'] == 'My_Beam'
    assert particle_files.is_own(made['key'])
    assert particle_files.list_own() == [made]

    svc = ParticleEditorService()
    svc.load_file(made['key'])
    assert list(svc.systems_json()) == ['My_Beam']

    assert 'error' in particle_files.create('My_Beam')
    assert 'error' in particle_files.create('луч')


def test_root_effect_is_nobodys_child(own):
    svc = ParticleEditorService()
    svc.load_file(particle_files.create('fx')['key'])

    assert svc.add_system() == 'new_effect'
    assert svc.add_system() == 'new_effect2'
    assert svc.add_system('fx') is None
    systems = svc.systems_json()
    assert all(not s['children'] for s in systems.values())
    assert systems['new_effect']['emitters'][0]['functionName'] == 'emit_instantaneously'


def test_manifest_keeps_game_lines_and_adds_own():
    text = manifest_with(GAME, 'particles/my_beam.pcf')
    assert text.startswith(GAME.rsplit('}', 1)[0])
    assert text.endswith('\t\t"file"\t\t"!particles/my_beam.pcf"\r\n}\r\n')
    # Файл из игры уже в манифесте, с «!» и без
    assert manifest_with(GAME, 'particles/error.pcf') is None
    assert manifest_with(GAME, 'particles/Smoke_BlackBillow.pcf') is None


def test_game_file_needs_no_manifest():
    svc = ParticleEditorService()
    svc.source_path = 'vpk:particles/item_fx.pcf'
    assert manifest_files(svc, '') == {}


def test_own_textures_survive_reopen(own, tmp_path):
    from PIL import Image

    made = particle_files.create('fx')
    svc = ParticleEditorService()
    svc.load_file(made['key'])
    mat = svc._find_definition('fx')['material'].val_str
    png = tmp_path / 'glow.png'
    Image.new('RGBA', (64, 64), (255, 255, 255, 200)).save(png)
    assert svc.set_material_texture(mat, str(png), '', max_size=64)
    svc.save(made['key'])
    particle_files.save_textures(svc, made['key'])

    again = ParticleEditorService()
    again.load_file(made['key'])
    particle_files.load_textures(again, made['key'])
    assert again._active_custom_files() == svc._active_custom_files()
    info = again.materials_json('', names=[mat])[mat]
    assert info['dataUrl'].startswith('data:image/png') and info['width'] == 64

    # Сброс текстуры убирает её файлы и из папки при следующем сохранении
    again.reset_material_texture(mat)
    particle_files.save_textures(again, made['key'])
    assert not [p for p in particle_files.textures_dir(made['key']).rglob('*') if p.is_file()]


def test_copy_of_own_file_opens_as_the_file(own, tmp_path_factory):
    made = particle_files.create('fx')['key']
    elsewhere = tmp_path_factory.mktemp('upload') / 'fx.pcf'
    elsewhere.write_bytes(open(made, 'rb').read())
    assert particle_files.own_twin(str(elsewhere)) == made

    elsewhere.write_bytes(b'other')
    assert particle_files.own_twin(str(elsewhere)) == str(elsewhere)
    assert particle_files.own_twin(made) == made


def test_broken_texture_does_not_block_opening(own):
    made = particle_files.create('fx')['key']
    folder = particle_files.textures_dir(made) / 'materials' / 'effects'
    folder.mkdir(parents=True)
    (folder / 'bad.vmt').write_text('"SpriteCard" { "$basetexture" "effects/bad" }')
    (folder / 'bad.vtf').write_bytes(b'VTF\0' + b'\xff' * 40)
    (folder / 'junk.vmt').write_bytes(b'\x00\xff{{{')
    (folder / 'odd.vmt').mkdir()     # чтение падает: сама защита

    svc = ParticleEditorService()
    svc.load_file(made)
    particle_files.load_textures(svc, made)
    assert svc._active_custom_files() == {}


def test_textures_stay_inside_their_folder(own, monkeypatch):
    from src.services.particle_editor import export

    made = particle_files.create('fx')['key']
    folder = particle_files.textures_dir(made)
    monkeypatch.setattr(export, 'active_custom_files',
                        lambda pcf: {'../../escaped.vtf': b'x', 'materials/ok.vtf': b'y'})
    particle_files.save_textures(None, made)
    assert (folder / 'materials' / 'ok.vtf').is_file()
    assert not (folder.parent.parent / 'escaped.vtf').exists()

    # VMT своей папки не может подтянуть файл снаружи
    outside = folder.parent / 'stolen.vtf'
    outside.write_bytes(b'VTF\0')
    (folder / 'materials' / 'x.vmt').write_text('"SpriteCard" { "$basetexture" "../../stolen" }')
    calls = []
    monkeypatch.setattr('src.services.particle_editor.materials._vtf_to_png',
                        lambda raw: calls.append(raw))
    svc = ParticleEditorService()
    svc.load_file(made)
    particle_files.load_textures(svc, made)
    assert calls == []
