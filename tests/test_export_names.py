"""Мод с тем же именем в папке экспорта: когда спрашивать о замене"""

from types import SimpleNamespace

from PIL import Image

from src.app import export_names
from src.app.build_images import own_frames


def test_only_a_file_built_from_the_same_item_is_replaced_silently(tmp_path):
    folder, name = str(tmp_path), 'gun_mod.vpk'
    asked = {'confirm_overwrite': name}
    assert export_names.question(folder, name, 'gun') is None

    (tmp_path / name).write_bytes(b'old')
    assert export_names.question(folder, name, 'gun') == asked
    assert export_names.question(folder, name, 'gun', agreed=True) is None

    export_names.remember(folder, name, 'gun')
    assert export_names.question(folder, name, 'gun') is None
    assert export_names.question(folder, name, 'hat') == asked
    assert export_names.question(folder, name) == asked

    export_names.remember(folder, name)
    assert export_names.question(folder, name, 'gun') == asked
    assert export_names.question(folder, name) == asked


def test_size_estimate_counts_every_frame_of_own_pictures(tmp_path):
    def picture(name, frames):
        path = str(tmp_path / name)
        first, *rest = [Image.new('RGB', (4, 4), (i, 0, 0)) for i in range(frames)]
        first.save(path, save_all=bool(rest), append_images=rest)
        return path

    still, gif = picture('a.gif', 1), picture('b.gif', 5)
    preview = SimpleNamespace(textures=SimpleNamespace(textures={}),
                              part_textures={}, part_bases={})
    assert own_frames(preview) == 1

    preview.textures.textures = {'red': {'gun': still, 'scope': gif}, 'blu': {'gun': still}}
    assert own_frames(preview) == 1 + 5

    preview.part_textures = {'gun': {0: [{'path': gif}]}, 'scope': {0: []}}
    assert own_frames(preview) == 5 + 5
