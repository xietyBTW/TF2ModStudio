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
