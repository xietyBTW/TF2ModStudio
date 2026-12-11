import numpy as np
import pytest

from src.services import dxt_fast
from src.services.vtflib_wrapper import VTFImageFormat, VTFLib


def _frame(seed: int, w: int = 64, h: int = 64) -> bytes:
    y, x = np.mgrid[0:h, 0:w]
    img = np.stack([x * 4, y * 4, (x + y + seed * 40) % 256, np.full_like(x, 200)], -1)
    return img.astype(np.uint8).tobytes()


def test_block_sizes():
    assert len(dxt_fast.compress(_frame(0), 64, 64, VTFImageFormat.DXT1)) == 64 * 64 // 2
    assert len(dxt_fast.compress(_frame(0), 64, 64, VTFImageFormat.DXT5)) == 64 * 64
    # Неполные блоки по краю: 6x6 - это четыре блока
    assert len(dxt_fast.compress(_frame(0, 6, 6), 6, 6, VTFImageFormat.DXT1)) == 4 * 8


def test_other_formats_stay_with_vtflib(monkeypatch):
    assert dxt_fast.compress(_frame(0), 64, 64, VTFImageFormat.DXT1_ONEBITALPHA) is None
    monkeypatch.setattr(dxt_fast, 'ispc_texcomp', None)
    assert dxt_fast.compress(_frame(0), 64, 64, VTFImageFormat.DXT5) is None


@pytest.mark.parametrize('fast', [True, False])
def test_animated_vtf_frames_survive(tmp_path, monkeypatch, fast):
    from srctools.vtf import VTF

    calls = []
    real = dxt_fast.compress

    def spy(*args):
        calls.append(args[3])
        return real(*args) if fast else None
    monkeypatch.setattr(dxt_fast, 'compress', spy)
    frames = [_frame(0), _frame(1)]
    out = tmp_path / 'anim.vtf'
    try:
        VTFLib.create_animated_vtf(frames, 64, 64, VTFImageFormat.DXT5, 0, str(out))
    except OSError as exc:
        pytest.skip(f'нет VTFLib: {exc}')
    assert calls == [VTFImageFormat.DXT5] * 2

    with open(out, 'rb') as f:
        vtf = VTF.read(f)
        for i, raw in enumerate(frames):
            got = np.asarray(vtf.get(frame=i).to_PIL().convert('RGBA'), np.float64)
            ref = np.frombuffer(raw, np.uint8).reshape(64, 64, 4)
            mse = np.mean((got - ref) ** 2)
            assert 10 * np.log10(255 ** 2 / mse) > 30, f'кадр {i}'
