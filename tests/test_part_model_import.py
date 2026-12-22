"""Общий импорт своей модели части: посадка, подгонка, запись рядом и копия в работу"""

import os
import tempfile
import unittest
from pathlib import Path

from src.services import mesh_import_service as mi
from src.services import part_model_import as pmi

TARGET = ('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
          'triangles\nmat\n0 0 0 0 0 0 1 0 0\n0 10 0 0 0 0 1 1 0\n'
          '0 0 4 0 0 0 1 0 1\nend\n')


class PartModelImportTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._dir.name)
        self.target = self.tmp / 'game.smd'
        self.target.write_text(TARGET, encoding='utf-8')

    def tearDown(self):
        self._dir.cleanup()

    def _obj(self):
        obj = self.tmp / 'm.obj'
        obj.write_text('v 0 0 0\nv 1 0 0\nv 0 2 0\nvt 0 0\nvt 1 0\nvt 0 1\nf 1/1 2/2 3/3\n',
                       encoding='utf-8')
        return str(obj)

    def test_obj_lands_in_the_game_part_and_refits_from_the_base(self):
        out = self.tmp / 'a'
        out.mkdir()
        done = pmi.import_part(self._obj(), str(out), target=str(self.target))
        landed = mi.smd_points(done.smd)
        size = landed.max(0) - landed.min(0)
        self.assertAlmostEqual(float(size.max()), 10.0, places=3)   # по длине игровой
        self.assertEqual(pmi.info(done.smd)['fit'], pmi.IDENTITY)

        out2 = self.tmp / 'b'
        out2.mkdir()
        bigger, fit = pmi.refit(done.smd, {'scale': 2}, str(out2))
        self.assertEqual(fit['scale'], 2)
        out3 = self.tmp / 'c'
        out3.mkdir()
        back, _ = pmi.refit(bigger, {'scale': 1}, str(out3))
        # Подгонка считается от основы, а не копится
        self.assertTrue((abs(mi.smd_points(back) - landed) < 1e-4).all())

    def test_work_copy_keeps_the_base_and_the_fit(self):
        out = self.tmp / 'a'
        out.mkdir()
        done = pmi.import_part(self._obj(), str(out), target=str(self.target))
        out2 = self.tmp / 'b'
        out2.mkdir()
        fitted, _ = pmi.refit(done.smd, {'scale': 3}, str(out2))
        from src.services import work_store
        files = self.tmp / 'files'
        own = work_store._own_part_model(fitted, lambda p: work_store._own_file(p, files))
        known = pmi.info(own)
        self.assertEqual(known['fit']['scale'], 3)
        self.assertTrue(os.path.dirname(known['base']) == str(files.resolve()))

    def test_smd_from_blender_is_taken_as_is(self):
        out = self.tmp / 'a'
        out.mkdir()
        done = pmi.import_part(str(self.target), str(out))
        self.assertEqual(Path(done.smd).read_text(encoding='utf-8'), TARGET)


if __name__ == '__main__':
    unittest.main()
