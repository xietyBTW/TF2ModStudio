"""Косметика на руках от первого лица: посадка, чистка, материалы, список в работе"""

import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from src.services import item_paint
from src.services.arm_wear import arms, build, catalog, fit, garment, materials, model, surface, tuck
from src.shared.skin_rows import blue_row

_BONES = [("bip_upperarm_l", -1, 0.0), ("bip_lowerarm_l", 0, 10.0), ("bip_hand_l", 1, 10.0),
          ("Wrist_Control", 1, 5.0)]
_FOREARM, _HAND, _TWIST = 1, 2, 3


def _tube(radius, start, end, rings=9, sides=16):
    """Труба вдоль X: углы треугольников и нормали наружу"""
    x = np.linspace(start, end, rings)
    turn = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    out = np.stack([np.zeros(sides), np.cos(turn), np.sin(turn)], 1)
    corners, normals = [], []
    for i in range(rings - 1):
        for s in range(sides):
            n = (s + 1) % sides
            for ring, side in ((i, s), (i + 1, n), (i + 1, s), (i, s), (i, n), (i + 1, n)):
                corners.append(out[side] * radius + [x[ring], 0, 0])
                normals.append(out[side])
    return np.array(corners), np.array(normals)


def _owner(x):
    return 0 if x < 10 else 1 if x < 20 else 2


def _arm(path, *tubes):
    """SMD руки: плечо, предплечье и кисть вдоль X, 0..30. `tubes` - её детали:
    радиус, начало, конец, материал, кость по месту"""
    lines = ["version 1", "nodes", *(f'  {i} "{n}" {p}' for i, (n, p, _x) in enumerate(_BONES)), "end",
             "skeleton", "time 0", *(f"  {i} {x} 0 0 0 0 0" for i, (_n, _p, x) in enumerate(_BONES)), "end",
             "triangles"]
    for radius, start, end, material, owner in tubes or [(2.0, 0.0, 30.0, "hands", _owner)]:
        position, normal = _tube(radius, start, end, rings=31)
        for c in range(0, len(position), 3):
            lines.append(material)
            lines += [arms.row(position[k], normal[k], (0, 0), [(owner(position[k][0]), 1.0)])
                      for k in range(c, c + 3)]
    path.write_text("\n".join([*lines, "end", ""]), encoding="utf-8")
    return arms.read(str(path))


