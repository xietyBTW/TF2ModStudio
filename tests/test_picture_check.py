"""Битая картинка отвергается при выборе, а не посреди сборки"""

import pytest
from PIL import Image

from src.services import picture_check


@pytest.mark.parametrize('name, data', [
    ('text.png', b'hello'), ('empty.png', b''), ('broken.vtf', b'VTF\0' + b'\1' * 50)])
def test_broken_picture_is_refused(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    assert picture_check.trouble(str(path))


def test_cut_picture_is_refused_and_whole_one_is_not(tmp_path):
    path = tmp_path / 'a.png'
    Image.effect_noise((64, 64), 60).save(path)
    assert picture_check.trouble(str(path)) == ''
    cut = tmp_path / 'b.png'
    cut.write_bytes(path.read_bytes()[:900])
    assert picture_check.trouble(str(cut))


def test_picture_named_vtf_is_refused(tmp_path):
    """Сборка кладёт .vtf в мод как есть, и в игре он был бы фиолетовым"""
    path = tmp_path / 'a.vtf'
    Image.new('RGB', (8, 8)).save(path, 'PNG')
    assert picture_check.trouble(str(path))


def test_missing_picture_is_refused(tmp_path):
    assert picture_check.trouble(str(tmp_path))
    assert picture_check.trouble(str(tmp_path / 'no.png'))
