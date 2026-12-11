"""
Косметические стили стоковой модели (Летающая гильотина)

QC гильотины:
    { "c_sd_cleaver"        "c_sd_cleaver_bloody" }
    { "c_sd_cleaver_bloody" "c_sd_cleaver_bloody" }

Строка стиля выровнена по колонкам с базовой, поэтому её материал - ЗАМЕНА
базового, а не ещё один материал модели: в базовый альбом карточкой он не
уезжает
"""

import unittest

from src.domain.preview import style_build
from src.domain.preview.session import PreviewSession

ROWS = [['c_sd_cleaver', 'c_sd_cleaver_bloody'],
        ['c_sd_cleaver_bloody', 'c_sd_cleaver_bloody']]


def _session():
    s = PreviewSession()
    s.textures.material_names = ['c_sd_cleaver']
    s.textures.main_material = 'c_sd_cleaver'
    s.textures.skin_info = {'rows': ROWS, 'styles': [('Bloody', 1)]}
    return s


class StyleTextureTests(unittest.TestCase):
    def test_style_shows_its_own_game_texture(self):
        s = _session()
        s.adopt_style_textures({1: {'c_sd_cleaver': __file__}})
        s.textures.active_skin = 1
        self.assertEqual(s.card_materials(), ['c_sd_cleaver'])
        self.assertEqual(s.visible_textures(), {'c_sd_cleaver': __file__})
        # Оригинал стиля - не правка человека: в сохранённую работу и в сборку
        # уехали бы временные PNG вместо его выбора
        self.assertEqual(s.textures.skin_overrides, {})

    def test_qc_case_of_the_style_material_finds_its_card(self):
        s = _session()
        s.adopt_style_textures({1: {'C_SD_Cleaver': __file__}})
        s.textures.active_skin = 1
        self.assertEqual(s.card_materials(), ['c_sd_cleaver'])

    def test_style_cell_in_qc_case_leads_to_the_card(self):
        s = _session()
        s.textures.skin_info = {'rows': [[n.upper() for n in r] for r in ROWS],
                                'styles': [('Bloody', 1)]}
        self.assertEqual(s.textures.build_slot('C_SD_CLEAVER_BLOODY')[:2], ('c_sd_cleaver', 1))

    def test_user_texture_wins_over_the_game_one(self):
        s = _session()
        s.adopt_style_textures({1: {'c_sd_cleaver': __file__}})
        s.textures.active_skin = 1
        mine = __file__.replace('.py', '_mine.py')
        open(mine, 'w').close()
        try:
            s.textures.set_texture('c_sd_cleaver', mine)
            self.assertEqual(s.visible_textures(), {'c_sd_cleaver': mine})
            # Сборка спрашивает материал строки стиля по ЕГО имени
            self.assertEqual(
                s.textures.style_upload_for('c_sd_cleaver_bloody'), mine)
        finally:
            import os
            os.unlink(mine)

    def test_game_original_is_not_offered_to_the_build(self):
        s = _session()
        s.adopt_style_textures({1: {'c_sd_cleaver': __file__}})
        self.assertIsNone(s.textures.style_upload_for('c_sd_cleaver_bloody'))


class SingleMaterialModelTests(unittest.TestCase):
    """У гильотины ОДИН материал: превью держит её текстуру под служебным
    ключом, а не под именем из QC. Под именем карточка стиля была пустой"""

    def _session(self):
        from src.domain.preview.texture_state import SINGLE_TEX_KEY

        s = PreviewSession()
        s.textures.material_names = [SINGLE_TEX_KEY]
        s.textures.skin_info = {'rows': ROWS, 'styles': [('Bloody', 1)]}
        s.adopt_style_textures({1: {'c_sd_cleaver': __file__}})
        s.textures.active_skin = 1
        return s, SINGLE_TEX_KEY

    def test_style_card_is_not_empty(self):
        s, key = self._session()
        self.assertEqual(s.card_materials(), [key])
        self.assertEqual(s.visible_textures(), {key: __file__})

    def test_drop_and_add_back_keeps_the_game_original(self):
        s, key = self._session()
        self.assertTrue(s.drop_from_style(key))
        self.assertEqual(s.card_materials(), [])
        self.assertEqual(s.style_candidates(), [key])
        self.assertTrue(s.add_to_style(key))
        self.assertEqual(s.visible_textures(), {key: __file__})

    def test_build_finds_the_users_style_texture(self):
        s, key = self._session()
        mine = __file__.replace('.py', '_single.py')
        open(mine, 'w').close()
        try:
            s.textures.set_texture(key, mine)
            self.assertEqual(
                s.textures.style_upload_for('c_sd_cleaver_bloody'), mine)
        finally:
            import os
            os.unlink(mine)


