"""
Сохранение работы над предметом: что считается правкой и как она переживает
перезапуск

Главное правило, ради которого всё и делалось: производное (имена материалов,
игровые оригиналы, кадры команд) в работу НЕ попадает - оно приезжает заново с
моделью, а сохранённое замёрзло бы путями во временные папки
"""

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from src.domain.preview.session import PreviewSession
from src.services import work_keeper, work_store
from src.shared.constants import Team


class UserEditsTests(unittest.TestCase):
    """Граница «моё / производное» в домене"""

    def _session(self) -> PreviewSession:
        s = PreviewSession()
        # Правки человека
        s.textures.set_texture('scattergun', 'C:/my/skin.png')
        s.texture_maps['scattergun'] = {'rimlight': {'enabled': True}}
        s.texture_overrides['scattergun'] = {'size': [1024, 1024]}
        s.custom_qc_text = '$modelname "a.mdl"'
        # Производное: приедет с моделью заново
        s.textures.material_names = ['scattergun', 'scattergun_extra']
        s.textures.vpk_red_tex_map = {'scattergun': 'C:/temp/game.png'}
        s.textures.red_frames = ['C:/temp/frame0.png']
        s.misc_materials = ['eyeball_r']
        s.current_object = ('mode', 'C:/temp/model.obj', 'C:/temp/tex.png')
        return s

    def test_derived_data_never_gets_saved(self):
        edits = self._session().user_edits()
        flat = json.dumps(edits, ensure_ascii=False)
        for leaked in ('material_names', 'vpk_red_tex_map', 'red_frames',
                       'misc_materials', 'current_object', 'game.png',
                       'frame0.png', 'model.obj'):
            self.assertNotIn(leaked, flat, leaked)

    def test_edits_survive_a_round_trip(self):
        edits = self._session().user_edits()
        back = PreviewSession()
        back.apply_user_edits(edits)
        self.assertEqual(back.textures.textures[Team.RED]['scattergun'],
                         'C:/my/skin.png')
        self.assertEqual(back.texture_maps['scattergun'],
                         {'rimlight': {'enabled': True}})
        self.assertEqual(back.texture_overrides['scattergun'],
                         {'size': [1024, 1024]})
        self.assertEqual(back.custom_qc_text, '$modelname "a.mdl"')

    def test_style_keys_survive_json(self):
        """Ключи стилей - числа, а в JSON станут строками"""
        s = PreviewSession()
        s.textures.skin_info = {'num_skins': 2}
        s.textures.active_skin = 1
        s.textures.set_texture('mat', 'C:/my/style.png')
        edits = json.loads(json.dumps(s.user_edits()))
        back = PreviewSession()
        back.apply_user_edits(edits)
        self.assertEqual(back.textures.skin_overrides[1]['mat'], 'C:/my/style.png')

    def test_empty_session_has_nothing_to_save(self):
        self.assertFalse(PreviewSession().has_user_edits())
        self.assertTrue(self._session().has_user_edits())

    def test_forgetting_clears_only_the_edits(self):
        s = self._session()
        s.forget_user_edits()
        self.assertFalse(s.has_user_edits())
        # Производное осталось: модель на экране никуда не делась
        self.assertEqual(s.textures.material_names,
                         ['scattergun', 'scattergun_extra'])


