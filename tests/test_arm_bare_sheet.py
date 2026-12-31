"""Картинка голых рук: одно место на ней - одно место на руках"""

import os
from dataclasses import replace

import numpy as np
import pytest

from src.services.arm_bare import arm, sheet, skin, strip
from src.services.arm_bare.looks.classes import LOOKS
from src.services.arm_bare.looks.spot import Spot
from src.services.arm_bare.mesh import other_side
from src.services.arm_wear import ink
from src.services.arm_wear.model import GLOVE, SKIN, SLEEVE, Style, from_dict
from tests.test_arm_bare_classes import _TWISTS, _body
from tests.test_arm_bare_peel import _GLOVE, _SKIN

_FLIP = np.array([-1.0, 1.0, 1.0])


def _other(body):
    """Правая рука: зеркальная левая с той же развёрткой"""
    order = (np.arange(len(body.position)).reshape(-1, 3)[:, ::-1]).ravel()
    joints = {b: replace(j, name=other_side(j.name), world=np.diag([*_FLIP, 1]) @ j.world @ np.diag([*_FLIP, 1]))
              for b, j in body.joints.items()}
    return replace(body, joints=joints, position=body.position[order] * _FLIP, normal=body.normal[order] * _FLIP,
                   uv=body.uv[order], rows=[body.rows[c] for c in order], links=[body.links[c] for c in order],
                   material=list(body.material))


@pytest.fixture
def arms(tmp_path, monkeypatch):
    """Обе руки солдата без рукавов на его картинке"""
    monkeypatch.setattr(sheet, "_CELL", 256)
    body = _body(tmp_path / "arm.smd", (2.0, 17.0, 30.0, "soldier_hands"), (2.6, 0.0, 19.0, "soldier_red"))
    turn = np.arctan2(body.position[:, 2], body.position[:, 1]).reshape(-1, 3)
    turn += 2 * np.pi * np.round((turn[:, :1] - turn) / (2 * np.pi))
    body.uv[:] = np.column_stack([0.5 + turn.ravel() / 9, body.position[:, 0] / 60])
    left, = strip.undress([body], [SLEEVE], "soldier", "skin", None, _TWISTS).bodies
    return [left, _other(left)]


def _lay(bodies):
    rows = strip.skin(bodies, [SLEEVE], "soldier", "skin", None)
    assert all(own.all() for own in rows)
    return sheet.lay(bodies, rows, "soldier", "skin", strip.build("soldier"))


def test_every_place_of_the_picture_is_one_place_on_the_arms(arms):
    laid = _lay(arms)
    assert laid.laid.min() > 0 and laid.laid.max() < 1 and all(set(b.material) == {"skin"} for b in arms)
    size = 512, 512
    area = ink._area(laid.laid).sum() * size[0] * size[1]
    assert area == pytest.approx(ink.covered(laid.laid, size).sum(), rel=0.06)
    left, right = (b.uv[:, 0] for b in arms)
    assert left.max() < 0.5 < right.min()


def test_text_reads_the_right_way_on_both_arms(arms):
    _lay(arms)
    for body in arms:
        uv, position, normal = (a.reshape(-1, 3, a.shape[1]) for a in (body.uv, body.position, body.normal))
        grown = uv[..., 1].mean(1) < 0.5
        assert grown.any() and not grown.all()
        assert not any(sheet._mirrored(uv[k], position[k], normal[k]) for k in (grown, ~grown))


def test_skin_looks_as_it_did_on_the_game_picture(arms):
    laid = _lay(arms)
    high, wide = np.mgrid[:256, :256] / 255.0
    skin = np.stack([60 + 100 * wide, 60 + 100 * high, 90 + 0 * wide, 255 + 0 * wide], -1).astype(np.float32)
    middle = laid.own.mean(1)
    # У отражённых треугольников картинка меняет ход посередине
    plain = np.ptp(laid.own, axis=1).max(1) < 0.1
    out = ink.sample(laid.picture(skin), laid.laid.mean(1))
    assert out[plain] == pytest.approx(ink.smooth(skin, middle)[plain], abs=4)