class CustomGeometryStyleTests(unittest.TestCase):
    """Стиль у своей модели: игровая кровь нарисована под стоковую развёртку.
    Материал стиля здесь есть только в строке стиля, как `c_energydrink_purp`
    Критоколы (у настоящей катаны он стоит и в базовой строке)"""

    def _session(self, mine):
        from src.domain.preview.texture_state import SINGLE_TEX_KEY

        s = PreviewSession()
        s.textures.material_names = [SINGLE_TEX_KEY]
        s.textures.skin_info = {'rows': [['c_shogun_katana'], ['c_shogun_katana_blood']],
                                'styles': [('Blood', 1)]}
        s.textures.custom_geometry = lambda: True
        s.textures.textures = {'red': {SINGLE_TEX_KEY: mine}, 'blu': {SINGLE_TEX_KEY: mine}}
        s.adopt_style_textures({1: {'c_shogun_katana': __file__}})
        s.textures.active_skin = 1
        return s, SINGLE_TEX_KEY

    def test_style_without_own_picture_is_the_base(self):
        s, key = self._session(__file__ + 'x')
        open(__file__ + 'x', 'w').close()
        try:
            self.assertTrue(s.drop_from_style(key))
            self.assertEqual(s.scene_textures(), {key: __file__ + 'x'})
            # Строка стиля ведёт в базовый материал, кровь спрашивать незачем
            self.assertEqual(style_build.style_cells(s), ({1: {0: 'c_shogun_katana'}}, {}))
            self.assertEqual(style_build.materials_to_ask(s), [])
            # Оставленная в стиле без своей картинки - тоже база
            self.assertTrue(s.add_to_style(key))
            self.assertEqual(style_build.materials_to_ask(s), ['c_shogun_katana_blood'])
            self.assertEqual(style_build.answer(s.textures, 'c_shogun_katana_blood'),
                             __file__ + 'x')
        finally:
            import os
            os.unlink(__file__ + 'x')

    def test_stock_geometry_keeps_the_game_style(self):
        s, key = self._session(__file__)
        s.textures.custom_geometry = lambda: False
        s.textures.textures = {}
        self.assertEqual(s.visible_textures(), {key: __file__})
        # Нетронутая кровь остаётся игре: спрашивать сборке нечего
        self.assertEqual(style_build.materials_to_ask(s), [])

    def test_own_blood_on_stock_geometry_reaches_the_build(self):
        """Материал, которого нет в базовой строке, сборка раньше не
        спрашивала вовсе, и своя картинка стиля в мод не попадала"""
        s, key = self._session(__file__)
        s.textures.custom_geometry = lambda: False
        s.textures.set_texture(key, __file__)
        self.assertEqual(style_build.materials_to_ask(s), ['c_shogun_katana_blood'])
        self.assertEqual(style_build.answer(s.textures, 'c_shogun_katana_blood'), __file__)


