"""Сборка: своя модель основного состояния из part_models без своей модели оружия"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.services.vpk_model_pipeline import VpkModelPipeline


class OwnMainStateTests(unittest.TestCase):
    def test_main_state_is_replaced_from_part_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = os.path.join(tmp, 'whole.smd')
            Path(main).write_text('game', encoding='utf-8')
            mine = os.path.join(tmp, 'mine.smd')
            Path(mine).write_text('mine', encoding='utf-8')
            ctx = MagicMock(decompile_dir=Path(tmp))
            with patch.object(VpkModelPipeline, '_find_decompiled_reference_smd',
                              return_value=main), \
                    patch('src.services.vpk_model_pipeline.SMDService.replace_model_sections') as rep, \
                    patch('src.services.vpk_model_pipeline.ModelBuildService.extract_extra_body_smds',
                          return_value=[]):
                VpkModelPipeline._apply_model_replacement(
                    ctx, 'x.qc', 'c_chocolate', None, None, 'ru', lambda *a: None,
                    part_models={'Whole': mine})
            rep.assert_called_once_with(mine, main, main)

    def test_own_weapon_model_wins_over_main_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            weapon = os.path.join(tmp, 'weapon.smd')
            Path(weapon).write_text('w', encoding='utf-8')
            ctx = MagicMock(decompile_dir=Path(tmp))
            with patch.object(VpkModelPipeline, '_replace_own_main_state') as main_state, \
                    patch.object(VpkModelPipeline, '_find_decompiled_reference_smd',
                                 return_value=None), \
                    patch('src.services.vpk_model_pipeline.ModelBuildService.extract_extra_body_smds',
                          return_value=[]):
                VpkModelPipeline._apply_model_replacement(
                    ctx, 'x.qc', 'c_chocolate', weapon, None, 'ru', lambda *a: None,
                    part_models={'whole': weapon})
            main_state.assert_not_called()


TRI = ('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
       'triangles\nc_chocolate\n0 0 0 0 0 0 1 0 0\n0 1 0 0 0 0 1 1 0\n'
       '0 0 1 0 0 0 1 0 1\nend\n')


class StateMaterialsBuildTests(unittest.TestCase):
    def _assert_each_state_has_its_own(self, specs):
        from src.services import part_materials as pm
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('whole.smd', 'bite.smd'):
                Path(tmp, name).write_text(TRI, encoding='utf-8')
            qc = os.path.join(tmp, 'c_chocolate.qc')
            Path(qc).write_text('$body "b" "whole.smd"\n', encoding='utf-8')
            pm.apply_to_model(qc, specs)
            self.assertIn('c_chocolate_part1', Path(tmp, 'whole.smd').read_text())
            self.assertIn('c_chocolate_part2', Path(tmp, 'bite.smd').read_text())

    def test_two_states_of_one_material_both_get_their_own(self):
        """Свои материалы целой и надкушенной плитки - у одного c_chocolate,
        но по разным SMD: сборка не должна отдать обоим один список файлов"""
        specs = [{'name': 'c_chocolate_part1', 'base': 'c_chocolate', 'tris': [0],
                  'total': 1, 'sources': ['whole.smd'], 'state': 'whole'},
                 {'name': 'c_chocolate_part2', 'base': 'c_chocolate', 'tris': [0],
                  'total': 1, 'sources': ['bite.smd'], 'state': 'bite'}]
        self._assert_each_state_has_its_own(specs)

    def test_build_tells_the_states_apart(self):
        """У одинаковых по числу треугольников моделей состояние - единственное
        отличие: без него второй материал ложился на первую модель"""
        from src.app.build_editor import BuildEditor
        from src.app.session import AppSession
        from src.domain.preview.session import PreviewSession
        s = AppSession.__new__(AppSession)
        s.preview = PreviewSession()
        s.preview.part_materials = {'c_chocolate': [
            {'name': 'c_chocolate_part1', 'card': 'c_chocolate', 'tris': [0], 'total': 1,
             'sources': ['whole.smd'], 'state': 'whole'},
            {'name': 'c_chocolate_part2', 'card': 'c_chocolate', 'tris': [0], 'total': 1,
             'sources': ['bite.smd'], 'state': 'bite'}]}
        self._assert_each_state_has_its_own(BuildEditor(s)._part_material_specs())

    def test_parts_do_not_touch_other_state_materials(self):
        from src.app.parts_editor import _other_state
        entry = {'state': 'bite', 'sources': ['bite.smd']}
        self.assertTrue(_other_state(entry, ['whole.smd']))
        self.assertFalse(_other_state(entry, ['bite.smd']))
        self.assertFalse(_other_state({'sources': ['bite.smd']}, ['whole.smd']))


if __name__ == '__main__':
    unittest.main()