def test_part_with_its_own_material_stays_with_its_owner(arms):
    body = arms[0]
    part = body.origin[0]
    body.given[part], body.bases = "mine", {"mine": "soldier_hands"}
    own, = strip.skin([body], [SLEEVE], "soldier", "skin", None)
    assert (own == (body.origin != part)).all() and not own.all()


def test_sniper_glove_is_not_skin_while_it_is_on(tmp_path):
    """Перчатка без пальцев и рука одной картинкой, различает их только цвет"""
    name = "sniper_handL_red"
    body = _body(tmp_path / "arm.smd", (2.4, 18.0, 26.0, name), (2.0, 26.0, 30.0, name), (2.0, 8.0, 19.0, name))
    glove = body.part == body.part[0]
    body.uv[:] = np.repeat(np.where(glove, 0.75, 0.25), 3)[:, None]
    picture = np.full((8, 8, 4), (*_SKIN[:3], 255), np.float32)
    picture[:, 4:, :3] = _GLOVE[:3]
    on, = strip.skin([body], [SLEEVE], "sniper", "skin", lambda _name: picture)
    off, = strip.skin([body], [SLEEVE, GLOVE], "sniper", "skin", lambda _name: picture)
    assert (on == ~glove).all() and off.all()


@pytest.mark.parametrize("tf2_class, first, hand_ends", [
    ("pyro", 0.143, 0.42), ("medic", 0.143, 0.42), ("spy", 0.083, 0.42), ("soldier", 0.138, 0.0),
    ("demoman", 0.138, 0.0), ("engineer", 0.956, 0.0), ("sniper", -0.2, 0.0), ("scout", 0.1, 0.0),
    ("heavy", -0.2, 0.0)])
def test_arm_lies_below_the_hand_on_the_picture(tf2_class, first, hand_ends):
    """Иначе кусок запястья берёт цвет кисти. Где на картинке игры кончается кисть и с
    какого места растёт рука, измерено на моделях"""
    build = strip.build(tf2_class)
    top = sheet._strip(sheet._STRIPS[tf2_class], build, np.full(3, first), np.zeros(3))
    assert top[..., 1].max() < hand_ends - 0.005


@pytest.mark.parametrize("tf2_class, since", (("scout", 1.5), ("heavy", -1.5), ("sniper", -1.5)))
def test_native_forearm_has_room_for_a_drawing(tmp_path, tf2_class, since):
    """У локтя картинка игры сжата в полоску, а у пулемётчика и у запястья: наколка там размазывалась"""
    body = _body(tmp_path / "arm.smd", (2.0, 0.0, 30.0, f"{tf2_class}_hands"))
    body.uv[:] = np.column_stack([body.uv[:, 0] % 1, 0.7 + body.position[:, 0] / 1000])
    laid = sheet.lay([body], [np.ones(len(body.material), bool)], tf2_class, "skin", strip.build(tf2_class))
    point = laid.spot[..., :3]
    a, b = point[:, 1] - point[:, 0], point[:, 2] - point[:, 0]
    skin = np.linalg.norm(np.cross(a, b), axis=1) / 2
    past = laid.spot[..., 3].min(1) > since
    assert laid.spot[past][..., 3].min() < since + 1
    room = np.sqrt(ink._area(laid.laid)[past].sum() * laid.size[0] * laid.size[1] / skin[past].sum())
    assert past.any() and laid.laid[past][..., 1].max() < 0.5 and room > 25


def test_slanted_end_of_the_arm_lies_as_seen_from_the_front():
    """Его треугольник идёт поперёк руки, и вокруг неё он лёг бы на соседей"""
    place, angle = np.array([1.5, 2.0, 1.5]), np.radians([-50.0, 170.0, 60.0])
    across = sheet._strip(sheet._STRIPS["scout"], strip.build("scout"), place, angle)[0, :, 0]
    row = sheet._strip(sheet._STRIPS["scout"], strip.build("scout"), np.full(3, 1.5), np.radians([-50.0, 0.0, 30.0]))[0, :, 0]
    assert row[0] < across[0] < across[1] < across[2] and np.ptp(across) < 0.2


