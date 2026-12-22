"""Предмет с работой открыли из каталога и начали править: прежнее не пропадает"""

from pathlib import Path

import pytest

from src.config.app_config import AppConfig
from src.services import work_store

KEY = 'scout_c_bat__c_bat'


@pytest.fixture
def disk(tmp_path, monkeypatch):
    monkeypatch.setattr(work_store, 'WORK_DIR', tmp_path / 'work')
    monkeypatch.setattr(AppConfig, 'load_config', staticmethod(lambda: {}))
    return tmp_path


def _picture(folder, name):
    path = folder / f'{name}.png'
    path.write_bytes(name.encode())
    return str(path)


def _open():
    """Свежий сеанс с битой: так предмет открывает каталог"""
    from src.app.session import AppSession
    app = AppSession()
    app._mode = 'scout_c_bat'
    app.preview.begin_item('c_bat', 'scout_c_bat')
    app._edits_reset()
    assert app._work_key() == KEY
    return app


def _paint(app, path):
    app.preview.textures.set_texture('mat', path)
    app._autosave()


def _on_disk():
    edits = work_store.load(KEY)
    return Path(edits['textures']['red']['mat']).read_bytes() if edits else None


@pytest.fixture
def saved(disk):
    """Бита с сохранённой работой, открытая заново без неё"""
    first = _open()
    _paint(first, _picture(disk, 'old'))
    assert first.works.keep()['kept']
    return _open()


def test_first_edit_sets_the_saved_work_aside(saved, disk):
    _paint(saved, _picture(disk, 'new'))
    _paint(saved, _picture(disk, 'newer'))
    assert _on_disk() == b'newer'
    state = saved.works.state()
    assert state['has_aside'] and state['kept']


def test_undone_edit_leaves_the_saved_work_as_it_was(saved, disk):
    _paint(saved, _picture(disk, 'new'))
    saved.preview.forget_user_edits()
    saved._autosave()
    assert _on_disk() == b'old'
    assert work_store.is_kept(KEY) and not work_store.has_aside(KEY)
    _paint(saved, _picture(disk, 'again'))
    assert work_store.has_aside(KEY)


def test_saving_nothing_does_not_delete_the_work(saved):
    saved._autosave()
    assert _on_disk() == b'old'


def test_swap_goes_there_and_back(saved, disk):
    _paint(saved, _picture(disk, 'new'))
    assert saved.works.swap() == {'key': KEY}
    assert not saved.preview.has_user_edits()
    assert _on_disk() == b'old'
    assert saved.works.load(asked=True)
    assert saved.works.swap() == {'key': KEY}
    assert _on_disk() == b'new'


def test_keep_by_hand_respects_it_too(saved, disk, monkeypatch):
    monkeypatch.setattr(AppConfig, 'load_config', staticmethod(lambda: {'save_edits': False}))
    _paint(saved, _picture(disk, 'new'))
    assert _on_disk() == b'old'
    saved.works.keep()
    assert _on_disk() == b'new' and work_store.has_aside(KEY)


def test_continued_work_is_simply_rewritten(saved, disk):
    assert saved.works.load(asked=True)
    _paint(saved, _picture(disk, 'new'))
    assert _on_disk() == b'new' and not work_store.has_aside(KEY)


def test_undo_after_restore_stops_at_the_work(saved, disk, monkeypatch):
    monkeypatch.setattr(saved.custom_model, 'restore', lambda lang: False)
    monkeypatch.setattr(saved, 'view_state', dict)
    saved.works.restore()
    _paint(saved, _picture(disk, 'new'))
    saved.undo_edits(-1)
    assert _on_disk() == b'old'
    assert 'error' in saved.undo_edits(-1)


def test_unreadable_old_work_is_not_overwritten(saved, disk, monkeypatch):
    monkeypatch.setattr(work_store, 'set_aside', lambda key: False)
    _paint(saved, _picture(disk, 'new'))
    assert _on_disk() == b'old'