class StyleCellsTests(unittest.TestCase):
    """Материал в стиле - свой у стиля, остальные общие с базой. Стиль Valve
    меняет корпус (body -> body_bloody), линзу не трогает"""

    def _session(self):
        s = PreviewSession()
        t = s.textures
        t.material_names = ['body', 'lens']
        t.main_material = 'body'
        t.skin_info = {'rows': [['body', 'lens'], ['body_bloody', 'lens']],
                       'styles': [('Bloody', 1)]}
        s.adopt_style_textures({1: {'body': __file__}})
        t.active_skin = 1
        return s

    def test_untouched_style_keeps_valve_table(self):
        s = self._session()
        self.assertEqual(style_build.style_cells(s), ({}, {}))

    def test_dropped_card_becomes_the_base(self):
        s = self._session()
        self.assertTrue(s.drop_from_style('body'))
        self.assertEqual(style_build.style_cells(s), ({1: {0: 'body'}}, {}))
        # Модель в стиле показывает базу, а не кровь Valve
        self.assertNotEqual(s.scene_textures().get('body'), __file__)

    def test_own_picture_on_unchanged_material_gets_own_name(self):
        s = self._session()
        self.assertTrue(s.add_to_style('lens'))
        s.textures.set_texture('lens', __file__)
        self.assertEqual(style_build.style_cells(s),
                         ({1: {1: 'lens_bloody'}}, {'lens_bloody': __file__}))

    def test_undo_to_the_start_keeps_the_game_style(self):
        """Точка отсчёта истории снята до того, как воркер прислал стили:
        отмена до неё стирала кровь Valve, и сборка писала в стиль базу"""
        s = PreviewSession()
        t = s.textures
        t.material_names = ['body', 'lens']
        t.skin_info = {'rows': [['body', 'lens'], ['body_bloody', 'lens']],
                       'styles': [('Bloody', 1)]}
        start = s.user_edits()
        s.adopt_style_textures({1: {'body': __file__}})
        s.forget_user_edits()
        s.apply_user_edits(start)
        self.assertEqual(s.skin_chosen, {1: {'body'}})
        self.assertEqual(style_build.style_cells(s), ({}, {}))

    def test_dropped_game_material_stays_dropped_on_reopen(self):
        """Снятую кровь воркер при открытии работы добавлял обратно"""
        s = self._session()
        self.assertTrue(s.drop_from_style('body'))
        saved = s.user_edits()
        again = PreviewSession()
        again.textures.material_names = ['body', 'lens']
        again.textures.skin_info = s.textures.skin_info
        again.apply_user_edits(saved)
        again.adopt_style_textures({1: {'body': __file__}})
        self.assertEqual(again.skin_chosen, {1: set()})
        # Добавили обратно - снова в стиле
        again.textures.active_skin = 1
        self.assertTrue(again.add_to_style('body'))
        self.assertEqual(again.user_edits()['skin_dropped'], {})

    def test_own_blue_picture_of_team_style_gets_own_name(self):
        """Синюю строку стиля сравнивали с красной базой: у линзы каски
        Aperture они расходятся всегда, и своя синяя картинка терялась"""
        s = PreviewSession()
        t = s.textures
        t.material_names = ['body_red', 'lens_red']
        t.main_material = 'body_red'
        t.skin_info = {'rows': [['body_red', 'lens_red'], ['body_blue', 'lens_blue'],
                                ['logo_red', 'lens_red'], ['logo_blue', 'lens_blue']],
                       'styles': [('Logo', 2)]}
        s.adopt_style_textures({2: {'body_red': __file__}})
        t.active_skin = 2
        self.assertTrue(s.add_to_style('lens_red'))
        t.set_texture('lens_red', __file__)
        t.active_team = 'blu'
        t.set_texture('lens_red', __file__)
        self.assertEqual(style_build.style_cells(s),
                         ({2: {1: 'lens_red_logo'}, 3: {1: 'lens_red_logo_blue'}},
                          {'lens_red_logo': __file__, 'lens_red_logo_blue': __file__}))

    def test_qc_rows_are_rewritten(self):
        import os
        import tempfile
        from src.services.material_plan import apply_style_cells
        from src.services.qc_skin_parser import parse_texturegroup_rows

        with tempfile.TemporaryDirectory() as tmp:
            qc = os.path.join(tmp, 'm.qc')
            with open(qc, 'w', encoding='utf-8') as f:
                f.write('$texturegroup "skinfamilies"\n{\n'
                        '\t{ "body" "lens" }\n\t{ "body_bloody" "lens" }\n}\n')
            apply_style_cells(qc, {1: {0: 'body', 1: 'lens_bloody'}})
            self.assertEqual(parse_texturegroup_rows(qc),
                             [['body', 'lens'], ['body', 'lens_bloody']])


