"""Уменьшение картинки с почти прозрачной альфой: цвет не должен уехать

Обрез из альфа-маски блика 0..81: рукоять в моде выходила красно-жёлтыми
пятнами вместо коричневой, потому что Pillow домножал цвет на альфу
"""

from PIL import Image

from src.services.texture_service import resize_straight

BROWN = (120, 60, 30)


def test_color_under_near_zero_alpha_survives():
    img = Image.new("RGBA", (8, 8), BROWN + (1,))
    small = resize_straight(img, (2, 2), Image.BICUBIC)
    assert small.getpixel((0, 0)) == BROWN + (1,)


def test_rgb_image_is_plain_resize():
    img = Image.new("RGB", (8, 8), BROWN)
    assert resize_straight(img, (2, 2), Image.BICUBIC).getpixel((1, 1)) == BROWN