def _garment(radius, start, end, names=None, owner=_owner):
    position, normal = _tube(radius, start, end)
    bones = tuple(garment.Bone(n, p, np.block([[np.eye(3), np.array([[10.0 * i], [0], [0]])],
                                               [np.zeros((1, 3)), 1]]), True)
                  for i, (n, p) in enumerate(names or [(n, p) for n, p, _x in _BONES[:3]]))
    bone = np.zeros((len(position), 3), int)
    bone[:, 0] = [owner(x) for x in position[:, 0]] if names is None else 0
    weight = np.tile([1.0, 0, 0], (len(position), 1))
    return garment.Garment(bones, position, normal, position[:, :2], bone, weight,
                           np.zeros(len(position) // 3, int), ("coat",), ("models/x/",),
                           (("coat",), ("coat_blue",)), {"coat": "coat", "coat_blue": "coat_blue"})


# Описание вещи

def test_wear_from_disk_is_checked():
    good = model.from_dict({"model": "models\\player\\Items\\coat.MDL", "row": 999, "name": "Coat",
                            "paint": ["#AABBCC"], "visible": 0})
    assert good.model == "models/player/items/coat.mdl" and good.row == 64
    assert good.paint == ("#aabbcc", "#aabbcc") and good.visible
    assert model.from_dict(good.to_dict()) == good
    for bad in ("models/../../secret.mdl", "coat.mdl", "models/a/b.vmt", "", None):
        assert model.from_dict({"model": bad}) is None
    assert model.shown([{**good.to_dict(), "visible": False}, "мусор", good.to_dict()]) == [good]


# Геометрия

def test_along_matches_a_plain_ray_test():
    rng = np.random.default_rng(3)
    tri = rng.uniform(-3, 3, (60, 3, 3))
    face = surface.unit(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
    point, normal = rng.uniform(-3, 3, (80, 3)), surface.unit(rng.normal(size=(80, 3)))
    got = surface.along(point, normal, tri, np.repeat(face[:, None], 3, 1), 1.0, 3.0)
    for i in range(len(point)):
        best = np.inf
        for t in range(len(tri)):
            if normal[i] @ face[t] <= 0.2:
                continue
            u, v, h = np.linalg.solve(np.column_stack([tri[t, 1] - tri[t, 0], tri[t, 2] - tri[t, 0], -normal[i]]),
                                      point[i] - tri[t, 0])
            if u >= -0.01 and v >= -0.01 and u + v <= 1.01 and -1.0 < h < 3.0:
                best = min(best, h)
        assert got.height[i] == pytest.approx(best)
    hit = np.isfinite(got.height)
    assert hit.any()
    where = np.einsum("nk,nkc->nc", got.where[hit], tri[got.triangle[hit]])
    assert np.abs(where - (point + normal * got.height[:, None].clip(-9, 9))[hit]).max() < 0.2


def test_nearest_matches_pairwise_distances():
    rng = np.random.default_rng(1)
    points, cloud = rng.normal(size=(50, 3)) + 100, rng.normal(size=(40, 3)) + 100
    rows, gaps = surface.nearest(points, cloud, 3)
    full = np.linalg.norm(points[:, None] - cloud[None], axis=2)
    assert np.sort(gaps, 1) == pytest.approx(np.sort(full, 1)[:, :3])
    assert np.take_along_axis(full, rows, 1) == pytest.approx(gaps)


def test_split_edges_leave_no_cracks(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    before = len(body.rows)
    body.refine(lambda a, b: (np.abs((a[:, 0] + b[:, 0]) / 2 - 15) < 3) & (np.linalg.norm(a - b, axis=1) > 0.6))
    assert len(body.rows) > before
    tri = body.position.round(4).reshape(-1, 3, 3)
    edges = {}
    for t in tri:
        for k in range(3):
            edge = frozenset(map(tuple, (t[k], t[(k + 1) % 3])))
            edges[edge] = edges.get(edge, 0) + 1
    # Одиночные рёбра бывают только на двух открытых концах трубы
    assert all(all(p[0] in (0.0, 30.0) for p in edge) for edge, n in edges.items() if n == 1)


def test_untouched_arm_is_written_back_as_it_was(tmp_path):
    path = tmp_path / "arm.smd"
    body = _arm(path)
    was = path.read_text(encoding="utf-8")
    arms.write(body, np.ones(len(body.material), bool))
    assert path.read_text(encoding="utf-8").split() == was.split()


# Посадка и чистка

def test_sleeve_hides_the_arm_and_leaves_the_rest(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 5, 18))
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    x = body.position.reshape(-1, 3, 3)[:, :, 0]
    assert not keep[((x > 7) & (x < 16)).all(1)].any()
    assert keep[(x > 18.5).all(1)].all() and keep[(x < 4.5).all(1)].all()
    left = body.position.reshape(-1, 3, 3)[keep].reshape(-1, 3)
    covered = (left[:, 0] > 5.1) & (left[:, 0] < 17.9)
    # У кромки рука остаётся, но уходит под ткань радиуса 2,3
    assert covered.any() and np.linalg.norm(left[covered][:, 1:], axis=1).max() < 2.3


def test_strap_does_not_cut_the_arm_between_straps(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    skin = fit.Skin(_garment(2.0, 0, 30), [body])
    for start in (12.0, 16.0):
        tuck.refine(body, skin.seat(_garment(2.3, start, start + 1.5)))
    keep = np.ones(len(body.material), bool)
    for start in (12.0, 16.0):
        keep &= tuck.tuck(body, skin.seat(_garment(2.3, start, start + 1.5)))
    x = body.position.reshape(-1, 3, 3)[:, :, 0]
    assert keep[((x > 13.6) & (x < 15.9)).all(1)].all()


def test_flared_cuff_rides_on_the_forearm(tmp_path):
    """Раструб висит над кистью, но в игре едет за предплечьем и на сгибе её
    не трогает"""
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(3.8, 14, 23, owner=lambda x: _FOREARM))
    assert all(own == [(_FOREARM, 1.0)] for own in piece.links)
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    hand = (body.position.reshape(-1, 3, 3)[:, :, 0] > 21.5).all(1)
    assert keep[hand].all()
    assert all(body.links[c] == [(_HAND, 1.0)] for c in np.flatnonzero(np.repeat(hand, 3)))


def test_hand_sticking_out_of_the_cuff_is_hidden_anyway(tmp_path):
    """Рукав подрывника гнётся с кистью и шире нарукавника самурая"""
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "sleeve", lambda x: _HAND))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.0, 5, 18, owner=lambda x: _FOREARM))
    piece.position = piece.position * [1, 0.85, 0.85]
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    x = body.position.reshape(-1, 3, 3)[:, :, 0]
    assert not keep[((x > 7) & (x < 16)).all(1)].any()


