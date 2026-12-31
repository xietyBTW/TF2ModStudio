"""Маски шпиона: своей картинкой может быть любая из девяти"""

from unittest.mock import patch

from src.data.player_characters import SPY_MASK_MODE_KEY
from src.services.build_request import BuildRequest
from src.services.vpk_service import VPKService


def test_masks_build_without_the_first_one(tmp_path):
    request = BuildRequest(mode=SPY_MASK_MODE_KEY, image_path=None, filename='masks.vpk', size=(8, 8),
                           format_type='DXT1', tf2_root_dir=str(tmp_path))
    with patch('src.services.spy_mask_build.build_spy_masks_vpk', return_value=(True, 'готово')) as build:
        assert VPKService.build_vpk(request)[:2] == (True, 'готово')
    build.assert_called_once()


def test_animated_mask_plays_in_the_game(tmp_path):
    """GIF ложился в маску первым кадром: прокси в VMT ему не писали"""
    from types import SimpleNamespace
    from PIL import Image
    from src.data.player_characters import SPY_DISGUISE_MASKS
    from src.services import spy_mask_build
    from src.shared.constants import EXTRA_TEX_USE_GAME_ORIGINAL
    gif = tmp_path / 'a.gif'
    frames = [Image.new('RGB', (8, 8), c) for c in ('red', 'blue')]
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=100)
    animated = SPY_DISGUISE_MASKS[0][1]
    ctx = SimpleNamespace(vpkroot_dir=tmp_path / 'mod', decompile_dir=tmp_path, cleanup=lambda **k: None)
    with (patch.object(spy_mask_build, '_game_vmt', return_value=tmp_path / 'none.vmt'),
          patch.object(spy_mask_build.PackagingService, 'create_vpk_file', return_value='x.vpk')):
        ok, _ = spy_mask_build.build_spy_masks_vpk(
            ctx, None, (8, 8), 'DXT1', [], {}, 'x.vpk', str(tmp_path), 'ru',
            lambda name, _: str(gif) if name == animated else EXTRA_TEX_USE_GAME_ORIGINAL,
            str(tmp_path), False, False, {})
    vmt = next((tmp_path / 'mod').rglob('*.vmt'))
    assert ok and vmt.stem == animated
    assert 'animatedtexture' in vmt.read_text(encoding='utf-8').lower()
