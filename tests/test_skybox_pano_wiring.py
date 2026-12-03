"""
Панорама 360° в режиме неба: перенос фото должен что-то менять

Нарезка панорамы на шесть граней и сборка из неё существовали давно
(`SkyboxService.split_equirect_to_faces`, `skybox_build_data`), но между ними
и страницей не было проводки: `set_texture('__pano__', …)` молча складывал
путь в домен, воркер нарезки никто не запускал, а в `BuildRequest` поля неба
не попадали. Со стороны это выглядело так: перенёс фото 360° - не изменилось
ничего

Здесь проверяется именно проводка сеанса, а не арифметика нарезки (её держит
test_skybox_service) и не приоритет граней (test_texture_state)
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from src.app.session import AppSession
from src.data.skyboxes import SKY_PANO_KEY, SKYBOX_MODE
from src.shared.constants import Team


class SkyboxPanoWiringTests(unittest.TestCase):
    def setUp(self):
        self.session = AppSession()
        self.session._mode = SKYBOX_MODE

    def test_pano_starts_the_split(self):
        """Панорама одна на все шесть граней - её надо нарезать

        До нарезки превью её не видит вовсе: грани показываются по
        `resolve_skybox_face`, а `skybox_split_faces` заполняет только воркер
        """
        with patch.object(self.session.skybox, 'split') as split, \
             patch.object(self.session, '_put_skybox') as put:
            self.session._after_skybox_texture(SKY_PANO_KEY, 'C:/pano.png')

        split.assert_called_once_with('C:/pano.png')
        # Событие пошлёт сам воркер, когда нарежет: сейчас показывать нечего
        put.assert_not_called()

    def test_removing_the_pano_forgets_the_split(self):
        """Снятая панорама не должна оставлять свои грани в кадре"""
        self.session.preview.textures.skybox_split_faces = {'up': 'C:/up.png'}

        with patch.object(self.session.skybox, 'stop_split') as stop, \
             patch.object(self.session, '_put_skybox') as put:
            self.session._after_skybox_texture(SKY_PANO_KEY, None)

        stop.assert_called_once()
        self.assertEqual(self.session.preview.textures.skybox_split_faces, {})
        put.assert_called_once()

    def test_face_only_refreshes_the_preview(self):
        """Своя грань уже в домене - её достаточно показать, резать нечего"""
        with patch.object(self.session.skybox, 'split') as split, \
             patch.object(self.session, '_put_skybox') as put:
            self.session._after_skybox_texture('lf', 'C:/lf.png')

        split.assert_not_called()
        put.assert_called_once()

    def test_view_state_carries_the_faces(self):
        """Ответ на замену грани - небо целиком, а не пустой альбом модели"""
        t = self.session.preview.textures
        t.textures[Team.RED]['lf'] = __file__
        t.skybox_stock_faces = {'ft': __file__}
        state = self.session.view_state()
        self.assertEqual(state['sky']['faces'], {'lf': __file__, 'ft': __file__})
        self.assertEqual(state['uploaded_cards'], ['lf'])
        self.assertFalse(state['has_teams'])

    def test_foreign_material_is_not_our_business(self):
        """Материал модели в режиме неба - не грань и не панорама"""
        with patch.object(self.session.skybox, 'split') as split, \
             patch.object(self.session, '_put_skybox') as put:
            self.session._after_skybox_texture('c_scattergun', 'C:/x.png')

        split.assert_not_called()
        put.assert_not_called()

    def test_event_carries_pano_and_resolved_faces(self):
        """Странице нужны и грани, и панорама: у панорамы своя карточка

        Без неё фото 360° некуда положить - грани принимают по одной картинке
        каждая
        """
        t = self.session.preview.textures
        with patch.object(t, 'resolve_skybox_face',
                          side_effect=lambda f: f'C:/{f}.png'), \
             patch.object(t, 'skybox_pano', return_value='C:/pano.png'), \
             patch.object(self.session, '_put') as put:
            self.session._put_skybox()

        name, payload = put.call_args[0][0], put.call_args[1]
        self.assertEqual(name, 'skybox')
        self.assertEqual(payload['pano'], 'C:/pano.png')
        self.assertEqual(payload['pano_key'], SKY_PANO_KEY)
        self.assertEqual(sorted(payload['faces']),
                         ['bk', 'dn', 'ft', 'lf', 'rt', 'up'])


if __name__ == '__main__':
    unittest.main()


class SkyboxSwitchTests(unittest.TestCase):
    """Другое небо - другой предмет: панорама «Все карты» не переезжает на
    выбранное небо, а работа пишется под именем неба"""

    def setUp(self):
        self.session = AppSession()
        self.paths = patch.object(self.session, 'tf2_paths', return_value={'root': 'C:/tf2'})
        self.paths.start()
        self.load = patch.object(self.session.skybox, 'load').start()
        self.split = patch.object(self.session.skybox, 'split').start()

    def tearDown(self):
        patch.stopall()

    def _pano(self, path='C:/pano.png'):
        from src.domain.preview.texture_state import Team
        self.session.preview.textures.textures[Team.RED][SKY_PANO_KEY] = path

    def test_other_sky_starts_clean(self):
        from src.data.skyboxes import SKY_ALL_MAPS_KEY
        self.session.load_skybox(SKY_ALL_MAPS_KEY)
        self._pano()
        self.session.preview.textures.skybox_split_faces = {'up': 'C:/up.png'}
        with patch('src.domain.preview.texture_state._existing', side_effect=lambda p: p):
            self.session.load_skybox('sky_upward')
            self.assertIsNone(self.session.preview.textures.skybox_pano())
        self.assertEqual(self.session.preview.textures.skybox_split_faces, {})
        self.assertEqual(self.session._work_key(), 'skybox__sky_upward')

    def test_same_sky_keeps_its_pano(self):
        self.session.load_skybox('sky_upward')
        self._pano()
        with patch('src.domain.preview.texture_state._existing', side_effect=lambda p: p):
            self.session.load_skybox('sky_upward')
            self.assertEqual(self.session.preview.textures.skybox_pano(), 'C:/pano.png')
        self.split.assert_called_with('C:/pano.png')