def test_native_sleeve_much_thicker_than_the_cloth_is_hidden_behind_the_elbow(tmp_path):
    body = _arm(tmp_path / "arm.smd", (4.0, 0.0, 30.0, "sleeve", _owner))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.2, 0, 18))
    tuck.refine(body, piece)
    x = body.position.reshape(-1, 3, 3)[tuck.tuck(body, piece)][:, :, 0]
    assert not (x < 8).all(1).any()


def test_hand_in_a_tight_cuff_bends_with_it(tmp_path):
    """У хэви манжета уже перчатки: своими весами перчатка рвала её на сгибе"""
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.1, 14, 23, owner=lambda x: _FOREARM))
    tuck.refine(body, piece)
    keep = np.repeat(tuck.tuck(body, piece), 3)
    at = np.flatnonzero(keep & (body.position[:, 0] > 21) & (body.position[:, 0] < 22.5))
    assert len(at) and all(body.links[c] == [(_FOREARM, 1.0)] for c in at)


def _bent(cloth, turn=0.6):
    """Та же рука персонажа, согнутая в локте"""
    c, s = np.cos(turn), np.sin(turn)
    spin = np.eye(4)
    spin[:3, :3] = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
    spin[:3, 3] = [10 - 10 * c, -10 * s, 0]
    upper = cloth.position[:, 0] < 10
    position, normal = cloth.position.copy(), cloth.normal.copy()
    position[upper] = position[upper] @ spin[:3, :3].T + spin[:3, 3]
    normal[upper] = normal[upper] @ spin[:3, :3].T
    shoulder = replace(cloth.bones[0], world=spin @ cloth.bones[0].world)
    return replace(cloth, bones=(shoulder, *cloth.bones[1:]), position=position, normal=normal)


def test_sleeve_goes_along_the_arm_and_keeps_its_size(tmp_path):
    """Рука скаута прямая, целиком на предплечье и толще, чем у персонажа"""
    body = _arm(tmp_path / "arm.smd", (2.5, 0.0, 30.0, "hands", lambda x: _FOREARM if x < 20 else _HAND))
    piece = fit.Skin(_bent(_garment(2.0, 0, 30)), [body]).seat(_bent(_garment(2.1, 2, 18)))
    away = np.abs(piece.position[:, 0] - 10) > 2.5
    assert np.linalg.norm(piece.position[away][:, 1:], axis=1) == pytest.approx(2.1, abs=0.15)
    assert piece.position[:, 0].min() == pytest.approx(2, abs=0.5)
    assert all(own == [(_FOREARM, 1.0)] for own in piece.links)


