"""Редактор VMT на синей команде правит синий материал, как карточка - синюю
картинку. Пока своей правки у синего нет, он «как красная»: правка красного
поверх игрового синего - тот же текст, что запишет сборка (team_look)"""

import tempfile
import unittest
from pathlib import Path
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

    def test_made_team_has_its_own_blue_edit(self):
        """Под «Сделать командным» правка на синей команде меняла красный"""
        self.t.blu_name_map, self.t.force_team = {}, True
        self.t.active_team = Team.BLU
        self.assertEqual(self.ed._team_key('c_gun'), 'c_gun_blue')
        vmt = self.ed._host.preview.vmt
        vmt.texts, vmt.origs = {'c_gun': 'red', 'c_gun_blue': 'blue'}, {'c_gun_blue': 'red'}
        self.ed.drop_made_blue()
        self.assertEqual((vmt.texts, vmt.origs), ({'c_gun': 'red'}, {}))

    def test_mod_blue_and_gold_have_their_own_vmt(self):
        """У мода из VPK правка на синей команде уходила в красный материал, а
        золото, которого в моде нет, отвечало отказом"""
        from src.data.item_kinds import MOD
        ed, p = self.ed, self.ed._host.preview
        ed._host._mode, ed._host._card_key, ed._host._vpk_mod_path = MOD, lambda m: m, 'D:/a.vpk'
        p.mod_vmts = {'c_gun': 'm/c_gun.vmt', 'c_gun_blue': 'm/c_gun_blue.vmt', 'c_gun_gold': 'm/c_gun_gold.vmt'}
        p.custom_vpk_variant = {'vmt': 'm/c_gun_gold.vmt', 'own_vmt': False, 'game_vmt': 'gold\r\n'}
        self.t.active_team = Team.BLU
        rel, key = ed.vmt_target('c_gun')
        self.assertEqual((rel, ed._vmt_label(key, 'c_gun')), ('m/c_gun_blue.vmt', 'c_gun_blue'))
        self.assertEqual(ed._red_of(key), ed._stored('c_gun'))
        self.assertEqual(ed.vmt_target('c_gun', team=False)[0], 'm/c_gun.vmt')
        self.assertEqual(ed.vmt_target('c_gun_gold')[0], 'm/c_gun_gold.vmt')
        self.assertEqual(MaterialsEditor._vmt_original(ed, MOD, '', '', ed._stored('c_gun_gold'), 'ru'),
                         'gold\n')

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

    def test_second_card_named_like_the_model_keeps_its_edit(self):
        """У праздничного оружия первая карточка - лампочки, а вторая зовётся
        как модель, и её правка уходила лампочкам"""
        ed, vmt = self.ed, self.ed._host.preview.vmt
        self.t.material_names = ['lights', 'c_gun']
        vmt.texts = {'c_gun': 'mine'}
        with patch('src.services.vmt_source_service.main_material', return_value='lights'):
            ed.name_vmt_edits('c_gun')
        self.assertEqual(vmt.texts, {'c_gun': 'mine'})

    def test_watch_screen_picture_has_no_vmt(self):
        ed = self.ed
        ed._host._mode, ed._host._card_key = 'spy_c_pocket_watch', lambda m: m
        self.t.material_names = ['c_pocket_watch', 'pocket_watch_fg']
        self.assertIn('error', ed.vmt_target('pocket_watch_fg'))
        ed._host.preview.weapon_key = 'c_pocket_watch'
        self.assertIn('error', ed.texture_maps('pocket_watch_fg'))
        self.assertEqual(ed.vmt_target('c_pocket_watch'), ('c_pocket_watch', 'c_pocket_watch'))

    def test_sleeves_of_the_hands_carry_the_edit(self):
        """Про рукав в модели рук сборка не спрашивает, и правка терялась. В
        моде он бывает под своим именем"""
        from src.services.texture_build import game_source

        games = {'medic_red': RED_GAME, 'medic_blue': BLU_GAME}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name, text in {**{f'game_{n}': t for n, t in games.items()}, 'edit': RED_EDIT,
                               'medic_red': RED_GAME, 'vm_medic_blue': BLU_GAME}.items():
                (root / f'{name}.vmt').write_text(text, encoding='utf-8')
            slots = SimpleNamespace(vmt=lambda n: root / f'{n}.vmt', patched_cdmaterials_path='console/x')
            with patch.object(game_source, 'edited_vmt',
                              side_effect=lambda n: str(root / 'edit.vmt') if n == 'medic_red' else None), \
                    patch.object(game_source, 'find_original_vmt',
                                 side_effect=lambda n, *_a: str(root / f'game_{n}.vmt')):
                game_source.put_silent_edit('medic_red', 'medic_red', None, slots, own_texture=False)
                game_source.put_silent_edit('medic_blue', 'vm_medic_blue', None, slots, own_texture=True)
            red, blue = (vmt_parse.parse((root / f'{n}.vmt').read_text(encoding='utf-8'))
                         for n in ('medic_red', 'vm_medic_blue'))
        self.assertEqual((red.get('$phongboost'), red.get('$basetexture')), ('2', 'models/x/c_gun'))
        self.assertEqual((blue.get('$phongboost'), blue.get('$basetexture').replace('\\', '/')),
                         ('2', 'console/x/vm_medic_blue'))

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