def _spot(high=48, wide=64):
    """Обе руки: слева на картинке левая, по строкам обход, по столбцам от пальцев к плечу"""
    y, x = np.mgrid[:high, :wide]
    left = x < wide // 2
    along = (x % (wide // 2)) / (wide // 2) * 18 - 4
    turn = (y + 0.5) / high * 2 * np.pi - np.pi
    point = np.stack([along, 2.5 * np.cos(turn), 2.5 * np.sin(turn) + 20 * left], -1)
    return np.dstack([point, along, np.cos(turn), np.sin(turn), np.full(x.shape, 2.5), left, np.abs(along + 4)])


@pytest.mark.parametrize("seed", (0, 1, 2, 9999))
@pytest.mark.parametrize("tf2_class", LOOKS)
def test_look_belongs_to_the_place_on_the_arm(tf2_class, seed):
    """На шве развёртки соседние точки руки лежат на картинке далеко друг от друга"""
    values, worn = _spot().reshape(-1, 9), np.ones((48, 64), bool)
    values_, worn_ = values[::-1], worn[::-1, ::-1]
    skin = np.tile(np.array([200, 140, 110, 90], np.float32), (worn.sum(), 1))
    paint = LOOKS[tf2_class].paint
    out, turned = paint(skin, Spot(values, worn, seed)), paint(skin, Spot(values_, worn_, seed))[::-1]
    assert out == pytest.approx(turned, abs=0.1) and out.min() >= 0 and (skin == skin[0]).all()
    changed = (np.abs(out - skin).max(1) > 8).mean()
    assert 0.01 < changed < 0.85
    # Каждый номер - свой узор
    other = paint(skin, Spot(values, worn, seed + 1))
    assert (np.abs(out - other).max(1) > 8).mean() > 0.01


def test_drawing_reads_the_right_way_on_both_arms(arms):
    corner = [(b.position.reshape(-1, 3, 3), b.normal.reshape(-1, 3, 3)) for b in arms]
    laid = _lay(arms)
    left = laid.spot[:, 0, 7] > 0.5
    # Направления те же, что у Flash.on: вправо к локтю, вниз по обходу
    turn = np.arctan2(laid.spot[..., 5], laid.spot[..., 4])
    turn += 2 * np.pi * np.round((turn[:, :1] - turn) / (2 * np.pi))
    uv = np.stack([laid.spot[..., 3], -turn], -1)
    for here, (position, normal) in zip((left, ~left), corner):
        far = laid.spot[here, 0, 3] > 2
        assert not sheet._mirrored(uv[here][far], position[far], normal[far])


def test_look_is_only_a_second_skin(arms):
    laid = _lay(arms)
    skin = np.full((64, 64, 4), 120, np.float32)
    plain, drawn = laid.picture(skin), laid.picture(skin, "soldier")
    assert not (plain == drawn).all() and (laid.picture(skin) == plain).all()


def test_power_of_the_look_fades_it_into_the_plain_skin(arms):
    laid = _lay(arms)
    skin = np.full((64, 64, 4), 120, np.float32)
    plain, full = laid.picture(skin), laid.picture(skin, "soldier", Style(3))
    assert (laid.picture(skin, "soldier", Style(3, 0.0)) == plain).all()
    assert laid.picture(skin, "soldier", Style(3, 0.5)) == pytest.approx((plain + full) / 2, abs=0.01)


def test_look_comes_from_the_work_as_it_was_saved():
    wear = from_dict({"model": SLEEVE, "row": 1, "seed": 7, "power": 40})
    assert wear.look == Style(7, 0.4) and from_dict(wear.to_dict()) == wear
    # Работа, сохранённая до узоров
    assert from_dict({"model": SLEEVE, "row": 1}).look == Style(0, 1.0) and not from_dict({"model": SLEEVE}).look.own
    broken = from_dict({"model": SLEEVE, "row": 1, "seed": "x", "power": -5})
    assert broken.look == Style(0, 0.0)


def _hands(mode):
    """(сессия на руках класса, сколько раз просили картинку)"""
    from src.app.session import AppSession

    session, painted = AppSession(), []
    session._mode = mode
    session._reload_item = lambda lang="ru": {"reloaded": True}
    session._autosave = lambda *a, **k: None
    session.arms.repaint = lambda: painted.append(1)
    return session, painted


def test_drawing_does_not_go_with_the_glove_button():
    session, painted = _hands("pyro_hands")
    assert session.arms.wears()["look"]
    session.arms.add({"model": SLEEVE}, "ru")
    got = session.arms.add({"model": SKIN, "row": 1, "seed": 4}, "ru")
    # Руки уже раздеты: другой становится только картинка
    assert "view" not in got and got["naked"] and painted == [1]
    got = session.arms.remove(0, "ru")
    assert not got["naked"] and [(w["model"], w["seed"]) for w in got["items"]] == [(SKIN, 4)] and not session.arms.worn()
    got = session.arms.add({"model": GLOVE}, "ru")
    assert got["naked"] and [w["seed"] for w in got["items"]] == [4, 0] and len(session.arms.worn()) == 2


def test_arms_with_nothing_drawn_stay_as_the_game_made_them():
    session, painted = _hands("scout_hands")
    assert session.arms.wears()["naked"] and session.arms.wears()["bare"] == [GLOVE]
    drawn, clean = {"tattoos": [{"sketch": "web"}]}, {"tattoos": []}
    assert session.arms.add({"model": SKIN, **clean}, "ru")["items"] == []
    assert "view" in session.arms.add({"model": SKIN, **drawn}, "ru", late=True) and session.arms.worn()
    # Меню открыто: стёрли последнее и рисуют снова, руки в кадре те же
    for fields, left in ((clean, 0), (drawn, 1), (clean, 0)):
        items = session.arms.wears()["items"]
        got = session.arms.update(0, fields, "ru", late=True) if items else session.arms.add({"model": SKIN, **fields}, "ru", late=True)
        assert "view" not in got and len(got["items"]) == left
    assert session.arms.paint_skin()["view"] == {"reloaded": True} and "view" not in session.arms.paint_skin()
    assert not session.arms.worn() and not painted


def test_own_picture_keeps_the_skin_with_nothing_drawn_on_it():
    from src.services.arm_wear.materials import tag

    session, _painted = _hands("scout_hands")
    session.arms.add({"model": SKIN, "row": 1}, "ru")
    session.preview.texture_maps[tag(SKIN)] = {}
    assert [w["model"] for w in session.arms.update(0, {"row": 0}, "ru")["items"]] == [SKIN]


def test_elbow_rows_do_not_run_into_each_other():
    axis = arm.Line(np.zeros(3), np.array([12.0, 0, 0]), np.array([23.0, 6.0, 0]), 0.45)
    place = np.linspace(0.3, 1.8, 40)
    middle, _along, front = axis.frame(place)
    for angle in (0.0, np.pi / 2, np.pi):
        point = middle + 2.5 * (np.cos(angle) * front + np.sin(angle) * axis.side)
        found, turn = axis.ring(point)
        assert found == pytest.approx(place, abs=0.01) and np.cos(turn) == pytest.approx(np.cos(angle), abs=0.01)


def test_parts_open_on_the_skin_when_nothing_else_is_left(tmp_path):
    from src.app.session import AppSession

    def obj(name, material):
        path = tmp_path / name
        path.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\n"
                        f"usemtl {material}\nf 1/1 2/2 3/3\n", encoding="utf-8")
        return str(path)

    session = AppSession()
    session._mode = "pyro_hands"
    session._obj_path = obj("model.obj", skin.NAME)
    obj("bare.obj", "pyro_red")
    table = tmp_path / "bare.json"
    table.write_text("{}", encoding="utf-8")
    assert session.parts.describe()["material"] == skin.NAME
    table.write_text('{"pyro_red": [0]}', encoding="utf-8")
    os.utime(table, (1, 1))
    assert session.parts.describe()["material"] != skin.NAME
