"""
Сборка без своей текстуры (AppSession.build)

- есть другая правка (VMT, карты, модель…) - мод собирается, главная игровая,
  и о ней не спрашивают (main_from_game);
- правок нет - страницу просят переспросить (confirm_empty), с allow_empty
  собирается игровой мод;
- правлена одна гирлянда - оружие в мод не идёт (главная из игры не нужна)

И что о ходе сборки узнаёт страница: подшаг помечен, ошибка приходит один
раз, отмена ошибкой не считается
"""

from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.app.relief import ReliefEditor
from src.app.build_editor import BuildEditor
from src.app.session import AppSession
from src.domain.preview.session import PreviewSession
from src.domain.preview.texture_state import SINGLE_TEX_KEY
from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL, Team


def _session() -> AppSession:
    s = AppSession.__new__(AppSession)       # без воркеров и конфига
    s.preview = PreviewSession()
    s.preview.weapon_key = 'c_pistol'
    s.preview.textures.material_names = ['c_pistol']
    s._mode = 'normal'
    s._hat_key, s._vpk_mod_path = '', None
    s._export_settings = lambda: ('no_such_folder', 'PNG')
    s.building = BuildEditor(s)
    s.relief = ReliefEditor(s)
    s.tf2_paths = lambda: {'root': 'C:/tf2'}
    s.parts = MagicMock(bake_plan=lambda paths: {}, baked_path=lambda p: p)
    s.charms = MagicMock(pictures=dict, shown=list)
    s.arms = MagicMock(pictures=dict, worn=list)
    s._tint_risks = lambda paths: {}
    s.decor = SimpleNamespace(builds=lambda root: [], baked=lambda: '')
    s._put = lambda *a, **k: None
    s.materials = SimpleNamespace(vmt_target=lambda card='': ('c_pistol', card or 'c_pistol'),
                                  name_vmt_edits=lambda key: None)
    return s


def _build(s, params=None, edited_vmt=None):
    captured = {}

    def worker(request=None, prepare=None):                    # noqa: N802
        captured['request'] = request
        return MagicMock()

    with patch('src.services.build_worker.BuildWorker', worker), \
         patch('src.config.app_config.AppConfig.load_config', return_value={}), \
         patch('src.services.edited_vmt_service.EditedVMTService.get_edited_vmt',
               return_value=edited_vmt):
        res = s.building.build({'filename': 'x.vpk', **(params or {})})
    return res, captured.get('request')


class BuildWithoutTextureTests(unittest.TestCase):

    def test_no_changes_asks_first(self):
        res, request = _build(_session())
        self.assertEqual(res, {'confirm_empty': True})
        self.assertIsNone(request)
        mod = _session()
        mod.preview.custom_vpk_mode = True
        self.assertEqual(_build(mod)[0], {'confirm_empty': 'mod'})

    def test_blue_picture_alone_builds_and_leaves_red_in_the_game(self):
        for cards in ([SINGLE_TEX_KEY], ['c_pistol', 'c_scope']):
            with self.subTest(cards=cards), tempfile.TemporaryDirectory() as tmp:
                blue = os.path.join(tmp, 'blue.png')
                open(blue, 'wb').close()
                s = _session()
                t = s.preview.textures
                t.material_names, t.active_team = cards, Team.BLU
                t.blu_frames = ['game_blue.png']
                t.textures[Team.BLU][cards[0]] = blue
                res, request = _build(s)
                self.assertTrue(res.get('started'), res)
                self.assertTrue(request.main_from_game)
                self.assertNotIn('c_pistol', request.panel_extra_textures or {})

    def test_build_anyway_uses_game_texture(self):
        res, request = _build(_session(), {'allow_empty': True})
        self.assertTrue(res.get('started'), res)
        self.assertEqual(request.image_path, EXTRA_TEX_USE_GAME_ORIGINAL)
        self.assertTrue(request.main_from_game)

    def test_vmt_edit_alone_is_a_change(self):
        # Правка синего тоже правка: на какой команде её сделали, неважно
        s = _session()
        s.preview.vmt.texts = {'c_pistol_blue': '"VertexLitGeneric"\n{\n}\n'}
        res, request = _build(s)
        self.assertTrue(res.get('started'), res)
        self.assertTrue(request.main_from_game)

    def test_material_maps_alone_are_a_change(self):
        s = _session()
        s.preview.texture_maps = {'c_pistol': {'selfillum': {}}}
        res, request = _build(s)
        self.assertTrue(res.get('started'), res)

    def test_only_garland_keeps_the_decor_only_build(self):
        s = _session()
        s.decor = SimpleNamespace(builds=lambda root: [{'kind': 'xmas', 'mdl': 'm', 'textures': {}}],
                                  baked=lambda: '')
        res, request = _build(s)
        self.assertTrue(res.get('started'), res)
        self.assertIsNone(request.image_path)
        self.assertFalse(request.main_from_game)


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in self.slots:
            slot(*args)


