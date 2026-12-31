"""Своя модель «со своими материалами»: карточка с игровым именем показывает
игровую картинку, её же оставляет в моде сборка"""

import threading
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from src.app.custom_model_editor import CustomModelEditor
from src.domain.preview.session import PreviewSession


def test_game_name_without_a_picture_shows_the_game_texture(tmp_path):
    game = tmp_path / 'c_gun.png'
    Image.new('RGB', (4, 4)).save(game)
    p = PreviewSession()
    p.weapon_key, p.custom_smd_path, p.custom_keep_materials = 'c_gun', 'mine.smd', True
    quiet = SimpleNamespace(stop=lambda: None, apply_scene_extra=lambda: None)
    ed = CustomModelEditor(SimpleNamespace(
        preview=p, _lock=threading.RLock(), controller=quiet, viewmodel=quiet,
        _on_model_ready=lambda obj, tex: None, tf2_paths=lambda: {'error': 'нет игры'}))
    with patch.object(ed, '_game_pictures', return_value=({'c_gun': str(game)}, {})):
        ed._show_custom_model('mine.obj', ['c_gun', 'handle'], 'ru')
    assert p.visible_textures() == {'c_gun': str(game)}
    p.textures.set_texture('c_gun', str(tmp_path / 'own.png'))
    Image.new('RGB', (4, 4)).save(tmp_path / 'own.png')
    assert p.visible_textures() == {'c_gun': str(tmp_path / 'own.png')}
