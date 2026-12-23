"""Готовый VTF на карточке открывается везде, где открывают картинку"""

import pytest
from PIL import Image, UnidentifiedImageError

from src.services.picture_check import trouble
from src.services.texture_service import TextureService


def test_vtf_is_a_picture_like_any_other(tmp_path):
    png = tmp_path / 'own.png'
    Image.new('RGBA', (16, 16), (200, 40, 40, 255)).save(png)
    TextureService.create_vtf(str(png), str(tmp_path), 'DXT5', [], {})
    vtf = tmp_path / 'own.vtf'
    with Image.open(vtf) as img:
        red, green, _blue, _alpha = img.convert('RGBA').getpixel((8, 8))
    assert img.size == (16, 16) and red > 180 > 80 > green
    assert trouble(str(vtf)) == ''

    vtf.write_bytes(vtf.read_bytes()[:40])
    with pytest.raises(UnidentifiedImageError):
        Image.open(vtf)
    assert trouble(str(vtf))
