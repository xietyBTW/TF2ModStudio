"""Перчатка, снятая с руки, которая и в игре голая: рука вокруг неё остаётся прежней"""

from dataclasses import replace

import numpy as np
import pytest
from PIL import Image

from src.services.arm_bare import arm, hand, peel
from src.services.arm_bare.mesh import Mesh, normals
from src.services.arm_wear import build, materials
from src.services.game_vpk_reader import GameVpkReader
from tests.test_arm_bare_classes import _body
from tests.test_arm_wear import _tube

_START, _STOP = 15.0, 26.0                      # перчатка вдоль руки: запястье на 20, пальцы от 26
_THICK, _HAND = 2.5, 1.8                        # её радиус и радиус кисти под ней, сама рука 2.0
_SKIN, _GLOVE, _DONOR = (200, 150, 120, 60), (40, 40, 200, 10), (150, 100, 80, 255)


def _gloved(path):
    """Рука одной сеткой, у перчатки своя половина картинки"""
    body = _body(path, (2.0, 0.0, 30.0, "hands"))
    position = body.position.copy()
    inside = (position[:, 0] > _START) & (position[:, 0] < _STOP)
    position[inside, 1:] *= _THICK / 2.0
    middle = position.reshape(-1, 3, 3)[..., 0].mean(1)
    glove = (middle > _START) & (middle < _STOP)
    across = 0.05 + 0.4 * (np.arctan2(position[:, 2], position[:, 1]) + np.pi) / (2 * np.pi)
    uv = np.column_stack([position[:, 0] / 30, across + 0.5 * np.repeat(glove, 3)])
    return replace(body, position=position, uv=uv, origin=glove.astype(int))


def _pattern(_glove):
    position, _normal = _tube(_HAND, _START - 2, 30.0, rings=31)
    spot, back = np.unique(position.round(4), axis=0, return_inverse=True)
    tri = back.reshape(-1, 3)
    return Mesh(spot, normals(spot, tri), tri, np.full((len(tri), 3, 2), 0.5), (), np.zeros((len(spot), 0)))


def _vmt(root, folder, name, base):
    path = root / "materials" / folder / f"{name}.vmt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'"VertexLitGeneric"\n{{\n\t"$basetexture" "{base}"\n}}\n', encoding="utf-8")


def _heavy(root):
    """Мод рук пулемётчика: кисть - служебный материал с картинкой предплечья"""
    for name in ("hands", "hands_sheen"):
        _vmt(root, "console/1a2b/models/player/heavy", name, "console/1a2b/models/player/heavy/hands")
    _vmt(root, "models/player/heavy", "hands", "console/1a2b/models/player/heavy/hands")
    _vmt(root, "models/player/heavy", "hands_sheen", "models/player/heavy/hands")
    qc = root / "arms.qc"
    qc.write_text('$cdmaterials "console\\1a2b\\models\\player\\heavy\\"\n', encoding="utf-8")
    return build._hands(GameVpkReader.over([materials.Folder(root)]), str(qc), "console\\1a2b")


def test_own_picture_reaches_the_hand_that_shares_it(tmp_path):
    look, png = _heavy(tmp_path), tmp_path / "own.png"
    assert look.key("hands_sheen") == look.key("hands") == "console/1a2b/models/player/heavy/hands"
    Image.new("RGBA", (4, 4), (0, 200, 0, 255)).save(png)
    assert materials._own(look, {"hands": str(png)}, "hands_sheen").getpixel((0, 0)) == (0, 200, 0, 255)
    assert materials._own(look, {"other": str(png)}, "hands_sheen") is None


@pytest.mark.parametrize("bypass", ["", "console\\1a2b\\", "vgui\\replay\\thumbnails\\1a2b\\"])
def test_arms_find_the_game_picture_with_any_bypass(tmp_path, bypass):
    qc = tmp_path / "arms.qc"
    qc.write_text(f'$cdmaterials "{bypass}models\\player\\heavy\\"\n', encoding="utf-8")
    assert materials.folders(str(qc)) == ["models/player/heavy"]


def test_both_teams_keep_their_picture(peeled, monkeypatch):
    printed, painted = peeled[2], []
    monkeypatch.setattr(peel.Print, "_painted", lambda _self, own, _donor: painted.append(own[0, 0, 0]) or own)
    for tone in (1, 2, 1, 2, 3, 2):
        printed.picture(np.full((2, 2, 4), tone, np.float32), np.zeros((2, 2, 4)))
    assert painted == [1, 2, 3]


@pytest.fixture
def peeled(tmp_path):
    body = _gloved(tmp_path / "arm.smd")
    before = replace(body, position=body.position.copy())
    printed = peel.peel(body, lambda at: np.ones(len(at.material), bool), lambda at: at.origin == 0,
                        arm.line(hand.rest(body.joints, "l")), _pattern, "skin")
    return before, body, printed


def test_only_the_glove_leaves_the_arm(peeled):
    before, body, printed = peeled
    x, far = body.position[:, 0], np.linalg.norm(body.position[:, 1:], axis=1)
    away = (x < _START - peel._BAND - 1) | (x > _STOP + peel._FINGER)
    assert far[away] == pytest.approx(2.0, abs=0.05)
    # Длинные рёбра делятся, но игровые вершины остаются на месте
    now, was = ({tuple(p) for p in b.position[(b.position[:, 0] < 10) | (b.position[:, 0] > _STOP + 1)].round(3).tolist()}
                for b in (body, before))
    assert was and was <= now
    palm, wrist = (x > 22) & (x < 25), (x > 13) & (x < 21)
    assert far[palm] == pytest.approx(_HAND, abs=0.08)
    assert far[wrist].min() > _HAND - 0.08 and far[wrist].max() < 2.05
    assert printed.hand == "hands" and set(body.material) == {"hands", "skin"}
    middle = body.position.reshape(-1, 3, 3)[..., 0].mean(1)
    named = np.array(body.material)
    assert (named[(middle > _START) & (middle < _STOP)] == "skin").all() and (named[middle < 8] == "hands").all()
    assert [sum(w for _b, w in own) for own in body.links] == pytest.approx([1.0] * len(body.links))


def test_picture_changes_only_where_the_glove_was(peeled):
    _before, _body_, printed = peeled
    own = np.zeros((128, 128, 4), np.float32) + _SKIN
    own[:64] = _GLOVE                           # верх картинки - половина v больше 0.5
    out = printed.picture(own, np.zeros((16, 16, 4), np.float32) + _DONOR)
    column = int((_START + _STOP) / 60 * 128)
    # Кожа та же, что вокруг: тон и блеск берутся у руки, а не у образца
    assert out[10:55, column] == pytest.approx(np.tile(np.float32(_SKIN), (45, 1)), abs=3)
    assert (out[70:120, :20] == own[70:120, :20]).all() and (out[10:55, :48] == own[10:55, :48]).all()
