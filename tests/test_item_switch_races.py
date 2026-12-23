"""Быстрые переключения: опоздавшее от прошлого предмета не портит новый"""

import os
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

from src.app.session import AppSession
from src.services import work_keeper, work_store
from src.services.base_worker import BaseWorker, Signal


class _Worker(BaseWorker):
    ready = Signal(str)


def test_cancel_waits_for_the_running_handler_and_drops_the_rest():
    w, got = _Worker(), []
    inside, go = threading.Event(), threading.Event()

    def slow(value):
        inside.set()
        go.wait(2)
        got.append(value)

    w.ready.connect(slow)
    first = threading.Thread(target=w.ready.emit, args=('первый',))
    first.start()
    inside.wait(2)
    second = threading.Thread(target=w.ready.emit, args=('второй',))
    second.start()
    threading.Timer(0.1, go.set).start()
    w.cancel()
    assert got == ['первый']
    first.join()
    second.join()
    assert got == ['первый']


@pytest.fixture
def session(tmp_path):
    with mock.patch.object(work_store, 'WORK_DIR', tmp_path / 'work'), \
            mock.patch.object(work_keeper, 'is_enabled', lambda: True):
        s = AppSession()
        s._mode = 'scout_scattergun'
        s.preview.begin_item('scattergun', 'scout_scattergun')
        yield s


def _picture(folder: Path, name='own.png') -> str:
    path = folder / name
    path.write_bytes(b'png')
    return str(path)


def test_late_autosave_does_not_wipe_the_work_of_the_left_item(session, tmp_path):
    session.set_texture('gun', _picture(tmp_path))
    edits = tmp_path / 'work' / session._work_key() / 'edits.json'
    before = edits.read_bytes()
    session._leave_item()
    session.preview.begin_item('rocketlauncher', 'soldier_rocketlauncher')
    session.works.autosave()
    assert edits.read_bytes() == before


def test_picture_carried_to_the_previous_item_is_refused(session, tmp_path):
    was = session.view_state()['item']
    session._leave_item()
    assert 'error' in session.set_texture('gun', _picture(tmp_path), was)
    assert not session.preview.has_user_edits()


def test_moved_source_is_replaced_by_the_copy_of_the_work(session, tmp_path):
    path = _picture(tmp_path)
    session.set_texture('gun', path)
    os.remove(path)
    assert session.works.missing_files() == []
    shown = session.preview.textures.textures['red']['gun']
    assert os.path.isfile(shown) and 'work' in shown


def test_missing_source_without_a_copy_is_named(session, tmp_path):
    path = _picture(tmp_path)
    with mock.patch.object(work_keeper, 'is_enabled', lambda: False):
        session.set_texture('gun', path)
    os.remove(path)
    assert session.works.missing_files() == ['own.png']


def test_items_open_one_at_a_time(session):
    order = []

    def slow(*_a):
        order.append('in')
        time.sleep(0.05)
        order.append('out')
        return {'error': 'нет игры'}

    with mock.patch.object(session, 'tf2_paths', slow):
        both = [threading.Thread(target=call) for call in (
            lambda: session.load_skybox('sky_a'), lambda: session.load_vpk_mod('m.vpk'))]
        [t.start() for t in both]
        [t.join() for t in both]
    assert order[:2] == ['in', 'out']
