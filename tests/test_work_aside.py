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


def _start_again(disk, *names):
    """Каждую картинку кладут в новом сеансе на предмет, открытый без работы"""
    for name in names:
        app = _open()
        _paint(app, _picture(disk, name))
    return app


def _reachable(app):
    """Что по очереди показывает «Вернуть правки», пока не пойдёт по кругу"""
    seen = []
    while (now := _on_disk()) not in seen:
        seen.append(now)
        assert app.works.swap() == {'key': KEY}
        assert app.works.load(asked=True)
    return seen


def test_saved_work_outlives_any_number_of_fresh_starts(saved, disk):
    app = _start_again(disk, 'second', 'third', 'fourth')
    assert _reachable(app) == [b'fourth', b'third', b'second', b'old']


def test_undo_brings_back_the_last_one_and_keeps_the_rest(saved, disk):
    app = _start_again(disk, 'second', 'third')
    app.preview.forget_user_edits()
    app._autosave()
    assert 'error' in app.works.swap() and _on_disk() == b'second'
    assert app.works.load(asked=True)
    assert _reachable(app) == [b'second', b'old']


def test_draft_keeps_only_the_last_one_aside(disk):
    app = _start_again(disk, 'first', 'second', 'third')
    assert _reachable(app) == [b'third', b'second']
    pictures = {p.name for p in (work_store.work_dir() / KEY / 'files').iterdir()}
    assert pictures == {'second.png', 'third.png'}


def test_work_set_aside_before_the_queue_is_still_there(saved, disk):
    folder = work_store.work_dir() / KEY
    (folder / work_store.ASIDE).write_bytes((folder / 'edits.json').read_bytes())
    app = _start_again(disk, 'second')
    assert b'old' in _reachable(app)


def test_busy_file_does_not_cost_the_saved_work(saved, disk, monkeypatch):
    _start_again(disk, 'second')

    def busy(folder):
        raise PermissionError('antivirus')
    with monkeypatch.context() as held:
        held.setattr(work_store, '_asides', busy)
        _start_again(disk, 'third')
        assert _on_disk() == b'second'
    assert _reachable(_start_again(disk, 'third')) == [b'third', b'second', b'old']


def test_failed_swap_keeps_the_current_work_on_disk(saved, disk, monkeypatch):
    app = _start_again(disk, 'second')
    with monkeypatch.context() as held:
        held.setattr(work_store, '_put_asides', lambda *_: False)
        assert not work_store.swap_aside(app._work_key())
    assert _on_disk() == b'second'
    assert _reachable(app) == [b'second', b'old']


def test_unreadable_old_work_is_not_overwritten(saved, disk, monkeypatch):
    monkeypatch.setattr(work_store, 'set_aside', lambda key: False)
    _paint(saved, _picture(disk, 'new'))
    assert _on_disk() == b'old'
