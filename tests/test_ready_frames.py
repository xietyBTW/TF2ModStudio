"""Готовый многокадровый VTF: материал мода крутит его, как и гифку"""

from src.services.texture_build import ready_frames
from src.services.texture_service import TextureService

VMT = '"VertexLitGeneric"\r\n{\r\n\t"$basetexture" "models/w/gun"\r\n%s}\r\n'


def vtf(frames):
    return b'VTF\0' + bytes(20) + frames.to_bytes(2, 'little') + bytes(40)


def built(tmp_path, frames, extra='', only=None):
    folder = tmp_path / 'models' / 'w'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'gun.vtf').write_bytes(vtf(frames))
    (folder / 'gun.vmt').write_bytes((VMT % extra).encode())
    ready_frames.animate(tmp_path, only)
    return (folder / 'gun.vmt').read_bytes().decode()


def test_many_frames_get_the_proxy_and_one_frame_does_not(tmp_path):
    text = built(tmp_path, 6)
    assert text.count('"AnimatedTexture"') == 1 and '"$frame" "0"' in text
    assert f'"animatedtextureframerate" "{ready_frames.FPS}"' in text
    assert built(tmp_path, 1) == VMT % ''


def test_material_that_already_picks_the_frame_is_left_alone(tmp_path):
    own = ('\t"$frame" "0"\r\n\t"Proxies"\r\n\t{\r\n\t\t"AnimatedTexture"\r\n\t\t{\r\n'
           '\t\t\t"animatedtexturevar" "$basetexture"\r\n\t\t\t"animatedtextureframenumvar" "$frame"\r\n'
           '\t\t\t"animatedtextureframerate" "30"\r\n\t\t}\r\n\t}\r\n')
    for extra in (own, '\t"$frame" "3"\r\n'):
        assert built(tmp_path, 6, extra) == VMT % extra


def test_textures_of_the_mod_author_are_not_touched(tmp_path):
    assert built(tmp_path, 6, only=[]) == VMT % ''
    assert 'AnimatedTexture' in built(tmp_path, 6, only=[tmp_path / 'models/w/gun.vtf'])


def test_ready_vtf_is_copied_not_redrawn(tmp_path):
    src, out = tmp_path / 'mine.VTF', tmp_path / 'out.vtf'
    src.write_bytes(vtf(6))
    assert TextureService.render_image_to_vtf(
        str(src), tmp_path, out, tmp_path / 'out.png', 'out', (64, 64), 'DXT1', []) == (None, False)
    assert out.read_bytes() == src.read_bytes()


def test_animated_ice_statue_brings_the_game_vmt(tmp_path, monkeypatch):
    """Игровой VMT льда листает лишь $detail: гифка стояла на первом кадре"""
    from types import SimpleNamespace
    from src.services import build_service
    game = tmp_path / 'game.vmt'
    game.write_text('"VertexlitGeneric"\n{\n\t"$basetexture" "models/player/shared/ice_player"\n\t"Proxies"\n\t{\n'
                    '\t\t"invis"\n\t\t{\n\t\t}\n\t}\n}\n', encoding='utf-8')
    monkeypatch.setattr(build_service.TF2Paths, 'resolve', lambda root: ('', '', ''))
    monkeypatch.setattr(build_service.TF2Paths, 'resolve_textures_vpk', lambda root: '')
    monkeypatch.setattr(build_service, 'extract_original_vmt', lambda *a: str(game))
    src = tmp_path / 'mine.vtf'

    def vmt_of(count):
        root = tmp_path / str(count)
        src.write_bytes(vtf(count))
        ctx = SimpleNamespace(vpkroot_dir=root, decompile_dir=tmp_path)
        assert build_service.BuildService.build_special_mode_vpk(
            ctx, 'death_ice', '', (8, 8), 'DXT5', [], custom_vtf_path=str(src), tf2_root_dir='x')[0]
        return next(root.rglob('*.vmt'), None)

    assert vmt_of(1) is None
    text = vmt_of(6).read_text(encoding='utf-8')
    assert '"invis"' in text and text.count('"AnimatedTexture"') == 1
