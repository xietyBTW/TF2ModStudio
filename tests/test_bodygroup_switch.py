"""
Переключатель состояния модели в превью (бодигруппы)

`$bodygroup` - переключатель, который игра дёргает сама: бутылка после крита
разбитая, у кабера отлетает набалдашник. В превью можно посмотреть каждый
вариант - только показ, в мод уходят все
"""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from src.app.session import AppSession, _variant_label
from src.services.preview_3d_worker import Preview3DWorker

BOTTLE_QC = ('$bodygroup "broken"\n{\n\tstudio "c_bottle.smd"\n'
             '\tstudio "c_bottle_broken.smd"\n}\n')
CABER_QC = ('$bodygroup "body"\n{\n\tstudio "c_caber_reference.smd"\n}\n'
            '$bodygroup "broken"\n{\n\tstudio "caber_top_bodygroup.smd"\n'
            '\tstudio "caber_exploded_bodygroup.smd"\n}\n')


class _Model:
    def __init__(self, qc_path):
        self.qc_path = qc_path


def _decompiled(tmp: str, name: str, qc: str, smds) -> str:
    folder = os.path.join(tmp, name)
    os.makedirs(folder)
    for smd in smds:
        with open(os.path.join(folder, smd), 'w', encoding='utf-8') as f:
            f.write('version 1\n')
    qc_path = os.path.join(folder, name + '.qc')
    with open(qc_path, 'w', encoding='utf-8') as f:
        f.write(qc)
    return qc_path


def _worker(bodygroups=None) -> Preview3DWorker:
    return Preview3DWorker(weapon_key='c_bottle', mode='demoman_c_bottle',
                           misc_vpk_path='m.vpk', textures_vpk_path='t.vpk',
                           bodygroups=bodygroups)


class WorkerChoiceTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.tmp = self._dir.name

    def tearDown(self):
        self._dir.cleanup()

    def _names(self, paths):
        return sorted(os.path.basename(p) for p in paths)

    def test_bottle_by_default_is_whole_and_broken_replaces_the_reference(self):
        qc = _decompiled(self.tmp, 'c_bottle', BOTTLE_QC,
                         ['c_bottle.smd', 'c_bottle_broken.smd'])
        ref = os.path.join(os.path.dirname(qc), 'c_bottle.smd')

        w = _worker()
        w._models[os.path.dirname(qc)] = _Model(qc)
        extra = w._find_bodygroup_smds(ref)
        self.assertEqual(self._names(extra), [])          # целая - сам reference
        self.assertEqual(w._swap_reference_for_choice(ref, extra), ref)

        w = _worker({'broken': 1})
        w._models[os.path.dirname(qc)] = _Model(qc)
        extra = w._find_bodygroup_smds(ref)
        self.assertEqual(self._names(extra), ['c_bottle_broken.smd'])
        main = w._swap_reference_for_choice(ref, extra)
        self.assertEqual(os.path.basename(main), 'c_bottle_broken.smd')
        self.assertEqual(extra, [])                       # стала основным мешем

    def test_reference_that_is_not_the_default_variant_gives_way(self):
        """У Далокоша reference - надкушенная плитка, а по умолчанию игра
        рисует целую: обе сразу лежали одна в другой"""
        qc = _decompiled(self.tmp, 'c_chocolate',
                         '$bodygroup "bites"\n{\n\tstudio "whole.smd"\n\tstudio "bite.smd"\n}\n',
                         ['whole.smd', 'bite.smd'])
        ref = os.path.join(os.path.dirname(qc), 'bite.smd')
        w = _worker()
        w._models[os.path.dirname(qc)] = _Model(qc)
        extra = w._find_bodygroup_smds(ref)
        self.assertEqual(self._names(extra), ['whole.smd'])
        main = w._swap_reference_for_choice(ref, extra)
        self.assertEqual(os.path.basename(main), 'whole.smd')
        self.assertEqual(extra, [])

    def test_caber_shows_one_head_at_a_time_even_though_both_are_bodygroup_files(self):
        """По маске *_bodygroup.smd находились ОБА набалдашника - и кабер
        стоял целым и взорванным разом"""
        qc = _decompiled(self.tmp, 'c_caber', CABER_QC,
                         ['c_caber_reference.smd', 'caber_top_bodygroup.smd',
                          'caber_exploded_bodygroup.smd'])
        ref = os.path.join(os.path.dirname(qc), 'c_caber_reference.smd')

        w = _worker()
        w._models[os.path.dirname(qc)] = _Model(qc)
        self.assertEqual(self._names(w._find_bodygroup_smds(ref)),
                         ['caber_top_bodygroup.smd'])

        w = _worker({'broken': 1})
        w._models[os.path.dirname(qc)] = _Model(qc)
        extra = w._find_bodygroup_smds(ref)
        self.assertEqual(self._names(extra), ['caber_exploded_bodygroup.smd'])
        self.assertEqual(w._swap_reference_for_choice(ref, extra), ref)


class SessionSwitchTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.qc = _decompiled(self._dir.name, 'c_bottle', BOTTLE_QC,
                              ['c_bottle.smd', 'c_bottle_broken.smd'])
        self.s = AppSession()
        self.s._mode = 'demoman_c_bottle'
        self.s.preview.weapon_key = 'c_bottle'
        patches = [
            patch('src.services.decompile_cache.find_cached_qc_for_weapon',
                  lambda key: self.qc if key == 'c_bottle' else None),
            patch.object(self.s.controller, 'load_game_model'),
            patch.object(type(self.s), 'tf2_paths', staticmethod(
                lambda: {'root': 'r', 'misc_vpk': 'm', 'textures_vpk': 't'})),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self._dir.cleanup()

    def test_states_are_listed_with_readable_labels(self):
        self.assertEqual(self.s.bodygroups(), [
            {'name': 'broken', 'chosen': 0, 'variants': ['основной', 'разбитая'],
             'default': 0, 'projectile': False, 'custom': False, 'own': [False, False]}])

    def test_switching_reloads_the_model_with_the_choice(self):
        res = self.s.set_bodygroup('broken', 1)
        self.assertNotIn('error', res)
        self.assertEqual(res['bodygroups'][0]['chosen'], 1)
        kw = self.s.controller.load_game_model.call_args.kwargs
        self.assertEqual(kw['bodygroups'], {'broken': 1})
        # Назад к основному - выбор снимается, а не хранится нулём
        self.s.set_bodygroup('broken', 0)
        self.assertEqual(self.s._bodygroups, {})
        self.assertIn('error', self.s.set_bodygroup('broken', 5))
        self.assertIn('error', self.s.set_bodygroup('nope', 0))

    def test_no_own_models_means_no_cache_lookup(self):
        """Вызов стоит перед стартом воркера превью: поиск QC задержал бы модель"""
        with patch('src.services.decompile_cache.find_cached_qc_for_weapon',
                   side_effect=AssertionError('поиск QC')):
            self.assertEqual(self.s.states.view_overrides(), ({}, None))

    def test_parts_wait_for_the_main_state(self):
        self.s._bodygroups = {'broken': 1}
        self.s._obj_path = __file__            # хоть какой-то файл: до разбора не дойдёт
        with patch('src.services.mesh_parts_service.load', return_value=MagicMock()):
            self.assertIn('error', self.s.parts._parts_model(''))

    def test_default_is_variant_zero_even_if_reference_is_another(self):
        """Далокош: reference надкушенный, но по умолчанию игра рисует целый.
        Сеанс считал «по умолчанию» надкушенный, воркер - целый, и выбор
        надкушенного снимался, превращаясь в целый"""
        self.s.preview.weapon_key = 'c_chocolate'
        qc = _decompiled(self._dir.name, 'c_chocolate',
                         '$bodygroup "bites"\n{\n\tstudio "whole.smd"\n\tstudio "bite.smd"\n}\n',
                         ['whole.smd', 'bite.smd'])
        with patch('src.services.decompile_cache.find_cached_qc_for_weapon', lambda k: qc), \
                patch('src.services.smd_service.find_reference_smd',
                      lambda d, k: os.path.join(d, 'bite.smd')):
            self.assertEqual(self.s.bodygroups()[0]['default'], 0)
            self.s.set_bodygroup('bites', 1)
        self.assertEqual(self.s._bodygroups, {'bites': 1})

    def _own_smd(self):
        path = os.path.join(self._dir.name, 'mine.smd')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('version 1\ntriangles\nend\n')
        return path

    def test_state_gets_own_model_and_shows_up(self):
        """Своя модель разбитой бутылки - в part_models под именем её SMD,
        в кадре сразу это состояние, у кнопки точка"""
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            res = self.s.states.load_state_model('broken', 1, self._own_smd())
        self.assertNotIn('error', res)
        self.assertEqual(list(self.s.preview.part_models), ['c_bottle_broken'])
        self.assertEqual(self.s._bodygroups, {'broken': 1})
        self.assertEqual(self.s.bodygroups()[0]['own'], [False, True])
        with patch.object(self.s, '_autosave'):
            self.s.states.drop_state_model('broken', 1)
        self.assertEqual(self.s.preview.part_models, {})

    def test_own_model_of_main_state_forgets_parts_but_keeps_other_states(self):
        self.s.preview.part_models['c_bottle_broken'] = self._own_smd()
        self.s.preview.part_cuts = {'c_bottle': [1]}
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            self.s.states.load_state_model('broken', 0, self._own_smd())
        self.assertEqual(self.s.preview.part_cuts, {})
        self.assertEqual(sorted(self.s.preview.part_models), ['c_bottle', 'c_bottle_broken'])
        self.assertEqual(self.s._bodygroups, {})

    def test_obj_state_gets_its_own_material_when_the_model_arrives(self):
        """OBJ из интернета: развёртка своя - состоянию свой материал на его
        треугольники с картинкой из файла, общая карточка не трогается"""
        from PIL import Image

        folder = os.path.dirname(self.qc)
        tri = ('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
               'triangles\nc_bottle\n0 0 0 0 0 0 1 0 0\n0 1 0 0 0 0 1 1 0\n'
               '0 0 1 0 0 0 1 0 1\nend\n')
        for name in ('c_bottle.smd', 'c_bottle_broken.smd'):
            with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
                f.write(tri)
        tmp = self._dir.name
        Image.new('RGB', (4, 4), 'red').save(os.path.join(tmp, 'tex.png'))
        with open(os.path.join(tmp, 'm.mtl'), 'w', encoding='utf-8') as f:
            f.write('newmtl m\nmap_Kd tex.png\n')
        obj = os.path.join(tmp, 'broken.obj')
        with open(obj, 'w', encoding='utf-8') as f:
            f.write('mtllib m.mtl\nv 0 0 0\nv 2 0 0\nv 0 2 0\nvt 0 0\nvt 1 0\nvt 0 1\n'
                    'usemtl m\nf 1/1 2/2 3/3\n')
        self.s.preview.textures.material_names = ['c_bottle']
        with patch.object(self.s, '_work_dir', lambda: tmp), \
                patch.object(self.s, '_autosave'):
            res = self.s.states.load_state_model('broken', 1, obj)
        self.assertNotIn('error', res)
        self.assertTrue(res['own_material'] and res['texture'])
        self.assertIn('c_bottle_broken', self.s.preview.part_models)
        self.assertEqual(len(self.s._after_model), 1)     # материал - с моделью
        self.assertEqual(self.s.preview.textures.textures.get('red', {}), {})

        # Приехал кадр по прежнему запросу, без своей модели: материал ждёт
        # следующего, а не пропадает
        stale = os.path.join(tmp, 'stale.obj')
        with open(stale, 'w', encoding='utf-8') as f:
            f.write('# Sources: c_bottle.smd|c_bottle_broken.smd\n')
        self.s._obj_path = stale
        pending, self.s._after_model = self.s._after_model, []
        pending[0]()
        self.assertEqual(len(self.s._after_model), 1)
        self.assertEqual(self.s.preview.part_materials, {})

        # Кадр собран из основного и разбитой: треугольники разбитой - второй
        # отрезок материала c_bottle
        preview = os.path.join(tmp, 'tf2sg_3d_x')
        os.makedirs(os.path.join(preview, 'model'))
        for name in ('c_bottle.smd', 'c_bottle_broken.smd'):
            with open(os.path.join(preview, 'model', name), 'w', encoding='utf-8') as f:
                f.write(tri)
        obj_path = os.path.join(preview, 'model.obj')
        with open(obj_path, 'w', encoding='utf-8') as f:
            f.write('# Sources: c_bottle.smd|c_bottle_broken.smd\n')
        self.s._obj_path = obj_path
        model = MagicMock(uv={'c_bottle': [0, 1]})
        self.assertEqual(self.s.states._spans('c_bottle_broken')(model),
                         {'c_bottle': (1, 2)})

    def _obj_with_picture(self):
        from PIL import Image
        tmp = self._dir.name
        Image.new('RGB', (4, 4), 'red').save(os.path.join(tmp, 'tex.png'))
        with open(os.path.join(tmp, 'm.mtl'), 'w', encoding='utf-8') as f:
            f.write('newmtl m\nmap_Kd tex.png\n')
        obj = os.path.join(tmp, 'whole.obj')
        with open(obj, 'w', encoding='utf-8') as f:
            f.write('mtllib m.mtl\nv 0 0 0\nv 2 0 0\nv 0 2 0\nvt 0 0\nvt 1 0\nvt 0 1\n'
                    'usemtl m\nf 1/1 2/2 3/3\n')
        return obj

    def _real_smds(self):
        tri = ('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\nend\n'
               'triangles\nc_bottle\n0 0 0 0 0 0 1 0 0\n0 1 0 0 0 0 1 1 0\n'
               '0 0 1 0 0 0 1 0 1\nend\n')
        for name in ('c_bottle.smd', 'c_bottle_broken.smd'):
            with open(os.path.join(os.path.dirname(self.qc), name), 'w', encoding='utf-8') as f:
                f.write(tri)

    def test_obj_of_main_state_sharing_material_gets_its_own(self):
        """Материал основного делит игровое состояние (целая и разбитая -
        один c_bottle): картинка из файла на главной легла бы и на него.
        Основному - свой материал, главная карточка остаётся игровой"""
        self._real_smds()
        self.s.preview.textures.material_names = ['c_bottle']
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            res = self.s.states.load_state_model('broken', 0, self._obj_with_picture())
        self.assertNotIn('error', res)
        self.assertTrue(res['own_material'])
        self.assertEqual(len(self.s._after_model), 1)
        self.assertEqual(self.s.preview.textures.textures.get('red', {}), {})

    def test_obj_of_main_state_alone_paints_the_main_card(self):
        """Материал основного больше никто не рисует: картинка из файла - на
        главную карточку, своего материала нет"""
        self._real_smds()
        with open(os.path.join(os.path.dirname(self.qc), 'c_bottle_broken.smd'), 'w',
                  encoding='utf-8') as f:
            f.write('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\n'
                    'end\ntriangles\nglass\n0 0 0 0 0 0 1 0 0\n0 1 0 0 0 0 1 1 0\n'
                    '0 0 1 0 0 0 1 0 1\nend\n')
        self.s.preview.textures.material_names = ['c_bottle']
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            res = self.s.states.load_state_model('broken', 0, self._obj_with_picture())
        self.assertNotIn('error', res)
        self.assertNotIn('own_material', res)
        self.assertEqual(self.s._after_model, [])
        shown = self.s.preview.textures.textures
        self.assertTrue(any(os.path.basename(p or '') == 'tex.png'
                            for team in shown.values() for p in team.values()))
        # Убрали модель - картинка из файла уходит с главной карточки
        with patch.object(self.s, '_autosave'):
            self.s.states.drop_state_model('broken', 0)
        self.assertFalse(any(os.path.basename(p or '') == 'tex.png'
                             for team in shown.values() for p in team.values()))

    def test_obj_of_main_state_drops_the_game_cards(self):
        """Форма на всё оружие - одна карточка, под именем своего материала:
        остальные карточки игровой модели в сборке уже ничего не красят"""
        self._real_smds()
        with open(os.path.join(os.path.dirname(self.qc), 'c_bottle_broken.smd'), 'w',
                  encoding='utf-8') as f:
            f.write('version 1\nnodes\n0 "root" -1\nend\nskeleton\ntime 0\n0 0 0 0 0 0 0\n'
                    'end\ntriangles\nglass\n0 0 0 0 0 0 1 0 0\n0 1 0 0 0 0 1 1 0\n'
                    '0 0 1 0 0 0 1 0 1\nend\n')
        self.s.preview.textures.material_names = ['c_bottle', 'c_bottle_label']
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            self.s.states.load_state_model('broken', 0, self._obj_with_picture())
        self.assertEqual(self.s.preview.textures.material_names, [])
        red = self.s.preview.textures.textures['red']
        self.assertEqual(os.path.basename(red.get('c_bottle') or ''), 'tex.png')

    def test_state_fit_scales_around_the_centre(self):
        from src.services.mesh_import_service import smd_points
        self._real_smds()
        own = os.path.join(os.path.dirname(self.qc), 'c_bottle_broken.smd')
        self.s.preview.part_models['c_bottle_broken'] = own
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            res = self.s.states.set_state_fit('broken', 1, {'scale': 2})
            self.assertEqual(res['fit']['scale'], 2)
            again = self.s.states.set_state_fit('broken', 1, {'scale': 1})
        before, after = smd_points(own), smd_points(self.s.preview.part_models['c_bottle_broken'])
        # Поправка считается от исходника, а не копится: единица - как было
        self.assertTrue((abs(before - after) < 1e-4).all())
        self.assertEqual(again['fit']['scale'], 1)

    def test_state_materials_survive_forgetting_parts(self):
        """Своя модель основного состояния стирает части, но не свой материал
        другого состояния: он по своему SMD"""
        p = self.s.preview
        p.part_materials = {'c_bottle': [
            {'name': 'c_bottle_part1', 'card': 'c_bottle', 'tris': [0], 'total': 2},
            {'name': 'c_bottle_part2', 'card': 'c_bottle', 'tris': [1], 'total': 2,
             'state': 'c_bottle_broken'}]}
        p.sync_part_cards()
        p.textures.textures.setdefault('red', {})['c_bottle_part2'] = 'mine.png'
        p.part_models['c_bottle_broken'] = self._own_smd()
        with patch.object(self.s, '_work_dir', lambda: self._dir.name), \
                patch.object(self.s, '_autosave'):
            self.s.states.load_state_model('broken', 0, self._own_smd())
        self.assertEqual([e['name'] for e in p.part_materials['c_bottle']], ['c_bottle_part2'])
        self.assertEqual(p.textures.textures['red']['c_bottle_part2'], 'mine.png')
        with patch.object(self.s, '_autosave'):
            self.s.states.drop_state_model('broken', 1)
        self.assertEqual(p.part_materials, {})

    def test_no_switch_for_own_model_or_other_kinds(self):
        self.s.preview.custom_smd_path = self.qc
        self.assertEqual(self.s.bodygroups(), [])
        self.s.preview.custom_smd_path = None
        self.s._mode = 'scout_body'
        self.assertEqual(self.s.bodygroups(), [])


class LabelTests(unittest.TestCase):
    def test_known_words_and_fallbacks(self):
        self.assertEqual(_variant_label('C:/x/c_bottle.smd', 'c_bottle'), 'основной')
        self.assertEqual(_variant_label('C:/x/c_bottle_broken.smd', 'c_bottle'), 'разбитая')
        self.assertEqual(_variant_label('C:/x/caber_exploded_bodygroup.smd', 'c_caber'),
                         'после взрыва')
        self.assertEqual(_variant_label('C:/x/caber_top_bodygroup.smd', 'c_caber'), 'основной')
        self.assertEqual(_variant_label('C:/x/chocolate_bite_bodygroup.smd', 'c_chocolate'),
                         'надкушено')
        self.assertEqual(_variant_label('C:/x/scope_bodygroup.smd', 'c_rifle'), 'scope')
        self.assertEqual(_variant_label(None, 'c_caber'), 'без части')


if __name__ == '__main__':
    unittest.main()
