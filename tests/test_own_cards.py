"""Правки карточек своей модели уходят вместе с ней, а повторное открытие того же
предмета свою модель не теряет"""

import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from src.app import own_cards
from src.app.session import AppSession
from src.domain.preview.texture_state import SINGLE_TEX_KEY
from src.shared.constants import Team

PATHS = {'misc_vpk': 'm', 'textures_vpk': 't', 'root': 'r', 'tf_dir': 'd'}


def _smd(*materials: str) -> str:
    corner = '0 0 0 0 0 0 1 0 0\n'
    return 'version 1\ntriangles\n' + ''.join(f'{m}\n{corner * 3}' for m in materials) + 'end\n'


class OwnCardsTests(unittest.TestCase):
    def setUp(self):
        self.all = ExitStack()
        self.addCleanup(self.all.close)
        self.dir = Path(self.all.enter_context(tempfile.TemporaryDirectory()))
        self.s = s = AppSession()
        for target, name, value in (
                (AppSession, 'tf2_paths', staticmethod(lambda: PATHS)),
                (s.controller, 'load_game_model', lambda *a, **k: None),
                (s.skins, 'detect', lambda *a, **k: None),
                (s.viewmodel, 'stop', lambda: None),
                (s, '_autosave', lambda *a, **k: None),
                (s.works, 'autosave', lambda *a, **k: None)):
            self.all.enter_context(patch.object(target, name, value))
        self.picture = str(self.dir / 'p.png')
        Image.new('RGB', (4, 4)).save(self.picture)
        self.own = self.dir / 'own.smd'
        self.own.write_text(_smd('Material.001'), encoding='utf-8')

    def _open_with_own(self, *game: str):
        """Предмет со своей моделью; `game` - материалы мешей игровой"""
        for name in game:
            (self.dir / f'{name}.smd').write_text(_smd(name), encoding='utf-8')
        qc = self.dir / 'gun.qc'
        qc.write_text(''.join(f'$body "{n}" "{n}.smd"\n' for n in game), encoding='utf-8')
        self.all.enter_context(patch('src.app.shape_card.game_smd',
                                     lambda host: (str(self.dir / f'{game[0]}.smd'), str(qc))))
        s, p = self.s, self.s.preview
        p.weapon_key = 'c_gun'
        s._mode = p.weapon_mode = 'scout_c_gun'
        p.custom_smd_path, p.custom_keep_materials = str(self.own), True
        p.custom_mesh_materials = p.textures.material_names = ['Material.001']
        p.textures.textures = {Team.RED: {'Material.001': self.picture, 'c_gun': self.picture,
                                          SINGLE_TEX_KEY: self.picture}, Team.BLU: {}}
        p.texture_maps = {'Material.001': {'phongexp': {'image': self.picture}}}
        p.vmt.texts = {'Material.001': 'mine', 'Material.001_blue': 'mine', 'c_gun': 'game'}
        p.textures.force_team = True
        return p

    def test_removed_model_takes_its_cards(self):
        p = self._open_with_own('c_gun', 'c_arrow')
        self.s.custom_model.drop_custom_model()
        self.assertNotIn('Material.001', p.textures.textures[Team.RED])
        self.assertIn('c_gun', p.textures.textures[Team.RED])
        self.assertEqual(p.texture_maps, {})
        self.assertEqual(p.vmt.texts, {'c_gun': 'game'})

    def test_single_card_of_the_game_is_kept(self):
        p = self._open_with_own('c_gun')
        p.textures.material_names = ['Material.001', 'c_gun']
        self.s.custom_model.drop_custom_model()
        self.assertEqual(list(p.textures.textures[Team.RED]), [SINGLE_TEX_KEY])
        self.assertEqual(p.vmt.texts, {'c_gun': 'game'})

    def test_next_own_model_keeps_the_same_names(self):
        p = self._open_with_own('c_gun')
        p.textures.material_names = ['Material.001', 'body']
        p.textures.textures[Team.RED]['body'] = self.picture
        own_cards.drop_stale(self.s, ['Material.001'])
        self.assertIn('Material.001', p.textures.textures[Team.RED])
        self.assertIn('Material.001', p.texture_maps)
        self.assertNotIn('body', p.textures.textures[Team.RED])

    def test_picture_of_the_replaced_mesh_stays_out_of_the_mod(self):
        """Стрела лука остаётся игровой, её картинка в мод идёт"""
        self._open_with_own('c_gun', 'c_arrow')
        self.assertEqual(own_cards.covered(self.s), {'c_gun'})

    def test_same_item_opened_again_keeps_the_own_model(self):
        p = self._open_with_own('c_gun')
        shown = []
        with patch('src.domain.preview.model_key.model_key_for', return_value='c_gun'), \
                patch.object(self.s.custom_model, 'restore', lambda lang: shown.append(p.custom_smd_path) or True):
            self.assertTrue(self.s.load_preview('scout_c_gun').get('started'))
        self.assertEqual(shown, [str(self.own)])
        self.assertTrue(p.custom_keep_materials)
        self.assertIn('Material.001', p.textures.textures[Team.RED])


if __name__ == '__main__':
    unittest.main()