@pytest.mark.parametrize("shoulder", (4.0, -4.0))
def test_sleeve_cut_off_the_body_ends_with_the_arm(tmp_path, shoulder):
    """Дальше рукав держит туловище, а у модели рук его нет"""
    body = _arm(tmp_path / "arm.smd")
    coat = _garment(2.3, -10, 18)
    coat.bone[coat.position[:, 0] < shoulder, 0] = 3
    coat = replace(coat, bones=(*coat.bones, garment.Bone("bip_spine_3", -1, np.eye(4), True)))
    x = fit.Skin(_garment(2.0, 0, 30), [body]).seat(coat).position[:, 0]
    assert x.min() == pytest.approx(0, abs=0.5)
    # Край ровный: после него сразу следующее кольцо ткани
    assert np.isclose(x, x.min()).sum() >= 16 and x[x > x.min() + 0.01].min() > x.min() + 0.4


def test_arm_stays_longer_under_cloth_that_hangs_high(tmp_path):
    """Под свитер инженера видно сбоку, под облегающий рукав нет"""
    left = []
    for radius in (2.2, 3.0):
        body = _arm(tmp_path / "arm.smd")
        piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(radius, 2, 18))
        tuck.refine(body, piece)
        x = body.position.reshape(-1, 3, 3)[tuck.tuck(body, piece)][:, :, 0]
        left.append(x[(x < 18).all(1)].min(1)[(x[(x < 18).all(1)] > 10).all(1)].min())
    assert left[0] - left[1] > 1


def test_cloth_follows_the_sleeve_and_not_the_skin_below(tmp_path):
    """Кожа под рукавом шпиона крутится своей костью, и ткань её рвалась"""
    body = _arm(tmp_path / "arm.smd", (1.5, 8.0, 20.0, "hands", lambda x: _TWIST), (2.0, 0.0, 19.0, "sleeve", _owner),
                (1.5, 20.0, 30.0, "hands", lambda x: _HAND))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 11, 19.5))
    assert not any(b == _TWIST for own in piece.links for b, _w in own)


def _gloved(path):
    """Рука инженера: перчатка с раструбом поверх кожи. И такой же персонаж"""
    body = _arm(path, (1.5, 0.0, 19.0, "skin", _owner), (2.5, 14.0, 30.0, "glove", lambda x: max(_owner(x), _FOREARM)))
    skin, glove = _garment(1.5, 0, 19), _garment(2.5, 14, 30)
    player = replace(skin, **{name: np.concatenate([getattr(skin, name), getattr(glove, name)])
                              for name in ("position", "normal", "uv", "bone", "weight", "material")})
    return body, fit.Skin(player, [body])


def test_sleeve_goes_inside_the_glove(tmp_path):
    body, skin = _gloved(tmp_path / "arm.smd")
    piece = skin.seat(_garment(2.0, 5, 22))
    assert len(piece.over) == 1
    assert piece.position[:, 0].max() < 17                      # внутри перчатки ткани нет
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    glove = np.array([m == "glove" for m in body.material])
    at = body.position[np.repeat(glove, 3)]
    assert keep[glove].all() and np.linalg.norm(at[:, 1:], axis=1).min() > 2.4
    assert not keep[~glove & (np.abs(body.position.reshape(-1, 3, 3)[:, :, 0] - 10) < 3).all(1)].any()


def test_ring_sunk_in_a_rough_finger_stays_on(tmp_path):
    """Обручальное кольцо на персонаже наполовину в пальце"""
    _body, skin = _gloved(tmp_path / "arm.smd")
    piece = skin.seat(_garment(2.4, 25, 26))
    assert piece is not None and piece.over == []


def test_rocket_in_the_arm_mesh_is_not_an_arm(tmp_path):
    body = _arm(tmp_path / "arm.smd", (2.0, 0.0, 30.0, "hands", _owner), (2.1, 8.0, 16.0, "w_rocket01", _owner))
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 5, 18))
    tuck.refine(body, piece)
    keep = tuck.tuck(body, piece)
    assert keep[body.prop()].all() and not keep[~body.prop()].all()


