"""FOV вида от первого лица: чтение viewmodel_fov из игры и выбор человека"""

import re
from pathlib import Path

import pytest

from src.config.app_config import AppConfig
from src.services import viewmodel_fov
from src.services.viewmodel_fov import game_fov

BINDS = (b'bind "PGUP" "tf_use_min_viewmodels 0; viewmodel_fov 100"\n'
         b'bind "PGDN" "tf_use_min_viewmodels 1; viewmodel_fov 90"\n')


@pytest.fixture
def game(tmp_path):
    cfg = tmp_path / 'tf' / 'cfg'
    cfg.mkdir(parents=True)

    def write(data: bytes) -> str:
        (cfg / 'config.cfg').write_bytes(data)
        return str(tmp_path)
    return write


@pytest.mark.parametrize('data, expected', [
    (BINDS + b'viewmodel_fov "70"\nmat_viewportscale "1"\n', 70),
    (b'viewmodel_fov "70"\r\nviewmodel_fov "85"\r\n', 85),
    (b'  VIEWMODEL_FOV 90.4 // hands', 90),
    (b'\xff\xfe\x00\x81viewmodel\nviewmodel_fov "70"\n\xf0\x9f', 70),
    (b'viewmodel_fov "0.1"', 50),
    (b'viewmodel_fov "999999999"', 130),
    # Строки нет или число негодное - умолчание игры
    (b'', 54),
    (BINDS, 54),
    (b'// viewmodel_fov "70"\nviewmodel_fov_demo "70"\n', 54),
    (b'viewmodel_fov "nan"\nviewmodel_fov "inf"\nviewmodel_fov ""\nviewmodel_fov\n"70"', 54),
])
def test_reads_the_cvar_line_only(game, data, expected):
    assert game_fov(game(data)) == expected


def test_missing_or_unusable_file_means_the_game_default(tmp_path):
    assert game_fov(str(tmp_path)) == 54
    assert game_fov('') == 54
    assert game_fov('bad\0path') == 54
    (tmp_path / 'tf' / 'cfg' / 'config.cfg').mkdir(parents=True)
    assert game_fov(str(tmp_path)) == 54


@pytest.mark.parametrize('own, shown', [
    (0, 100), (None, 100), ('90', 100), (72, 72), (3, 50), (500, 130)])
def test_own_choice_wins_and_zero_means_as_in_the_game(monkeypatch, own, shown):
    monkeypatch.setattr(viewmodel_fov, 'game_fov', lambda root: 100)
    monkeypatch.setattr(AppConfig, 'get', staticmethod(
        lambda key, default=None: own if key == 'viewmodel_fov' else default))
    rig = viewmodel_fov.rig()
    assert (rig['fov'], rig['game_fov']) == (shown, 100)
    assert rig['forward'] == [0.0, 0.0, 1.0]


def test_slider_and_viewer_share_the_range():
    page = Path('frontend/mockup/index.html').read_text(encoding='utf-8')
    slider = re.search(r'id="fov" min="(\d+)" max="(\d+)"', page)
    viewer = Path('src/static/js/viewer_camera.js').read_text(encoding='utf-8')
    limits = [int(re.search(rf'{name}_VIEWMODEL_FOV = (\d+)', viewer)[1])
              for name in ('MIN', 'MAX')]
    ours = [viewmodel_fov.MIN_FOV, viewmodel_fov.MAX_FOV]
    assert ours == limits == [int(n) for n in slider.groups()]