class WorkStoreTests(unittest.TestCase):
    """Хранилище: владение файлами, пропажи, версия формата"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._patch = patch.object(work_store, 'WORK_DIR',
                                   Path(self._tmp.name) / 'work')
        self._patch.start()
        self.key = work_store.key_for('scout_c_scattergun', 'c_scattergun')

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def _texture(self, name: str = 'skin.png') -> str:
        path = Path(self._tmp.name) / name
        path.write_bytes(b'png')
        return str(path)

    def test_key_is_filesystem_safe(self):
        """Ключом бывает путь к MDL - в имя папки его класть нельзя как есть"""
        key = work_store.key_for('hat', 'models/player/items/scout/hat.mdl')
        self.assertNotIn('/', key)
        self.assertNotIn('\\\\', key)

    def test_long_keys_do_not_collide(self):
        """У мастерской пути длинные и различаются В КОНЦЕ: обрезка сводила
        два предмета в одну папку, и работа над вторым ложилась поверх первой"""
        base = ('models/workshop/player/items/demoman/'
                'hwn2019_the_horrible_horns_of_the_haunted/'
                'hwn2019_the_horrible_horns_of_the_haunted')
        first = work_store.key_for('hat', base + '_demo.mdl')
        second = work_store.key_for('hat', base + '_soldier.mdl')
        self.assertNotEqual(first, second)
        self.assertLessEqual(len(first), 120)
        # Короткий ключ остаётся прежним: старые работы никуда не переезжают
        self.assertEqual(work_store.key_for('scout_c_scattergun', 'c_scattergun'),
                         'scout_c_scattergun__c_scattergun')

    def test_non_latin_names_do_not_collide(self):
        names = ['пушка.vpk', 'ракета.vpk', 'Скаттерган.vpk', 'мой мод 1.vpk', 'твой мод 1.vpk']
        self.assertEqual(len({work_store.key_for('custom', n) for n in names}), len(names))
        # Регистр Windows не различает: это один файл
        self.assertEqual(work_store.key_for('custom', 'Пушка.vpk'),
                         work_store.key_for('custom', 'пушка.vpk'))

    def test_work_saved_under_the_old_key_stays_with_its_mod(self):
        """Прежние версии клали все русские имена одной длины в `custom___.vpk`"""
        work_store.save('custom___.vpk', {'textures': {'red': {'m': self._texture()}}},
                        item={'mode': 'custom', 'mod': 'D:/mods/Пушка.vpk'})
        self.assertEqual(work_store.key_for('custom', 'пушка.vpk'), 'custom___.vpk')
        self.assertNotEqual(work_store.key_for('custom', 'ракета.vpk'), 'custom___.vpk')

    def test_referenced_files_are_copied_next_to_the_work(self):
        """Текстура пришла через браузер и лежит во временной папке системы:
        оставить ссылку на неё - значит потерять работу при первой чистке"""
        source = self._texture()
        work_store.save(self.key, {'textures': {'red': {'mat': source}}})
        saved = work_store.load(self.key)['textures']['red']['mat']
        self.assertNotEqual(saved, source)
        self.assertTrue(Path(saved).is_file())
        Path(source).unlink()
        self.assertTrue(Path(work_store.load(self.key)['textures']['red']['mat']).is_file())

    def test_part_images_are_copied_too(self):
        """Картинка части лежит там же, где любая другая присланная страницей:
        без копии «покрасил ствол» терялось бы вместе с исходником"""
        source = self._texture()
        work_store.save(self.key, {'part_textures': {'mat': {'1': source}}})
        saved = work_store.load(self.key)['part_textures']['mat']['1']
        self.assertNotEqual(saved, source)
        self.assertTrue(Path(saved).is_file())

    def test_saving_twice_does_not_pile_up_copies(self):
        source = self._texture()
        work_store.save(self.key, {'textures': {'red': {'mat': source}}})
        first = work_store.load(self.key)
        work_store.save(self.key, first)
        files = list((Path(self._tmp.name) / 'work' / self.key / 'files').iterdir())
        self.assertEqual(len(files), 1)

    def test_same_name_same_size_but_different_files_do_not_merge(self):
        """Два `texture.png` одного размера - обычное дело (одна программа,
        одни размеры). По размеру работа показывала вместо второй первую"""
        first = Path(self._tmp.name) / 'a' / 'texture.png'
        second = Path(self._tmp.name) / 'b' / 'texture.png'
        for path, data in ((first, b'AAAA'), (second, b'BBBB')):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        work_store.save(self.key, {'textures': {
            'red': {'one': str(first), 'two': str(second)}}})
        saved = work_store.load(self.key)['textures']['red']
        self.assertNotEqual(saved['one'], saved['two'])
        self.assertEqual(Path(saved['one']).read_bytes(), b'AAAA')
        self.assertEqual(Path(saved['two']).read_bytes(), b'BBBB')

    def test_orphaned_copies_are_swept_after_the_write(self):
        """Склейка частей приходит каждый раз новым именем, и её копия
        оставалась в работе навсегда: 24 МБ там, где нужен один файл"""
        first, second = self._texture('parts_1.png'), self._texture('parts_2.png')
        Path(second).write_bytes(b'png-2')          # другой размер, другое имя
        files = Path(self._tmp.name) / 'work' / self.key / 'files'

        work_store.save(self.key, {'textures': {'red': {'mat': first}}})
        self.assertEqual([f.name for f in files.iterdir()], ['parts_1.png'])

        work_store.save(self.key, {'textures': {'red': {'mat': second}}})
        self.assertEqual([f.name for f in files.iterdir()], ['parts_2.png'])

    def test_style_snapshots_live_in_the_work_with_their_own_copies(self):
        """Снимок соседнего стиля шапки - часть той же работы: его картинка
        копируется к себе, читается обратно и переживает уборку, исчезнувший
        файл отбрасывается, как у самих правок"""
        active = self._texture('style0.png')
        other = self._texture('style1.png')
        files = Path(self._tmp.name) / 'work' / self.key / 'files'
        styles = {1: {'models': {'': 'm.mdl'}, 'image_path': other,
                      'edits': {'textures': {'red': {'mat': other}}}}}
        work_store.save(self.key, {'textures': {'red': {'mat': active}}}, styles)
        self.assertEqual(sorted(f.name for f in files.iterdir()),
                         ['style0.png', 'style1.png'])

        back = work_store.styles_of(self.key)
        self.assertEqual(list(back), [1])
        self.assertEqual(back[1]['models'], {'': 'm.mdl'})
        self.assertTrue(back[1]['image_path'].startswith(str(files)))
        self.assertTrue(Path(back[1]['edits']['textures']['red']['mat']).is_file())

        # Стиль остался один - копия соседа уходит вместе со снимком
        work_store.save(self.key, {'textures': {'red': {'mat': active}}})
        self.assertEqual([f.name for f in files.iterdir()], ['style0.png'])
        self.assertEqual(work_store.styles_of(self.key), {})

    def test_a_work_can_hold_only_style_snapshots(self):
        """Правлен только соседний стиль, показанный - игровой: работа всё
        равно есть, иначе снимок терялся бы вместе с ней"""
        other = self._texture('style1.png')
        styles = {1: {'models': {}, 'edits': {'textures': {'red': {'mat': other}}}}}
        self.assertIsNotNone(work_store.save(self.key, {}, styles))
        self.assertEqual(list(work_store.styles_of(self.key)), [1])

    def test_sweep_never_touches_a_failed_write(self):
        """Правки не легли на диск - значит на диске осталась прошлая работа,
        и удалять её файлы нельзя"""
        source = self._texture()
        work_store.save(self.key, {'textures': {'red': {'mat': source}}})
        files = Path(self._tmp.name) / 'work' / self.key / 'files'
        with patch('src.shared.file_utils.write_bytes_atomic', side_effect=OSError('диск полон')):
            self.assertIsNone(
                work_store.save(self.key, {'force_team': True}))
        self.assertEqual([f.name for f in files.iterdir()], ['skin.png'])

    def test_lost_files_leave_with_everything_that_needs_them(self):
        img = Path(self._tmp.name) / 'a.png'
        img.write_bytes(b'x')
        here, gone = str(img), str(img) + '.gone'
        edits = {
            'australium_user_tex': gone,
            'part_textures': {'m': {'1': [{'path': gone}, {'path': here, 'fit': 'cover'}],
                                    '2': {'path': gone}}},
            'texture_maps': {'m': {'normal': {'image': gone},
                                   'rimlight': {'enabled': True, 'rim_image': gone}}},
        }
        self.assertEqual(work_store._prune(edits), {
            'australium_user_tex': None,
            'part_textures': {'m': {'1': [{'path': here, 'fit': 'cover'}]}},
            'texture_maps': {'m': {'rimlight': {'enabled': True, 'rim_mask': 'all'}}},
        })

    def test_item_identity_survives_and_is_not_lost_by_a_blind_save(self):
        """По имени папки шапку не найти: слаг от `…/hat.mdl` не ведёт ни к
        имени в каталоге, ни к иконке, ни к самой модели"""
        item = {'mode': 'hat', 'key': 'models/player/items/scout/hat.mdl',
                'per_class': {'scout': 'models/player/items/scout/hat.mdl'}}
        work_store.save(self.key, {'force_team': True}, item=item)
        self.assertEqual(work_store.item_of(self.key), item)

        # Вызов, который про опознание не думал, не должен его стирать
        work_store.save(self.key, {'force_team': False})
        self.assertEqual(work_store.item_of(self.key)['key'], item['key'])
        self.assertEqual(work_store.list_drafts()[0]['item'], item)

    def test_work_without_identity_is_not_an_error(self):
        """Работы, записанные до опознания, обязаны читаться как раньше"""
        work_store.save(self.key, {'force_team': True})
        self.assertEqual(work_store.item_of(self.key), {})
        self.assertEqual(work_store.item_of('никогда-не-было'), {})

    def test_drafts_and_saved_works_are_separate_lists(self):
        source = self._texture()
        work_store.save(self.key, {'textures': {'red': {'mat': source}}})
        self.assertEqual([w['key'] for w in work_store.list_drafts()], [self.key])
        self.assertEqual(work_store.list_saved(), [])

        work_store.keep(self.key)
        self.assertEqual(work_store.list_drafts(), [])
        self.assertEqual([w['key'] for w in work_store.list_saved()], [self.key])

    def test_shot_is_the_cover_of_a_kept_work_only(self):
        from io import BytesIO
        from PIL import Image
        buf = BytesIO()
        Image.new('RGBA', (512, 512), (0, 255, 0, 200)).save(buf, 'PNG')

        work_store.save(self.key, {'force_team': True})
        # Черновика в списке нет - и обложка ему ни к чему
        self.assertIsNone(work_store.save_shot(self.key, buf.getvalue()))

        work_store.keep(self.key)
        shot = work_store.save_shot(self.key, buf.getvalue())
        self.assertEqual(work_store.list_saved()[0]['shot'], str(shot))
        with Image.open(shot) as img:
            self.assertEqual(img.size, (256, 256))
        self.assertIsNone(work_store.save_shot(self.key, b'not png'))

    def test_size_counts_the_files_of_the_work(self):
        work_store.save(self.key, {'textures': {'red': {'mat': self._texture()}}})
        self.assertGreater(work_store.size_of(self.key), 0)
        self.assertEqual(work_store.size_of('никогда-не-было'), 0)

    def test_vanished_files_are_dropped_not_fatal(self):
        source = self._texture()
        work_store.save(self.key, {'textures': {'red': {'mat': source}}})
        for file in (Path(self._tmp.name) / 'work' / self.key / 'files').iterdir():
            file.unlink()
        self.assertEqual(work_store.load(self.key)['textures']['red'], {})

    def test_another_format_version_is_ignored(self):
        """Правила «моё/производное» могли разойтись: молча применённый чужой
        формат хуже отсутствия работы"""
        work_store.save(self.key, {'force_team': True})
        path = Path(self._tmp.name) / 'work' / self.key / 'edits.json'
        payload = json.loads(path.read_text(encoding='utf-8'))
        payload['format'] = work_store.FORMAT + 1
        path.write_text(json.dumps(payload), encoding='utf-8')
        self.assertIsNone(work_store.load(self.key))

    def test_forget_takes_the_files_too(self):
        work_store.save(self.key, {'textures': {'red': {'mat': self._texture()}}})
        self.assertTrue(work_store.forget(self.key))
        self.assertFalse(work_store.has(self.key))
        self.assertIsNone(work_store.load(self.key))

    def test_nothing_saved_means_nothing_loaded(self):
        self.assertIsNone(work_store.load('никогда-не-было'))
        self.assertFalse(work_store.has('никогда-не-было'))


class KeeperRulesTests(unittest.TestCase):
    """Правила «когда сохранять» - общие у окна и страницы"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._dir = patch.object(work_store, 'WORK_DIR', Path(self._tmp.name) / 'work')
        self._dir.start()
        self._on = patch.object(work_keeper, 'is_enabled', lambda: True)
        self._on.start()

    def tearDown(self):
        self._on.stop()
        self._dir.stop()
        self._tmp.cleanup()

    def test_unidentified_item_has_no_key(self):
        self.assertEqual(work_keeper.key_for('', ''), '')
        self.assertEqual(work_keeper.key_for('scout_c_scattergun', ''), '')
        # chr(0) - sentinel панели «модель ещё не грузили»
        self.assertEqual(work_keeper.key_for('scout_c_scattergun', chr(0)), '')
        self.assertTrue(work_keeper.key_for('scout_c_scattergun', 'c_scattergun'))

    def test_mod_and_weapon_do_not_share_a_key(self):
        """Мод показан поверх оружия, но работа над ним - своя"""
        weapon = work_keeper.key_for('scout_c_scattergun', 'c_scattergun')
        mod = work_keeper.key_for('custom', 'c_scattergun', 'mods/skin.vpk')
        self.assertNotEqual(weapon, mod)
        self.assertIn('skin.vpk', mod.replace('_vpk', '.vpk'))

    def test_mod_without_a_file_has_no_key(self):
        self.assertEqual(work_keeper.key_for('custom', 'c_scattergun'), '')

    def test_save_and_restore_go_through_the_session(self):
        source = PreviewSession()
        source.textures.set_texture('mat', __file__)
        key = work_keeper.key_for('scout_c_scattergun', 'c_scattergun')
        self.assertTrue(work_keeper.save(source, key))

        target = PreviewSession()
        self.assertTrue(work_keeper.restore(target, key))
        self.assertTrue(target.textures.textures[Team.RED]['mat'])

    def test_switched_off_neither_saves_nor_restores(self):
        """«Я выключил, а оно всё равно подставляет вчерашнее» - не то"""
        session = PreviewSession()
        session.textures.set_texture('mat', __file__)
        key = work_keeper.key_for('scout_c_scattergun', 'c_scattergun')
        work_keeper.save(session, key)

        with patch.object(work_keeper, 'is_enabled', lambda: False):
            self.assertFalse(work_keeper.save(session, key))
            self.assertFalse(work_keeper.restore(PreviewSession(), key))


