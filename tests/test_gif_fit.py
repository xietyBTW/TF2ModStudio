"""Гифка под предел игры: сколько кадров читается, что уменьшается и когда спрашивать"""

import struct
from types import SimpleNamespace

import pytest
from PIL import Image

from src.app import gif_question
from src.app.build_images import BuildImages, own_frames
from src.services import gif_fit, texture_compose_service as compose
from src.services.texture_service import TextureService


def _gif(path, frames, size=(8, 8), delay=100):
    shots = [Image.new('RGB', size, (i % 256, i // 256 * 90, 40)) for i in range(frames)]
    shots[0].save(path, save_all=True, append_images=shots[1:], duration=delay, loop=0)
    return str(path)


@pytest.mark.parametrize('side, frames', [(4096, 3), (2048, 15), (1024, 63), (512, 255)])
def test_the_limit_is_the_one_the_game_was_seen_to_have(side, frames):
    """Числа сняты с игровой vtf2tga: столько кадров она читает, на один больше - нет"""
    assert gif_fit.max_frames((side, side)) == frames


def test_what_fits_is_left_alone():
    fit = gif_fit.fit([100, 300, 200], (64, 64), (2048, 2048))
    assert fit == gif_fit.Fit((2048, 2048), (0, 1, 2), (100, 300, 200))


def test_size_the_picture_never_had_goes_first():
    """Гифка 500x500 в текстуре 2048 растянута: 512 хватает, и все кадры целы"""
    fit = gif_fit.fit([50] * 100, (500, 500), (2048, 2048))
    assert fit.size == (512, 512)
    assert fit.picks == tuple(range(100))


def test_a_detailed_picture_keeps_its_size_while_the_motion_is_smooth():
    short = gif_fit.fit([50] * 20, (2048, 2048), (2048, 2048))          # секунда
    assert (short.size, len(short.picks)) == ((2048, 2048), 15)
    long = gif_fit.fit([50] * 100, (2048, 2048), (2048, 2048))          # пять секунд
    assert (long.size, len(long.picks)) == ((1024, 1024), 63)


def test_thinning_keeps_the_length_and_the_first_frame():
    delays = [40] * 90 + [2000]
    picks, even = gif_fit.thin(delays, 28)
    assert picks[0] == 0 and list(picks) == sorted(picks) and len(picks) == 28
    assert sum(even) == pytest.approx(sum(delays))
    # Последний кадр стоит две секунды из 5.6 - столько же кадров он и занимает
    assert picks.count(90) == 10


def test_fitting_twice_changes_nothing():
    """Склейку частей и грани неба прореживают до записи VTF, второй раз нельзя"""
    for native, count, delay in ((300, 200, 50), (2048, 200, 50), (2048, 40, 100), (1024, 900, 20)):
        once = gif_fit.fit([delay] * count, (native, native), (2048, 2048))
        again = gif_fit.fit(once.delays, once.size, (2048, 2048))
        assert (again.size, len(again.picks)) == (once.size, len(once.picks))


def test_the_written_file_is_one_the_game_reads(tmp_path):
    gif, out = _gif(tmp_path / 'a.gif', 40, delay=100), tmp_path / 'a.vtf'
    fps = TextureService.create_animated_vtf(gif, str(out), (2048, 2048), 'DXT1', [])
    head = out.read_bytes()[:26]
    width, height = struct.unpack('<2H', head[16:20])
    count = struct.unpack('<H', head[24:26])[0]
    assert count <= gif_fit.max_frames((width, height))
    assert count / fps == pytest.approx(4, rel=0.01)


def test_a_long_gif_on_a_part_is_kept_whole(tmp_path):
    """Кадров в моде столько, сколько игра прочитает в его размере, и
    последний из них - из конца гифки"""
    base = str(tmp_path / 'base.png')
    Image.new('RGBA', (300, 300), (0, 0, 0, 255)).save(base)
    gif = _gif(tmp_path / 'long.gif', 300, delay=40)
    square = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))
    layer = compose.Layer(polygons=[square], image=gif)
    images, plan = _images(image='full'), {'shown': (base, [layer], str(tmp_path / 'full.png'))}
    images.image = plan['shown'][2]
    for side, count in ((2048, 255), (512, 255), (256, 300)):
        sizes = gif_question.baked_sizes(images, plan, _request(side))
        assert sizes == {images.image: (side, side)}
        out = compose.compose(base, [layer], images.image, mod_size=sizes[images.image])
        with Image.open(out) as whole:
            assert whole.n_frames == count
            whole.seek(count - 1)
            # Кадр 298 или 299: красный растёт на единицу за кадр и идёт по кругу
            assert whole.convert('RGB').getpixel((200, 250))[0] in (298 % 256, 299 % 256)
        asked = gif_question.for_build(images, plan, _request(side))
        assert [a['to_frames'] for a in asked] == ([255] if count == 255 else [])


def test_a_long_gif_on_a_part_moves_smoothly_on_the_model(tmp_path):
    base = str(tmp_path / 'base.png')
    # Альфа игровой текстуры - маска блика: почти нулевая, а цвет под ней виден
    Image.new('RGBA', (1024, 1024), (120, 60, 30, 1)).save(base)
    layer = compose.Layer(polygons=[((0.0, 0.0), (1.0, 0.0), (1.0, 1.0))],
                          image=_gif(tmp_path / 'long.gif', 70, delay=40))
    frames, fps = compose.export_composite_frames(base, [layer], str(tmp_path / 'out'))
    assert (len(frames), fps) == (70, 25)
    with Image.open(frames[0]) as frame:
        assert frame.size == (512, 512)
        assert frame.getpixel((100, 100)) == (120, 60, 30, 1)


def _images(**over):
    return BuildImages(**{'image': None, 'extra': {}, 'blu': {}, 'decor': [], 'baked': {},
                          'parts': [], 'styles': None, **over})


def _request(side, own=None):
    return SimpleNamespace(size=(side, side),
                           vtf_for=lambda card: ((own or {}).get(card, side), 'DXT5', [], {}))


def test_the_build_asks_only_about_gifs_the_game_will_not_read(tmp_path):
    gif = _gif(tmp_path / 'fire.gif', 20)
    still = str(tmp_path / 'still.png')
    Image.new('RGB', (8, 8)).save(still)
    images = _images(image=gif, extra={'scope': still}, blu={'gun_blue': gif})
    asked = gif_question.for_build(images, {}, _request(2048))
    assert asked == [{'name': 'fire.gif', 'frames': 20, 'size': [2048, 2048],
                      'to_frames': 20, 'to_size': [1024, 1024]}]
    assert gif_question.for_build(images, {}, _request(1024)) == []
    # У карточки может быть своё разрешение
    assert gif_question.for_build(images, {}, _request(2048, {'': 512, 'gun_blue': 512})) == []


def test_the_build_asks_about_a_gif_on_a_part_before_it_is_baked(tmp_path):
    base = str(tmp_path / 'base.png')
    Image.new('RGBA', (2048, 2048)).save(base)
    layer = compose.Layer(polygons=[((0, 0), (1, 0), (1, 1))], image=_gif(tmp_path / 'l.gif', 80))
    plan = {'preview.png': (base, [layer], 'full.png')}
    asked = gif_question.for_build(_images(extra={'gun': 'full.png'}), plan, _request(2048))
    assert [(a['name'], a['frames'], a['to_size'], a['to_frames']) for a in asked] == \
        [('l.gif', 80, [512, 512], 80)]


def test_the_sky_panorama_is_measured_by_its_face(tmp_path):
    pano = _gif(tmp_path / 'sky.gif', 20, size=(64, 32))
    images = _images(sky={'equirect': pano, 'face_overrides': {}})
    assert [a['to_size'] for a in gif_question.for_build(images, {}, _request(2048))] == [[1024, 1024]]


def _vtf(path, side, frames):
    path.write_bytes(b'VTF\0' + bytes(12) + side.to_bytes(2, 'little') * 2 + bytes(4)
                     + frames.to_bytes(2, 'little') + bytes(40))
    return str(path)


def test_the_build_warns_about_a_ready_vtf_by_its_own_size(tmp_path):
    long = _vtf(tmp_path / 'long.VTF', 2048, 16)
    images = _images(image=long, extra={'ok': _vtf(tmp_path / 'ok.vtf', 2048, 15), 'png': 'a.png'},
                     blu={'gun_blue': long}, sky={'face_overrides': {'up': _vtf(tmp_path / 'up.vtf', 1024, 64)}})
    assert gif_question.long_vtfs(images) == [
        {'name': 'long.VTF', 'frames': 16, 'size': [2048, 2048], 'limit': 15},
        {'name': 'up.vtf', 'frames': 64, 'size': [1024, 1024], 'limit': 63}]
    assert gif_question.for_build(_images(image=long), {}, _request(2048)) == []


def test_a_still_or_broken_vtf_is_not_called_long(tmp_path):
    broken = tmp_path / 'broken.vtf'
    broken.write_bytes(b'nope')
    images = _images(image=_vtf(tmp_path / 'still.vtf', 8192, 1),
                     extra={'a': str(broken), 'b': str(tmp_path / 'gone.vtf')})
    assert gif_question.long_vtfs(images) == []


def test_the_size_estimate_counts_what_will_be_built(tmp_path):
    preview = SimpleNamespace(textures=SimpleNamespace(textures={'red': {'gun': _gif(tmp_path / 'a.gif', 20)}}),
                              part_textures={}, part_bases={})
    assert own_frames(preview, 512) == 20
    assert own_frames(preview, 2048) == 20 / 4
    assert own_frames(preview, 512, 0.75) == 15
    # Длинная гифка на части: на карточке один кадр, в мод идёт 255
    base = str(tmp_path / 'base.png')
    Image.new('RGB', (300, 300)).save(base)
    parts = SimpleNamespace(textures=SimpleNamespace(textures={'red': {'gun': base}}), part_bases={'gun': base},
                            part_textures={'gun': {0: [{'path': _gif(tmp_path / 'l.gif', 300)}]}})
    assert own_frames(parts, 512) == 255
    assert own_frames(parts, 2048) == 255 / 16
