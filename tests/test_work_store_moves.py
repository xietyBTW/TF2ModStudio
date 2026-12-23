"""Работа переживает переезд папки данных, битый файл и длинные имена"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.domain.preview.session import PreviewSession
from src.services import work_keeper, work_store

KEY = 'scout_c_bat__c_bat'


class WorkOnDisk(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Path(tmp.name).resolve()
        self.use(self.box / 'old' / 'work')
        on = patch.object(work_keeper, 'is_enabled', return_value=True)
        on.start()
        self.addCleanup(on.stop)

    def use(self, folder):
        there = patch.object(work_store, 'WORK_DIR', folder)
        there.start()
        self.addCleanup(there.stop)

    def picture(self, name, data=b'png'):
        path = self.box / 'mine' / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def painted(self, path):
        session = PreviewSession()
        session.textures.textures['red']['c_bat'] = path
        return session

    def files(self, folder=None):
        return sorted(p.name for p in ((folder or work_store.WORK_DIR) / KEY / 'files').iterdir())

    def test_moved_data_folder_keeps_the_pictures(self):
        work_keeper.save(self.painted(self.picture('bat.png')), KEY)
        (self.box / 'old').rename(self.box / 'new')
        self.use(self.box / 'new' / 'work')
        there = work_store.load(KEY)['textures']['red']['c_bat']
        self.assertTrue(os.path.isfile(there))
        self.assertTrue(work_store.holds_edits(KEY))
        # Следующая запись той же работы копию не стирает
        work_keeper.save(self.painted(there), KEY)
        self.assertEqual(self.files(), ['bat.png'])

    def test_unreadable_work_is_kept_and_returns_after_undo(self):
        for spoiled in (b'\0' * 64, b'null', b'{"format": 99, "edits": {}}'):
            with self.subTest(spoiled=spoiled[:6]):
                work_store.forget(KEY)
                work_keeper.save(self.painted(self.picture('bat.png')), KEY)
                (work_store.WORK_DIR / KEY / 'edits.json').write_bytes(spoiled)
                self.assertEqual(len(work_store.list_drafts()), 1)
                mine = work_keeper.save(self.painted(self.picture('new.png', b'new')), KEY, mine=False)
                self.assertTrue(mine)
                self.assertEqual(self.files(), ['bat.png', 'new.png'])
                work_keeper.save(PreviewSession(), KEY)
                self.assertEqual((work_store.WORK_DIR / KEY / 'edits.json').read_bytes(), spoiled)

    def test_source_moved_away_does_not_cost_the_copy(self):
        source = self.picture('bat.png')
        session = self.painted(source)
        work_keeper.save(session, KEY)
        os.remove(source)
        work_keeper.save(session, KEY)
        self.assertEqual(self.files(), ['bat.png'])
        self.assertIn('c_bat', work_store.load(KEY)['textures']['red'])

    def test_long_names_are_cut_and_do_not_mix(self):
        a, b = self.picture('x' * 90 + '1.png', b'a'), self.picture('x' * 90 + '2.png', b'b')
        session = self.painted(a)
        session.textures.textures['red']['c_ball'] = b
        work_keeper.save(session, KEY)
        red = work_store.load(KEY)['textures']['red']
        self.assertEqual([Path(red[c]).read_bytes() for c in ('c_bat', 'c_ball')], [b'a', b'b'])
        self.assertTrue(all(len(name) < 70 for name in self.files()))

    def test_picture_under_an_imported_model_is_saved(self):
        session = self.painted(self.picture('from_model.png', b'm'))
        session.custom_displaced = {'c_bat': {'red': self.picture('mine.png', b'p'), 'blu': '',
                                              'like': '1', 'placed': str(self.box / 'mine' / 'from_model.png')}}
        work_keeper.save(session, KEY)
        kept = work_store.load(KEY)['custom_displaced']['c_bat']
        self.assertEqual(Path(kept['red']).read_bytes(), b'p')
        self.assertEqual(Path(kept['red']).parent.name, 'files')

    def test_failed_write_is_reported(self):
        with patch.object(work_store, 'write_json_atomic', return_value=False):
            self.assertIsNone(work_keeper.save(self.painted(self.picture('bat.png')), KEY))


if __name__ == '__main__':
    unittest.main()