def test_garment_off_the_arms_is_not_worn(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    hat = _garment(2.3, 5, 18, names=[("bip_head", -1)])
    assert fit.Skin(_garment(2.0, 0, 30), [body]).seat(hat) is None


def test_every_vertex_keeps_whole_weights(tmp_path):
    body = _arm(tmp_path / "arm.smd")
    piece = fit.Skin(_garment(2.0, 0, 30), [body]).seat(_garment(2.3, 5, 18))
    tuck.refine(body, piece)
    tuck.tuck(body, piece)
    for own in (*piece.links, *body.links):
        assert 1 <= len(own) <= 3 and sum(w for _b, w in own) == pytest.approx(1.0)


# Материалы

_VMT = ('"VertexLitGeneric"\n{\n\t"$basetexture" "models/coat"\n\t"$colortint_base" "{ 1 2 3 }"\n'
        '\t"Proxies"\n\t{\n\t\t"ItemTintColor"\n\t\t{\n\t\t\t"resultVar" "$colortint_tmp"\n\t\t}\n'
        '\t\t"invis"\n\t\t{\n\t\t}\n\t}\n}\n')


def test_paint_replaces_the_default_color_and_the_proxy():
    got = item_paint.painted(_VMT, "#ff8000")
    assert '"{ 255 128 0 }"' in got and "ItemTintColor" not in got and "invis" in got
    assert item_paint.painted(_VMT, "") == _VMT
    assert item_paint.painted('"UnlitGeneric"\n{\n}\n', "#ff8000") == '"UnlitGeneric"\n{\n}\n'


def test_team_rows_get_their_own_materials():
    class Resolver:
        def __init__(self, *_a):
            pass

        def describe(self, name, _cds):
            return SimpleNamespace(vmt_path=f"materials/{name}.vmt")

    vmts = {"materials/coat.vmt": _VMT, "materials/coat_blue.vmt": _VMT.replace("models/coat", "models/coat_blue")}
    reader = SimpleNamespace(read=lambda p: vmts.get(p, "").encode())
    wears = [model.Wear("models/a/hat.mdl"), model.Wear("models/a/coat.mdl", paint=("#ff0000", "#0000ff"))]
    with patch.object(materials, "read", return_value=_garment(2, 0, 9)), \
            patch("src.services.material_resolver.MaterialResolver", Resolver):
        got = materials.weave({1: ["coat"]}, wears, reader)
    assert got.rows == [["tf2sg_arm1_0_coat"], ["tf2sg_arm1_0_coat_blue"]]
    assert '"{ 255 0 0 }"' in got.vmts["tf2sg_arm1_0_coat"]
    assert "coat_blue" in got.vmts["tf2sg_arm1_0_coat_blue"] and '"{ 0 0 255 }"' in got.vmts["tf2sg_arm1_0_coat_blue"]


def test_blue_row_only_where_the_item_has_teams():
    assert blue_row([("coat_red",), ("coat_blue",)], 0) == 1
    assert blue_row([("coat",)], 0) == 0
    assert blue_row([("a",), ("b",), ("c",)], 2) == 2


# Каталог

def _hat(**kw):
    base = dict(mdl_path="models/coat_%s.mdl", classes=["Medic", "Spy"], styles=[], skin_styles=[], skin=0,
                per_class_models={"medic": "models/coat_medic.mdl"}, is_medal=False, zombie=False)
    return SimpleNamespace(**{**base, **kw})


def test_looks_combine_model_styles_and_skin_rows():
    assert catalog._looks(_hat(), "medic") == [("", "models/coat_medic.mdl", 0)]
    assert catalog._looks(_hat(), "scout") == []
    # Модели класса нет, а путь - шаблон: показать нечего
    assert catalog._looks(_hat(), "spy") == []
    styled = _hat(mdl_path="models/a.mdl", per_class_models={}, skin_styles=[("Day", 0), ("Night", 2)])
    assert catalog._looks(styled, "spy") == [("Day", "models/a.mdl", 0), ("Night", "models/a.mdl", 2)]


def test_catalog_survives_a_broken_cache_and_follows_the_game(tmp_path):
    misc = tmp_path / "misc.vpk"
    misc.write_bytes(b"1")
    cache = tmp_path / "cache" / "arm_wear" / "medic.json"
    cache.parent.mkdir(parents=True)
    cache.write_text("[1, 2", encoding="utf-8")
    scans = []
    with patch("src.shared.paths.data_dir", return_value=tmp_path), patch.object(catalog, "_memory", {}), \
            patch.object(catalog, "_scan", side_effect=lambda *_a: scans.append(1) or [["k", [[0, True]]]]):
        for _ in range(2):
            catalog._covering("medic", str(tmp_path), str(misc))
        catalog._memory.clear()
        assert catalog._covering("medic", str(tmp_path), str(misc)) == [["k", [[0, True]]]]
        assert len(scans) == 1 and json.loads(cache.read_text(encoding="utf-8"))["items"]
        misc.write_bytes(b"12")
        catalog._covering("medic", str(tmp_path), str(misc))
    assert len(scans) == 2


def test_hat_page_offers_only_classes_it_covers():
    with patch("src.data.hats_parser.parse_hats", return_value=[_hat(mdl_path="k", per_class_models={
            "medic": "models/m.mdl", "spy": "models/s.mdl"})]), \
            patch("src.services.game_vpk_reader.GameVpkReader"), \
            patch.object(catalog, "covers", side_effect=lambda _r, m: True if m == "models/s.mdl" else None):
        assert catalog.classes("k", "root", "misc") == ["spy"]
        assert catalog.classes("unknown", "root", "misc") == []


# Список в работе

@pytest.fixture
def hands():
    from src.app.session import AppSession

    session = AppSession()
    session._mode = "medic_hands"
    session._reload_item = lambda lang="ru": {"reloaded": True}
    session._autosave = lambda *a, **k: None
    session.arms._repaint = lambda: painted.append(1)
    painted = []
    return session, painted


def test_only_another_model_rebuilds_the_view(hands):
    session, painted = hands
    got = session.arms.add({"model": "models/a/coat.mdl", "name": "Coat"}, "ru")
    assert got["view"] and [w["name"] for w in got["items"]] == ["Coat"] and got["tf2_class"] == "medic"
    assert "view" not in session.arms.update(0, {"paint": ["#ff0000", "#0000ff"]}, "ru") and painted == [1]
    assert session.arms.update(0, {"visible": False}, "ru")["view"]
    assert session.arms.remove(0, "ru")["items"] == []


def test_bad_requests_change_nothing(hands):
    session, _painted = hands
    assert session.arms.add({"model": "../x.mdl"}, "ru")["error"]
    assert session.arms.remove(5, "ru")["error"]
    assert session.preview.arm_wear == []
    session._mode = "c_scattergun"
    assert session.arms.add({"model": "models/a/coat.mdl"}, "ru")["error"]


def test_clothes_and_part_materials_do_not_mix(hands):
    """Номера треугольников частей выбраны на голых руках"""
    session, _painted = hands
    session.preview.part_materials = {"hands": [{"name": "hands_part1", "tris": [0]}]}
    assert session.arms.add({"model": "models/a/coat.mdl"}, "ru")["error"]
    assert session.preview.arm_wear == []


def test_weapon_choice_stays_with_its_class(hands):
    session, _painted = hands
    session.viewmodel = SimpleNamespace(load=lambda *a, **k: None, shows=lambda *a: False)
    session.arms._weapons = lambda _root: {"primary": "a", "secondary": "b", "melee": "c"}
    paths = {"root": "", "misc_vpk": "", "textures_vpk": ""}

    def opened(mode, slot=""):
        session._mode = mode
        return session.arms.load_first_person("IDLE", "ru", True, paths, slot)["slot"]

    assert [opened("scout_hands"), opened("soldier_hands"), opened("heavy_hands")] == ["primary", "secondary", "secondary"]
    assert opened("scout_hands", "melee") == "melee"
    assert [opened("medic_hands"), opened("scout_hands")] == ["primary", "melee"]


def test_late_paint_does_not_reach_another_item(hands):
    session, _painted = hands
    seen = []
    session.controller.replace_scene_extra = lambda *a: seen.append(a)
    cloth = SimpleNamespace(red={"coat": "r"}, blue={})

    def dressed(*_a):
        session._mode = "c_scattergun"
        return cloth

    with patch("src.services.model_decompile_service.ensure_decompiled", return_value=SimpleNamespace(directory="")), \
            patch("src.services.game_vpk_reader.GameVpkReader"), \
            patch("src.services.arm_wear.preview.dressed", side_effect=dressed):
        session.arms._recolor(0, "medic", {"misc_vpk": "", "textures_vpk": ""})
    assert seen == []


def test_neutral_hands_get_team_buttons_from_the_cloth():
    from src.domain.preview.session import PreviewSession

    s = PreviewSession()
    s.scene_extra_textures, s.scene_extra_blu = {"coat": "r.png"}, {"coat": "r.png"}
    assert not s.has_team_extra()
    s.scene_extra_blu = {"coat": "b.png"}
    assert s.has_team_extra()


def test_clothes_only_on_the_hands_of_a_class():
    from src.app.arm_wear_editor import arms_class

    assert arms_class("soldier_hands") == "soldier"
    assert [arms_class(m) for m in ("engineer_mech_hands", "c_shovel", "hat", "")] == [""] * 4


# Сборка

def test_dressed_arm_carries_the_cloth_material(tmp_path):
    _arm(tmp_path / "arm.smd")
    with patch.object(build, "_bodies", return_value=[str(tmp_path / "arm.smd")]), \
            patch.object(build, "_player", return_value=_garment(2.0, 0, 30)), \
            patch.object(garment, "read", side_effect=[garment.GarmentError("нет"), _garment(2.3, 5, 18)]):
        used = build.dress("arm.qc", "c_medic_arms", "medic", ["models/lost.mdl", "models/coat.mdl"], None)
    assert used == {1: ["coat"]}
    got = arms.read(str(tmp_path / "arm.smd"))
    assert set(got.material) == {"hands", "tf2sg_arm1_0_coat"}
    cloth = got.position.reshape(-1, 3, 3)[[m == "tf2sg_arm1_0_coat" for m in got.material]]
    count = len(_garment(2.3, 5, 18).material)
    assert np.isclose(cloth[:count], _garment(2.3, 5, 18).position.reshape(-1, 3, 3), atol=0.05).all()
    # Изнанка только у кисти, сустав на 20
    way = np.cross(cloth[:, 1] - cloth[:, 0], cloth[:, 2] - cloth[:, 0])
    out = (way * (cloth.mean(1) * [0, 1, 1])).sum(1) > 0
    assert out[:count].all() and len(out) > count and not out[count:].any()
    assert cloth[count:].mean(1)[:, 0].min() > 14


def test_clothes_go_through_the_full_build():
    """Сборка одних гирлянд модель рук не трогает: одежда молча выпала бы"""
    from src.services.build_request import BuildRequest
    from src.services.vpk_service import VPKService

    lights = {"decor_builds": [{"key": "x"}]}
    with patch("src.services.decor_bake.bake_entry", return_value=None):
        assert VPKService._is_decor_only(BuildRequest(mode="medic_hands", **lights))
        assert not VPKService._is_decor_only(BuildRequest(
            mode="medic_hands", arm_wear=[{"model": "models/a/coat.mdl"}], **lights))