class WorkerPairingTests(unittest.TestCase):
    """Пары «базовый материал -> материал стиля» строит воркер по строкам QC"""

    def _worker(self, rows):
        from src.services import qc_skin_parser
        from src.services.preview_3d_worker import Preview3DWorker

        w = object.__new__(Preview3DWorker)
        w._decomp_dir = 'x'
        w.misc_vpk_path, w.weapon_key = '', 'c_sd_cleaver'
        layout = qc_skin_parser.classify_rows(rows)
        w._model = lambda _d: type('M', (), {'layout': layout})()
        w._extract_multi_textures = lambda names: {n: f'{n}.png' for n in names}
        return w

    def test_guillotine(self):
        w = self._worker(ROWS)
        self.assertEqual(w._extract_style_textures(),
                         {1: {'c_sd_cleaver': 'c_sd_cleaver_bloody.png'}})

    def test_team_rows_are_not_styles(self):
        """RED/BLU - свой тумблер, а не стиль"""
        w = self._worker([['c_scattergun'], ['c_scattergun_blue']])
        self.assertEqual(w._extract_style_textures(), {})


class ItemStyleRowTests(unittest.TestCase):
    """Критокола - безымянная строка 2 модели Бонка, стилем её делает items_game"""

    def _layout(self):
        from src.services.qc_skin_parser import SkinLayout
        return SkinLayout(all_rows=[['c_energydrink'], ['c_energydrink_blu'],
                                    ['c_energydrink_purp']],
                          skins=[{'index': 0, 'role': 'RED'}, {'index': 1, 'role': 'BLU'},
                                 {'index': 2, 'role': 'Skin 2'}])

    def test_item_row_gets_its_game_texture(self):
        from src.services.texture_locator import style_pairs
        self.assertEqual(style_pairs(self._layout()), ({}, []))
        self.assertEqual(style_pairs(self._layout(), [2]),
                         ({2: {'c_energydrink': 'c_energydrink_purp'}},
                          ['c_energydrink_purp']))

    def test_copy_of_an_earlier_row_is_not_a_style(self):
        from src.services.texture_locator import style_pairs
        layout = self._layout()
        layout.all_rows[2] = ['c_energydrink_blu']
        self.assertEqual(style_pairs(layout, [2]), ({}, []))


class TeamStyleLensTests(unittest.TestCase):
    """Каска Aperture: стиль меняет корпус, линза в стиле та же, что в базе"""

    ROWS = [['body_red', 'lens_red'], ['body_blue', 'lens_blue'],
            ['logo_red', 'lens_red'], ['logo_blue', 'lens_blue']]

    def test_blue_style_row_is_compared_with_blue_base(self):
        from src.services.qc_skin_parser import SkinLayout
        from src.services.texture_locator import style_pairs
        layout = SkinLayout(all_rows=self.ROWS, skins=[])
        self.assertEqual(style_pairs(layout, [2])[0],
                         {2: {'body_red': 'logo_red'}, 3: {'body_red': 'logo_blue'}})

    def test_added_lens_shows_what_the_game_shows(self):
        from src.shared.constants import Team
        s = PreviewSession()
        t = s.textures
        t.material_names = ['body_red', 'lens_red']
        t.main_material = 'body_red'
        t.skin_info = {'rows': self.ROWS, 'styles': [('Logo', 2)]}
        t.textures = {Team.RED: {'lens_red': __file__}, Team.BLU: {}}
        s.adopt_style_textures({2: {'body_red': __file__}, 3: {'body_red': __file__}})
        t.active_skin = 2
        self.assertTrue(s.add_to_style('lens_red'))
        # Своей картинки стиля нет: линза в стиле та же, что в базе
        self.assertEqual(t.resolve_card('lens_red'), t.resolve_base('lens_red'))
        self.assertEqual(style_build.style_cells(s), ({}, {}))
        # На BLU игра линзу в стиле не меняет: сама в стиль она не попадает
        t.active_team = Team.BLU
        self.assertIn('lens_red', s.style_candidates())
