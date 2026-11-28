"""Кадр подгонки своей шапки ставит модель так же, как обычный кадр: поворот
переноса на игрока (cosmetic_pose) уходит вьюверу подсказкой {basis}"""

import math
import unittest
from unittest.mock import patch

from src.services import item_pose_hint


def _obj(v):
    """Source -> оси OBJ вьювера, как в smd_to_obj"""
    return [v[0], v[2], -v[1]]


class WornCustomPoseTests(unittest.TestCase):
    def _pose(self, transform):
        with patch('src.services.decompile_cache.find_cached_qc_for_weapon', return_value='h.qc'), \
                patch('src.services.smd_service.find_reference_smd', return_value='h.smd'), \
                patch('src.services.cosmetic_pose.anchor_transform', return_value=transform):
            return item_pose_hint.worn_custom('models/player/items/all_class/cap.mdl',
                                              'hat', True)

    def test_viewer_turn_matches_the_turn_onto_the_player(self):
        a = math.radians(96)
        # Поворот вокруг X движка, как у шапок, собранных с верхом по -Z
        t = (1.0, 0.0, 0.0, 5.0,
             0.0, math.cos(a), -math.sin(a), 0.0,
             0.0, math.sin(a), math.cos(a), 70.0)
        basis = self._pose(t)['basis']
        rows = [basis['right'], basis['up'], basis['back']]
        for v in ([1.0, 2.0, 3.0], [0.0, -4.0, 1.5]):
            on_player = [sum(t[r * 4 + c] * v[c] for c in range(3)) for r in range(3)]
            want = _obj(on_player)
            got = [sum(row[i] * _obj(v)[i] for i in range(3)) for row in rows]
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, places=6)

    def test_no_pose_without_own_model_or_anchor(self):
        with patch('src.services.decompile_cache.find_cached_qc_for_weapon', return_value='h.qc'):
            self.assertIsNone(item_pose_hint.worn_custom('cap.mdl', 'hat', False))
        self.assertIsNone(self._pose(None))


if __name__ == '__main__':
    unittest.main()
