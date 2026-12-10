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
