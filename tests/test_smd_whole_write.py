"""SMD импорта переписывается целиком: читатель в другом потоке (сцена «На
модели», вид от первого лица) видит прежний файл или новый, но не пустой"""

import os
import tempfile
import threading
import unittest

from src.services.mesh_import_service import _write_whole


class WholeWriteTests(unittest.TestCase):
    def test_reader_never_sees_a_truncated_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'cap.smd')
            _write_whole(path, 'old\n' * 1000)
            reader = open(path, encoding='utf-8')      # сцена читает файл
            seen = reader.read()
            threading.Timer(0.2, reader.close).start()
            _write_whole(path, 'new\n' * 1000)        # подгонка в это время
            with open(path, encoding='utf-8') as f:
                self.assertEqual(f.read(), 'new\n' * 1000)
            self.assertEqual(seen, 'old\n' * 1000)
            self.assertEqual([n for n in os.listdir(d) if n.endswith('.tmp')], [])


if __name__ == '__main__':
    unittest.main()
