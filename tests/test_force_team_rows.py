"""«Сделать командным»: синяя строка каждой пары скинов, остальное как в игре

Раскладки - настоящие таблицы скинов моделей TF2 (прочитаны из MDL игры)
"""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.services import qc_skin_parser as q
from src.services.material_plan import apply_force_team

SNIPER = ([['c_sniperrifle', 'c_sniperrifle_gold']] * 8
          + [['c_sniperrifle_gold', 'c_sniperrifle_gold']] * 2)


class ForceTeamRowsTests(unittest.TestCase):

    def test_australium_rows_survive(self):
        """Снайперка: BLU-строки 1/3/5/7 синие, у золота 8/9 синяя 9-я:
        синий австралий в игре - свой скин"""
        rows = q.force_team_rows(SNIPER, ['c_sniperrifle'])
        self.assertEqual(len(rows), 10)
        for i in (0, 2, 4, 6):
            self.assertEqual(rows[i], ['c_sniperrifle', 'c_sniperrifle_gold'])
        for i in (1, 3, 5, 7):
            self.assertEqual(rows[i], ['c_sniperrifle_blue', 'c_sniperrifle_gold'])
        self.assertEqual(rows[8], SNIPER[8])
        self.assertEqual(rows[9], ['c_sniperrifle_gold_blue'] * 2)

    def test_result_is_native_team(self):
        """После синтеза раскладка читается командной, как у медигана"""
        lay = q.classify_rows(q.force_team_rows(SNIPER, ['c_sniperrifle']))
        self.assertTrue(q.selector_spec(lay).team)
        self.assertIn('australium', lay.variants)
        self.assertEqual(lay.second_row[0], 'c_sniperrifle_blue')

    def test_four_row_grenade_launcher(self):
        rows = q.force_team_rows(
            [['c_grenadelauncher', 'c_grenadelauncher_gold']] * 2
            + [['c_grenadelauncher_gold', 'c_grenadelauncher_gold']] * 2,
            ['c_grenadelauncher'])
        self.assertEqual(rows[1][0], 'c_grenadelauncher_blue')
        self.assertEqual(rows[2:], [['c_grenadelauncher_gold'] * 2,
                                    ['c_grenadelauncher_gold_blue'] * 2])

    def test_single_row_gets_blue_pair(self):
        self.assertEqual(q.force_team_rows([['c_shotgun']], ['c_shotgun']),
                         [['c_shotgun'], ['c_shotgun_blue']])

    def test_no_group_uses_mesh_materials(self):
        self.assertEqual(q.force_team_rows([], ['c_pistol']),
                         [['c_pistol'], ['c_pistol_blue']])

    def test_mesh_material_outside_group_becomes_column(self):
        rows = q.force_team_rows([['c_gun'], ['c_gun']], ['c_gun', 'c_gun_scope'])
        self.assertEqual(rows, [['c_gun', 'c_gun_scope'],
                                ['c_gun_blue', 'c_gun_scope_blue']])

    def test_gold_and_blue_names_never_team(self):
        rows = q.force_team_rows(SNIPER, ['c_sniperrifle', 'c_sniperrifle_gold',
                                          'c_sniperrifle_blue'])
        self.assertEqual(rows[1], ['c_sniperrifle_blue', 'c_sniperrifle_gold'])

    def test_native_festive_model_can_be_team(self):
        """Праздничное имя - родной материал модели, а не вариант"""
        self.assertEqual(
            q.force_team_rows([['c_holymackerel_xmas']], ['c_holymackerel_xmas']),
            [['c_holymackerel_xmas'], ['c_holymackerel_xmas_blue']])

    def test_only_australium_counts_as_variant(self):
        self.assertTrue(q.is_australium('c_sniperrifle_gold'))
        self.assertTrue(q.is_australium('c_ambassador_blue_gold'))
        self.assertFalse(q.is_australium('c_wrangler_xmas_blue'))
        self.assertFalse(q.is_australium('c_sniperrifle'))

    def test_gold_without_base_is_own_material(self):
        """Медаль etf2l_2018_gold: базы в модели нет, золото - часть имени"""
        medal = [['etf2l_2018_gold'], ['etf2l_2018_gold_blue']]
        self.assertFalse(q.is_australium('etf2l_2018_gold_blue', medal))
        gun = [['c_gun', 'c_gun_gold'], ['c_gun_blue', 'c_gun_gold_blue']]
        self.assertTrue(q.is_australium('c_gun_gold', gun))
        self.assertTrue(q.is_australium('c_gun_gold_blue', gun))
        self.assertTrue(q.is_australium('c_gun_blue_gold', gun))

    def test_style_second_row_refused(self):
        """Кровь тесака - стиль: команду не дописать, не стерев его"""
        cleaver = [['c_sd_cleaver', 'c_sd_cleaver_bloody'],
                   ['c_sd_cleaver_bloody', 'c_sd_cleaver_bloody']]
        self.assertFalse(q.team_pairs_free(cleaver))
        self.assertIsNone(q.force_team_rows(cleaver, ['c_sd_cleaver']))


