"""Кадры анимированной игровой текстуры рядом с её картинкой"""

from unittest import mock

from src.services import texture_frames, vmt_parse, vmt_render

LIGHTS = '''"VertexLitGeneric"
{
\t"$basetexture" "models/w/lights"
\t"Proxies"
\t{
\t\t"AnimatedTexture" { "animatedtexturevar" "$detail" "animatedtextureframerate" 30 }
\t\t"AnimatedTexture" { "animatedtexturevar" "$basetexture" "animatedtextureframerate" 1 }
\t\t"TextureScroll" { "texturescrollvar" "$basetexturetransform" "texturescrollrate" "-.5" "texturescrollangle" "90" }
\t}
}
'''
TWO_FRAMES = b'VTF\0' + bytes(20) + (2).to_bytes(2, 'little') + bytes(10)


def test_frames_travel_with_the_picture(tmp_path):
    png = str(tmp_path / 'a.png')
    frames = [str(tmp_path / f'a_{i}.png') for i in range(2)]
    with mock.patch('src.services.vtf_preview_service.vtf_bytes_to_frame_pngs',
                    return_value=frames):
        texture_frames.keep(png, TWO_FRAMES, 1.0)
    assert texture_frames.of(png) == {'still': png, 'frames': frames, 'fps': 1.0}
    assert texture_frames.for_pictures({'m': png, 'n': str(tmp_path / 'b.png')}) == {
        'm': texture_frames.of(png)}


def test_without_a_proxy_the_texture_stands_still(tmp_path):
    png = str(tmp_path / 'a.png')
    texture_frames.keep(png, TWO_FRAMES, None)
    texture_frames.keep(png, b'VTF\0' + bytes(30), 5.0)        # кадр один
    assert texture_frames.of(png) is None


def test_broken_side_file_is_a_still_picture(tmp_path):
    (tmp_path / 'a.png.frames.json').write_text('{', encoding='utf-8')
    assert texture_frames.of(str(tmp_path / 'a.png')) is None


def test_speed_and_scroll_come_from_the_base_texture_proxies():
    doc = vmt_parse.parse(LIGHTS)
    assert vmt_parse.basetexture_fps(doc) == 1.0
    assert vmt_parse.basetexture_scroll(doc) == (-0.5, 90.0)
    assert vmt_render.from_doc(doc).as_dict()['scroll'] == [-0.5, 90.0]


def test_detail_alone_is_not_an_animation():
    doc = vmt_parse.parse('"A" { "Proxies" { "AnimatedTexture" '
                          '{ "animatedtexturevar" "$detail" "animatedtextureframerate" 30 } } }')
    assert vmt_parse.basetexture_fps(doc) is None
    assert 'scroll' not in vmt_render.from_doc(doc).as_dict()


# Линза Гипноглаза (sum20_spectre_cles_style2_1.vmt): крутится не кадрами,
# а поворотом текстуры
HYPNO_LENS = '''"VertexLitGeneric"
{
\t"$angle" "0.000000"
\t"$translate" "[0.0 0.0]"
\t"$center" "[0.5 0.5]"
\t"proxies"
\t{
\t\t"LinearRamp" { "rate" "-360" "initialValue" "0.000000" "resultVar" "$angle" }
\t\t"TextureTransform" { "translateVar" "$translate" "rotateVar" "$angle"
\t\t\t"centerVar" "$center" "resultVar" "$basetexturetransform" }
\t}
}
'''


def test_spin_comes_from_texture_transform_and_its_ramp():
    doc = vmt_parse.parse(HYPNO_LENS)
    assert vmt_parse.basetexture_spin(doc) == (-360.0, 0.0, 0.5, 0.5)
    assert vmt_render.from_doc(doc).as_dict()['spin'] == [-360.0, 0.0, 0.5, 0.5]


def test_transform_without_ramp_does_not_spin():
    doc = vmt_parse.parse(HYPNO_LENS.replace('"resultVar" "$angle"', '"resultVar" "$other"'))
    assert vmt_parse.basetexture_spin(doc) is None
    assert 'spin' not in vmt_render.from_doc(doc).as_dict()
