"""Обход граней в OBJ согласован с нормалями и у отражённых осей персонажей

Вьювер отсекает изнанку игровых материалов, как игра. Оси персонажей
отражаются (x, y, -z), и без обратного порядка вершин лицевые грани
смотрели бы внутрь - тело выворачивалось
"""

import os
import tempfile
import unittest

import numpy as np

from src.services.smd_to_obj_service import MeshPart, SmdToObjService

SMD = """version 1
nodes
0 "root" -1
end
skeleton
time 0
0 0 0 0 0 0 0
end
triangles
mat
0 0 0 0 0 0 1 0 0
0 1 0 0 0 0 1 1 0
0 0 1 0 0 0 1 0 1
end
"""


def _agrees(obj_path: str) -> bool:
    v, n = [], []
    with open(obj_path, encoding='utf-8') as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == 'v':
                v.append(np.array(list(map(float, p[1:4]))))
            elif p[0] == 'vn':
                n.append(np.array(list(map(float, p[1:4]))))
            elif p[0] == 'f':
                idx = [q.split('/') for q in p[1:4]]
                a, b, c = (v[int(q[0]) - 1] for q in idx)
                normal = sum(n[int(q[2]) - 1] for q in idx)
                return float(np.dot(np.cross(b - a, c - a), normal)) > 0
    raise AssertionError('в OBJ нет граней')


class ObjWindingTests(unittest.TestCase):
    def _convert(self, source_zup: bool) -> bool:
        with tempfile.TemporaryDirectory() as tmp:
            smd = os.path.join(tmp, 'm.smd')
            with open(smd, 'w', encoding='utf-8') as f:
                f.write(SMD)
            obj = os.path.join(tmp, 'model.obj')
            ok, _ = SmdToObjService.convert_parts([MeshPart(smd_path=smd)], obj,
                                                  source_zup=source_zup)
            self.assertTrue(ok)
            return _agrees(obj)

    def test_weapon_axes(self):
        self.assertTrue(self._convert(source_zup=True))

    def test_mirrored_character_axes(self):
        self.assertTrue(self._convert(source_zup=False))


if __name__ == '__main__':
    unittest.main()