class ApplyForceTeamQcTests(unittest.TestCase):
    """Сборка правит QC снайперки, не выкидывая золото"""

    def test_qc_keeps_australium(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            rows = '\n'.join('\t{ ' + ' '.join(f'"{m}"' for m in r) + ' }' for r in SNIPER)
            qc = d / 'c_sniperrifle.qc'
            qc.write_text('$modelname "weapons/c_models/c_sniperrifle.mdl"\n'
                          '$texturegroup "skinfamilies"\n{\n' + rows + '\n}\n',
                          encoding='utf-8')
            (d / 'c_sniperrifle.smd').write_text('// smd', encoding='utf-8')
            ctx = SimpleNamespace(decompile_dir=d)
            with patch('src.services.smd_service.find_reference_smd',
                       return_value=str(d / 'c_sniperrifle.smd')), \
                 patch('src.services.smd_service.SMDService.ordered_unique_materials',
                       return_value=['c_sniperrifle']):
                apply_force_team(True, 'sniper_c_sniperrifle', str(qc),
                                             'c_sniperrifle', ctx)
            out = q.parse_texturegroup_rows(str(qc))
        self.assertEqual(len(out), 10)
        self.assertEqual(out[1], ['c_sniperrifle_blue', 'c_sniperrifle_gold'])
        self.assertEqual(out[8], ['c_sniperrifle_gold', 'c_sniperrifle_gold'])
        self.assertEqual(out[9], ['c_sniperrifle_gold_blue', 'c_sniperrifle_gold_blue'])

    def test_arrow_of_the_bow_is_blue_too(self):
        """Стрела - отдельный меш, и её синяя картинка молча терялась"""
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            corner = '0 0 0 0 0 0 1 0 0\n' * 3
            for name in ('c_bow', 'c_arrow'):
                (d / f'{name}.smd').write_text(f'version 1\ntriangles\n{name}\n{corner}end\n', encoding='utf-8')
            qc = d / 'c_bow.qc'
            qc.write_text('$modelname "weapons/c_models/c_bow/c_bow.mdl"\n$body "bow" "c_bow.smd"\n'
                          '$bodygroup "arrow"\n{\n\tstudio "c_arrow.smd"\n\tblank\n}\n'
                          '$texturegroup "skinfamilies"\n{\n\t{ "c_bow" "c_arrow" }\n}\n', encoding='utf-8')
            ctx = SimpleNamespace(decompile_dir=d)
            with patch('src.services.material_plan.VpkModelPipeline._find_decompiled_reference_smd',
                       return_value=str(d / 'c_bow.smd')), \
                    patch('src.services.smd_service.find_reference_smd', return_value=str(d / 'c_bow.smd')):
                apply_force_team(True, 'sniper_c_bow', str(qc), 'c_bow', ctx)
            out = q.parse_texturegroup_rows(str(qc))
        self.assertEqual(out, [['c_bow', 'c_arrow'], ['c_bow_blue', 'c_arrow_blue']])


if __name__ == '__main__':
    unittest.main()