class ConcurrentSaveTests(unittest.TestCase):
    """Автосохранения приходят из разных потоков сервера"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        patcher = patch.object(work_store, 'WORK_DIR', self.root / 'work')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_parallel_saves_neither_fail_nor_lose_files(self):
        problems = []

        def run(worker: int) -> None:
            try:
                for turn in range(15):
                    image = self.root / f'{worker}_{turn}.png'
                    image.write_bytes(b'x' * (worker * 700 + turn))
                    edits = {'textures': {'red': {'mat': str(image)}},
                             'custom_qc_text': 'q' * ((worker * 7 + turn) % 9 * 3000)}
                    if work_store.save('item', edits) is None:
                        problems.append('not saved')
                    if not work_store.load('item')['textures']['red']:
                        problems.append('file lost')
            except Exception as exc:
                problems.append(repr(exc))

        threads = [threading.Thread(target=run, args=(i,)) for i in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(problems, [])
        self.assertEqual([p.name for p in (self.root / 'work' / 'item').glob('*.tmp')], [])

    def test_busy_file_is_retried(self):
        real, calls = os.replace, []

        def busy(src, dst):
            calls.append(dst)
            if len(calls) < 3:
                raise PermissionError(5, 'busy')
            real(src, dst)

        with patch('src.shared.file_utils.os.replace', busy):
            self.assertIsNotNone(work_store.save('item', {'custom_qc_text': 'a'}))
        self.assertEqual(work_store.load('item')['custom_qc_text'], 'a')


if __name__ == '__main__':
    unittest.main()