class _Worker:
    """Воркер сборки без потока: сигналы стреляет сам тест"""

    def __init__(self, request=None, prepare=None):
        for name in ('request_extra_texture', 'request_extra_model',
                     'texture_mismatch_warning', 'progress', 'sub_progress',
                     'finished', 'error'):
            setattr(self, name, _Signal())
        self.mismatch_answers = []
        self.stopped = False

    def set_texture_mismatch_result(self, decision):
        self.mismatch_answers.append(decision)

    def isInterruptionRequested(self):                         # noqa: N802
        return self.stopped

    def start(self):
        pass


class BuildEventsTests(unittest.TestCase):
    """Что страница узнаёт о ходе сборки (анимация в полосе, buildfx.js)"""

    def setUp(self):
        self.s = _session()
        self.events = []
        self.s._put = lambda name, **kw: self.events.append((name, kw))
        with patch('src.services.build_worker.BuildWorker', _Worker), \
             patch('src.config.app_config.AppConfig.load_config', return_value={}), \
             patch('src.services.edited_vmt_service.EditedVMTService.get_edited_vmt',
                   return_value=None):
            self.s.building.build({'filename': 'x.vpk', 'allow_empty': True})
        self.w = self.s.building._build

    def _done(self):
        return [kw for name, kw in self.events if name == 'build_done']

    def test_substep_is_marked(self):
        self.w.progress.emit(40, 'Компиляция модели…')
        self.w.sub_progress.emit(-1, 'Упаковка файлов')
        steps = [kw for name, kw in self.events if name == 'build_progress']
        self.assertNotIn('sub', steps[0])
        self.assertTrue(steps[1]['sub'])

    def test_failure_is_reported_once(self):
        # BaseWorker.run: исключение шлёт error, а следом finished
        self.w.error.emit('boom')
        self.w.finished.emit(False, 'boom')
        self.assertEqual(self._done(), [{'ok': False, 'message': 'boom', 'cancelled': False,
                                         'filename': 'x.vpk', 'warnings': 0}])

    def test_success_counts_warnings(self):
        """Полоса показывает «Мод собран · имя · N предупреждений» - число отсюда"""
        self.w.finished.emit(True, 'VPK успешно создан: export\\x.vpk\n\nВнимание:'
                                   '\n- нет текстуры a\n- нет текстуры b')
        done = self._done()[0]
        self.assertEqual((done['ok'], done['filename'], done['warnings']), (True, 'x.vpk', 2))

    def test_stop_is_not_an_error(self):
        self.w.stopped = True
        self.w.finished.emit(False, 'Сборка отменена')
        self.assertTrue(self._done()[0]['cancelled'])

    def test_material_mismatch_lets_the_build_go_on(self):
        """Воркер продолжает только на 'continue'; True он считал отказом"""
        self.w.texture_mismatch_warning.emit('материалы не совпадают')
        self.assertEqual(self.w.mismatch_answers, ['continue'])


class VpkNameTests(unittest.TestCase):
    """Имя мода набрали без «.vpk» - сборка его дописывает, а не падает"""

    def test_extension_added_once(self):
        from src.shared.validators import vpk_file_name as _vpk_name
        self.assertEqual(_vpk_name('mymod', 'mod.vpk'), 'mymod.vpk')
        self.assertEqual(_vpk_name(' mymod.VPK ', 'mod.vpk'), 'mymod.VPK')
        self.assertEqual(_vpk_name('', 'mod.vpk'), 'mod.vpk')
        self.assertEqual(_vpk_name(None, 'sounds_mod'), 'sounds_mod.vpk')


if __name__ == '__main__':
    unittest.main()
