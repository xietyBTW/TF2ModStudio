"""Редактор VMT на синей команде правит синий материал, как карточка - синюю
картинку. Пока своей правки у синего нет, он «как красная»: правка красного
поверх игрового синего - тот же текст, что запишет сборка (team_look)"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.app.materials_editor import MaterialsEditor
from src.domain.preview.texture_state import PreviewTextureState
from src.domain.preview.vmt_edits import VmtEdits
from src.services import vmt_parse
from src.shared.constants import Team

RED_GAME = '"VertexLitGeneric"\n{\n\t"$basetexture" "models/x/c_gun"\n\t"$phongboost" "6"\n}\n'
BLU_GAME = '"VertexLitGeneric"\n{\n\t"$basetexture" "models/x/c_gun_blue"\n\t"$phongboost" "6"\n}\n'
RED_EDIT = RED_GAME.replace('"6"', '"2"')


class BlueVmtTests(unittest.TestCase):
    def setUp(self):
        t = PreviewTextureState()
        t.material_names = ['c_gun']
        t.blu_name_map = {'c_gun': 'c_gun_blue'}
        ed = MaterialsEditor.__new__(MaterialsEditor)
        ed._host = SimpleNamespace(preview=SimpleNamespace(textures=t, weapon_key='c_gun', vmt=VmtEdits()))
        ed._vmt_original = lambda mode, key, root, name, lang: {
            'c_gun': RED_GAME, 'c_gun_blue': BLU_GAME}[name]
        self.ed, self.t = ed, t

    def test_red_team_edits_red(self):
        self.assertEqual(self.ed._team_key('c_gun'), 'c_gun')

    def test_blue_team_edits_blue(self):
        self.t.active_team = Team.BLU
        self.assertEqual(self.ed._team_key('c_gun'), 'c_gun_blue')
        self.assertEqual(self.ed._red_of('c_gun_blue'), 'c_gun')
        self.assertIsNone(self.ed._red_of('c_gun'))

    def test_single_card_is_keyed_by_its_material(self):
        """Сборка ищет правку по имени материала. Под именем модели (у семи
        шапок из десяти карточка одна) она в мод не попадала"""
        hat = 'models/x/hat_scout.mdl'
        ed, vmt = self.ed, self.ed._host.preview.vmt
        ed._host._mode, ed._host._card_key = 'hat', lambda m: m
        vmt.texts, vmt.origs = {hat: 'mine'}, {hat: 'game'}
        with patch('src.services.vmt_source_service.resolve_target', return_value=(hat, hat)), \
                patch('src.services.vmt_source_service.main_material',
                      side_effect=lambda key: 'hat' if key == hat else ''), \
                patch('src.app.materials_editor.style_build.shown_material', return_value=''):
            self.assertEqual(ed.vmt_target(''), (hat, 'hat'))
        # Правка из старой работы переезжает
        self.assertEqual((vmt.texts, vmt.origs), ({'hat': 'mine'}, {'hat': 'game'}))

    def test_war_paint_and_part_copies_stay_on_red(self):
        # War Paint и копия правки к материалу части - про красный материал
        self.t.active_team = Team.BLU
        self.ed._host._mode = 'heavy_chocolate'
        self.ed._host._card_key = lambda m: m
        with patch('src.services.vmt_source_service.resolve_target',
                   return_value=('c_gun', 'c_gun')):
            self.assertEqual(self.ed.vmt_target('c_gun'), ('c_gun', 'c_gun_blue'))
            self.assertEqual(self.ed.vmt_target('c_gun', team=False), ('c_gun', 'c_gun'))

    def test_single_material_model_takes_blue_from_skin_table(self):
        # У одноматериальной модели (Далокош) карта имён пуста
        self.t.active_team = Team.BLU
        self.t.blu_name_map = {}
        self.t.skin_info = {'rows': [['c_gun'], ['c_gun_blue']]}
        self.assertEqual(self.ed._team_key('c_gun'), 'c_gun_blue')
        self.assertEqual(self.ed._red_of('c_gun_blue'), 'c_gun')

    def test_shared_material_is_one_on_both_teams(self):
        self.t.active_team = Team.BLU
        self.t.blu_name_map = {'c_gun': 'c_gun'}
        self.assertEqual(self.ed._team_key('c_gun'), 'c_gun')

    def test_blue_without_own_edit_is_like_red(self):
        texts = {'c_gun': RED_EDIT}
        with patch('src.services.edited_vmt_service.EditedVMTService.get_text',
                   side_effect=lambda k: texts.get(k)), \
                patch('src.services.edited_vmt_service.EditedVMTService.read_original_backup',
                      return_value=None):
            like = self.ed._like_red('c_gun_blue', 'm', 'c_gun', 'root', BLU_GAME, 'ru')
            texts.clear()
            nothing = self.ed._like_red('c_gun_blue', 'm', 'c_gun', 'root', BLU_GAME, 'ru')
        vmt = vmt_parse.parse(like)
        self.assertEqual(vmt.get('phongboost'), '2')
        self.assertEqual(vmt.get('basetexture'), 'models/x/c_gun_blue')
        self.assertIsNone(nothing)


if __name__ == '__main__':
    unittest.main()
